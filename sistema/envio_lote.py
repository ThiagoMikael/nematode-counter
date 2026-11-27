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


class EmissorLog(QObject):
    texto = Signal(str)


class SaidaParaJanela:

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


def listar_midias(pasta: Path):
    arquivos = [p for p in pasta.iterdir() if p.is_file() and p.suffix.lower() in cl.EXTENSOES_VALIDAS]
    fotos = sorted((p for p in arquivos if p.suffix.lower() in cl.EXTENSOES_FOTO), key=lambda p: p.name.lower())
    videos = sorted((p for p in arquivos if p.suffix.lower() in cl.EXTENSOES_VIDEO), key=lambda p: p.name.lower())
    return fotos, videos


def novo_lote(pasta: Path) -> str:
    nome = re.sub(r"[^A-Za-z0-9_-]+", "_", pasta.name).strip("_")[:50] or "pasta"
    return f"{datetime.now():%Y%m%d_%H%M%S}_{nome}"


def mensagem_legivel(mensagem: str | None) -> str:
    texto = (mensagem or "").strip()
    texto = re.sub(r"^Erro ao executar a IA em '[^']*' \((?:foto|video)\):\s*", "", texto)
    return re.sub(r"\b\d{8}_\d{6}_[0-9a-f]{8}_", "", texto)


def pasta_fila_interface() -> Path:
    return cl.PASTA_ENTRADA / "interface_temporaria"


def limpar_fila_interface():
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

    def __init__(self, pasta: Path, amostra: str = "", observacoes: str = ""):
        super().__init__()
        self.pasta = pasta
        self.amostra = amostra.strip() or pasta.name
        self.observacoes = observacoes.strip()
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
            "amostra": self.amostra,
            "observacoes": self.observacoes,
            "criado_em": datetime.now().isoformat(timespec="seconds"),
            "confianca_minima": None,
            "itens": [],
            "quadrante": None,
            "aviso": "",
        }
        try:
            self.destino.mkdir(parents=True, exist_ok=True)
            limpar_fila_interface()
            print(f"[LOTE] {self.lote}: {len(fotos)} foto(s) e {len(videos)} vídeo(s) de {self.pasta}")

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
        except Exception as erro:
            relatorio["aviso"] = f"Erro inesperado no envio: {erro}"
            print(f"[ERRO] {relatorio['aviso']}")
        finally:
            limpar_fila_interface()

        caminho = salvar_relatorio(self.destino, relatorio)
        self.progresso.emit(self.total, self.total, "Concluído")
        self.concluido.emit(str(caminho))

    def _enviar_varios(self, midias, relatorio) -> bool:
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
                status, dados, mensagem = cl.enviar_midia_detalhado(
                    copia, lote=self.lote, tentativas_maximas=1, nome_envio=origem.name
                )
            self.feitos += 1

            if status in (cl.REDE, cl.CONFIGURACAO):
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
            "mensagem": mensagem_legivel(mensagem),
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
        w.writerow(["Amostra", relatorio.get("amostra") or Path(relatorio["pasta_origem"]).name])
        w.writerow(["Pasta", relatorio["pasta_origem"]])
        w.writerow(["Data", relatorio["criado_em"].replace("T", " ")])
        if relatorio.get("observacoes"):
            w.writerow(["Observacoes", relatorio["observacoes"]])
        w.writerow([])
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
        conf = relatorio.get("conferencia")
        if conf:
            w.writerow(["CONTAGEM CONFERIDA PELO TECNICO", "", conf.get("em", "").replace("T", " "),
                        conf.get("contagem", "")])
            if conf.get("observacao"):
                w.writerow(["Observacao da conferencia", conf["observacao"]])
    return caminho


def ler_relatorio(pasta: Path) -> dict:
    rel = json.loads((pasta / "relatorio.json").read_text(encoding="utf-8"))
    rel["_pasta"] = pasta
    return rel


def _sem_internos(relatorio: dict) -> dict:
    return {k: v for k, v in relatorio.items() if not k.startswith("_")}


def salvar_conferencia(pasta: Path, contagem: int | None, observacao: str = "") -> dict:
    rel = _sem_internos(ler_relatorio(pasta))
    if contagem is None:
        rel.pop("conferencia", None)
    else:
        rel["conferencia"] = {
            "contagem": int(contagem),
            "observacao": observacao.strip(),
            "em": datetime.now().isoformat(timespec="seconds"),
        }
    salvar_relatorio(pasta, rel)
    return rel


def excluir_relatorio(pasta: Path):
    raiz = PASTA_RELATORIOS.resolve()
    alvo = Path(pasta).resolve()
    if alvo == raiz or raiz not in alvo.parents:
        raise ValueError(f"Pasta fora dos relatórios: {alvo}")
    shutil.rmtree(alvo)


def exportar_planilha_geral(relatorios: list[dict], destino: Path) -> Path:
    classes = []
    for r in relatorios:
        for c in ((r.get("quadrante") or {}).get("contagem_por_classe") or {}):
            if c not in classes:
                classes.append(c)
    with Path(destino).open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["Amostra", "Data", "Pasta", "Fotos", "Fotos encaixadas", "Nematoides no quadrante (IA)"]
                   + [f"IA - {c}" for c in classes]
                   + ["Contagem conferida", "Diferenca (conferida - IA)", "Nematoides nos videos",
                      "Arquivos com erro", "Observacoes", "Aviso"])
        for r in relatorios:
            q = r.get("quadrante") or {}
            itens = r.get("itens", [])
            fotos = [e for e in itens if e["tipo"] == "foto"]
            videos = [e for e in itens if e["tipo"] == "video" and e["status"] == "ok"]
            ia = q.get("contagem_detectada")
            conf = (r.get("conferencia") or {}).get("contagem")
            w.writerow([
                r.get("amostra") or Path(r["pasta_origem"]).name,
                r["criado_em"].replace("T", " "),
                r["pasta_origem"],
                len(fotos),
                q.get("fotos_encaixadas", ""),
                "" if ia is None else ia,
            ] + [(q.get("contagem_por_classe") or {}).get(c, 0) if q else "" for c in classes] + [
                "" if conf is None else conf,
                "" if conf is None or ia is None else conf - ia,
                sum(e.get("contagem_detectada") or 0 for e in videos) if videos else "",
                sum(1 for e in itens if e["status"] != "ok"),
                r.get("observacoes", ""),
                r.get("aviso", ""),
            ])
    return Path(destino)
