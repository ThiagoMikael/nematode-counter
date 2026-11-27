"""
Envio de uma pasta (lote) do laboratório para o servidor do Feksa e relatório do lote.
Usado pela interface_laboratorio.py; não depende de nenhum widget.
"""
import csv
import json
import os
import re
import shutil
import stat
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QObject, QThread, Signal

import cliente_laboratorio as cl
from gerenciador_armazenamento import apagar_arquivo

PASTA_RELATORIOS = cl.PASTA_RESULTADOS / "relatorios"
SITUACAO = {"ok": "Analisada", "nao_concluida": "Não confirmada", "erro": "Erro", "rede": "Não enviada",
            "configuracao": "Não enviada", "em_uso": "Erro"}


# ----------------------------------------------------------------- registro (print -> tela Registro)

class EmissorLog(QObject):
    texto = Signal(str)


class SaidaParaJanela:
    """Leva os print() do cliente para a aba Registro, sem perder o terminal (se houver)."""

    def __init__(self, emissor, original):
        self.emissor, self.original = emissor, original

    def write(self, s):
        if self.original:
            try:
                self.original.write(s)
            except Exception:
                pass
        if s.strip():
            self.emissor.texto.emit(s.rstrip("\n"))

    def flush(self):
        if self.original:
            try:
                self.original.flush()
            except Exception:
                pass


# ----------------------------------------------------------------- envio de um lote (pasta)

def listar_midias(pasta: Path):
    """Fotos primeiro (formam o quadrante), depois vídeos; cada grupo em ordem de nome."""
    arquivos = [p for p in pasta.iterdir() if p.is_file() and p.suffix.lower() in cl.EXTENSOES_VALIDAS]
    fotos = sorted((p for p in arquivos if p.suffix.lower() in cl.EXTENSOES_FOTO), key=lambda p: p.name.lower())
    videos = sorted((p for p in arquivos if p.suffix.lower() in cl.EXTENSOES_VIDEO), key=lambda p: p.name.lower())
    return fotos, videos


def novo_lote(pasta: Path) -> str:
    nome = re.sub(r"[^A-Za-z0-9_-]+", "_", pasta.name).strip("_")[:50] or "pasta"
    return f"{datetime.now():%Y%m%d_%H%M%S}_{nome}"


def pasta_fila_interface() -> Path:
    """
    Fila só da interface. O monitor do terminal (cliente_laboratorio.py) vigia só
    midias_para_enviar/fotos e /videos, então os dois nunca disputam o mesmo arquivo.
    """
    return cl.PASTA_ENTRADA / "interface_temporaria"


def limpar_fila_interface():
    """Apaga cópias que sobraram (janela fechada no meio de um envio). Os originais estão na pasta escolhida."""
    pasta = pasta_fila_interface()
    if not pasta.exists():
        return
    for arquivo in pasta.iterdir():
        try:
            if arquivo.is_file():
                apagar_arquivo(arquivo)
        except OSError as erro:
            print(f"[AVISO] Não foi possível remover a cópia antiga '{arquivo.name}': {erro}")


class EnvioLote(QThread):
    progresso = Signal(int, int, str)
    item = Signal(object)
    concluido = Signal(str)

    def __init__(self, pasta: Path):
        super().__init__()
        self.pasta = pasta
        self.lote = novo_lote(pasta)
        self.destino = PASTA_RELATORIOS / self.lote
        self._cancelar = False

    def cancelar(self):
        self._cancelar = True

    def _copiar_para_fila(self, origem: Path) -> Path:
        pasta = pasta_fila_interface()
        pasta.mkdir(parents=True, exist_ok=True)
        destino = cl.caminho_sem_sobrescrever(pasta, origem.name)
        temporario = destino.with_name(destino.name + ".copiando")
        shutil.copy2(origem, temporario)
        # foto de pendrive/CD vem somente-leitura; no Windows a cópia não poderia ser apagada depois
        os.chmod(temporario, stat.S_IREAD | stat.S_IWRITE)
        temporario.replace(destino)
        return destino

    def run(self):
        fotos, videos = listar_midias(self.pasta)
        self.total = len(fotos) + len(videos)
        self.feitos = 0
        relatorio = {
            "lote": self.lote,
            "pasta_origem": str(self.pasta),
            "criado_em": datetime.now().isoformat(timespec="seconds"),
            "confianca_minima": None,  # definida no servidor (FEKSA_CONF); preenchida com a resposta
            "itens": [],
            "quadrante": None,
            "aviso": "",
        }
        try:
            self.destino.mkdir(parents=True, exist_ok=True)
            limpar_fila_interface()
            print(f"[LOTE] {self.lote}: {len(fotos)} foto(s) e {len(videos)} vídeo(s) de {self.pasta}")

            # fotos primeiro, quadrante logo depois, vídeos por último: um vídeo que falhe ou
            # demore não impede o quadrante das fotos que já foram analisadas
            interrompido = self._enviar_varios(fotos, relatorio)
            fotos_ok = [e for e in relatorio["itens"] if e["tipo"] == "foto" and e["status"] == "ok"]
            if fotos_ok and not interrompido:
                self.progresso.emit(self.feitos, self.total, f"Montando o quadrante com {len(fotos_ok)} foto(s)...")
                try:
                    relatorio["quadrante"] = cl.montar_quadrante(
                        self.lote, self.destino, [e["arquivo_servidor"] for e in fotos_ok]
                    )
                except Exception as erro:
                    relatorio["aviso"] = str(erro)
                    print(f"[ERRO] {erro}")
            if not interrompido:
                self._enviar_varios(videos, relatorio)
        except Exception as erro:  # nada pode impedir que o relatório do que já foi feito seja salvo
            relatorio["aviso"] = f"Erro inesperado no envio: {erro}"
            print(f"[ERRO] {relatorio['aviso']}")
        finally:
            limpar_fila_interface()

        caminho = salvar_relatorio(self.destino, relatorio)
        self.progresso.emit(self.total, self.total, "Concluído")
        self.concluido.emit(str(caminho))

    def _enviar_varios(self, midias, relatorio) -> bool:
        """Envia as mídias em ordem. Devolve True se o envio teve de parar (cancelado ou servidor fora)."""
        for origem in midias:
            if self._cancelar:
                relatorio["aviso"] = relatorio["aviso"] or "Envio cancelado antes do fim."
                return True
            self.progresso.emit(self.feitos, self.total, f"Analisando {self.feitos + 1} de {self.total}: {origem.name}")
            copia = None
            try:
                copia = self._copiar_para_fila(origem)
            except OSError as erro:
                status, dados, mensagem = cl.ERRO, None, f"Não foi possível copiar: {erro}"
            else:
                # uma tentativa só: mídia que a IA não consegue ler vira erro no relatório e o lote segue.
                # vai ao servidor o nome original (a cópia pode ter ganhado _1 na fila)
                status, dados, mensagem = cl.enviar_midia_detalhado(
                    copia, lote=self.lote, tentativas_maximas=1, nome_envio=origem.name
                )
            self.feitos += 1

            if status in (cl.REDE, cl.CONFIGURACAO):
                # problema no servidor, não na mídia: não adianta seguir com o resto da pasta
                self._descartar_copia(copia)
                if status == cl.CONFIGURACAO:
                    relatorio["aviso"] = "O servidor recusou a chave de acesso. Confira em 'Configurar servidor'."
                else:
                    relatorio["aviso"] = f"O servidor ficou indisponível em '{origem.name}': {mensagem}"
                self._registrar(relatorio, self._entrada(origem, status, dados, mensagem))
                return True

            if status in (cl.EM_USO, cl.REPETIR):
                self._descartar_copia(copia)
                status = cl.ERRO
            self._registrar(relatorio, self._entrada(origem, status, dados, mensagem))
        return False

    def _registrar(self, relatorio, entrada):
        relatorio["itens"].append(entrada)
        if relatorio["confianca_minima"] is None:
            relatorio["confianca_minima"] = entrada["resultado_ia"].get("confianca_minima")
        self.item.emit(entrada)

    @staticmethod
    def _descartar_copia(copia):
        """A cópia não fica na fila: o original continua na pasta escolhida para reenviar depois."""
        try:
            if copia and copia.exists():
                apagar_arquivo(copia)
        except OSError as erro:
            print(f"[AVISO] Não foi possível remover a cópia '{copia.name}' da fila: {erro}")

    def _entrada(self, origem, status, dados, mensagem):
        ia = (dados or {}).get("resultado_ia", {}) or {}
        imagem = None
        local = ia.get("imagem_marcada_local")
        if local and (cl.PASTA_RESULTADOS / local).exists():
            # cópia dentro do relatório, para ele ficar completo mesmo se mexerem nas outras pastas
            try:
                pasta = self.destino / "marcadas"
                pasta.mkdir(exist_ok=True)
                alvo = cl.caminho_sem_sobrescrever(pasta, f"{origem.stem}.jpg")
                shutil.copy2(cl.PASTA_RESULTADOS / local, alvo)
                imagem = alvo.relative_to(self.destino).as_posix()
            except OSError as erro:
                print(f"[AVISO] Não foi possível copiar a imagem marcada de '{origem.name}': {erro}")
        return {
            "arquivo": origem.name,
            "tipo": "video" if origem.suffix.lower() in cl.EXTENSOES_VIDEO else "foto",
            "status": status,
            "mensagem": mensagem or "",
            "arquivo_servidor": (dados or {}).get("arquivo_servidor"),
            "contagem_detectada": ia.get("contagem_detectada"),
            "contagem_por_classe": ia.get("contagem_por_classe", {}),
            "resultado_ia": ia,
            "imagem": imagem,
        }


def salvar_relatorio(pasta: Path, relatorio: dict) -> Path:
    caminho = pasta / "relatorio.json"
    caminho.write_text(json.dumps(relatorio, ensure_ascii=False, indent=2), encoding="utf-8")

    classes = []
    for fonte in [relatorio.get("quadrante") or {}] + relatorio["itens"]:
        for c in fonte.get("contagem_por_classe", {}) or {}:
            if c not in classes:
                classes.append(c)
    with (pasta / "relatorio.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["Arquivo", "Tipo", "Situacao", "Total"] + classes)
        for e in relatorio["itens"]:
            pc = e.get("contagem_por_classe") or {}
            w.writerow([e["arquivo"], e["tipo"], SITUACAO.get(e["status"], e["status"]),
                        e.get("contagem_detectada") if e.get("contagem_detectada") is not None else ""]
                       + [pc.get(c, 0) for c in classes])
        q = relatorio.get("quadrante")
        if q:
            w.writerow([])
            w.writerow(["SOMA DAS FOTOS (com repeticoes nas bordas)", "", "", q.get("soma_das_fotos", "")])
            w.writerow(["QUADRANTE COMPLETO (sem repeticoes)", "", "", q.get("contagem_detectada", "")]
                       + [q.get("contagem_por_classe", {}).get(c, 0) for c in classes])
    return caminho
