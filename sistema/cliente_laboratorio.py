from datetime import datetime
import errno
from logging.handlers import RotatingFileHandler
from pathlib import Path
import csv
import hashlib
import json
import logging
import os
import shutil
import sys
import time
from urllib.parse import quote

import requests

from gerenciador_armazenamento import (
    limpar_midias_do_dia_anterior,
    registrar_midia_processada,
    solicitar_confirmacao_interativa,
    verificar_espaco_e_solicitar_remocao,
)

SERVIDOR_FEKSA_URL = os.getenv(
    "FEKSA_SERVER_URL",
    "http://[IP_DO_SERVIDOR_FEKSA]:8000/analisar",
)
API_KEY = os.getenv("FEKSA_API_KEY", None)

def _pasta_base():
    """Pasta dos dados do laboratório (fila, enviadas, relatórios).

    Rodando pelo Python: a própria pasta sistema/. No executável: a pasta "dados" ao lado
    do .exe; se ela não puder ser criada (pasta só de leitura, comum nos PCs da faculdade),
    usa Documentos/Contador de Nematoides.
    """
    if not getattr(sys, "frozen", False):
        return Path(__file__).resolve().parent
    for pasta in (Path(sys.executable).resolve().parent / "dados",
                  Path.home() / "Documents" / "Contador de Nematoides"):
        try:
            pasta.mkdir(parents=True, exist_ok=True)
            teste = pasta / ".teste_escrita"
            teste.write_text("ok")
            teste.unlink()
            return pasta
        except OSError:
            continue
    return Path.home()


BASE_DIR = _pasta_base()
PASTA_ENTRADA = BASE_DIR / "midias_para_enviar"
PASTA_ENVIADAS = BASE_DIR / "midias_enviadas"
PASTA_ERROS = BASE_DIR / "midias_com_erro"
PASTA_RESULTADOS = BASE_DIR / "resultados_recebidos"
PASTA_ENTRADA_FOTOS = PASTA_ENTRADA / "fotos"
PASTA_ENTRADA_VIDEOS = PASTA_ENTRADA / "videos"
PASTA_ENVIADAS_FOTOS = PASTA_ENVIADAS / "fotos"
PASTA_ENVIADAS_VIDEOS = PASTA_ENVIADAS / "videos"
PASTA_ERROS_FOTOS = PASTA_ERROS / "fotos"
PASTA_ERROS_VIDEOS = PASTA_ERROS / "videos"
ARQUIVO_CSV_LOG = PASTA_RESULTADOS / "historico_analises.csv"
ARQUIVO_CONTROLE_RETENCAO = PASTA_RESULTADOS / "controle_retencao_midias.json"

INTERVALO_VERIFICACAO_SEG = 2.0
ESPERA_MAXIMA_SERVIDOR_SEG = 60.0
TIMEOUT_FOTO_SEG = 60
TIMEOUT_VIDEO_SEG = 600
TIMEOUT_QUADRANTE_SEG = 1800
TENTATIVAS_MAXIMAS = 3
ESPACO_LIVRE_MINIMO_BYTES = 100_000_000_000
INTERVALO_ALERTA_ESPACO_SEG = 3600

EXTENSOES_FOTO = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}
EXTENSOES_VIDEO = {".mp4", ".avi", ".mov", ".mkv", ".wmv"}
EXTENSOES_VALIDAS = EXTENSOES_FOTO | EXTENSOES_VIDEO

CABECALHO_CSV = [
    "data_hora_local",
    "tipo_midia",
    "arquivo_original",
    "arquivo_servidor",
    "classe_predita",
    "confianca",
    "contagem_detectada",
    "detalhes_json",
    "situacao",
]

OK = "ok"
REDE = "rede"
CONFIGURACAO = "configuracao"
EM_USO = "em_uso"
REPETIR = "repetir"
ERRO = "erro"
NAO_CONCLUIDA = "nao_concluida"

log = logging.getLogger("feksa.cliente")


class _ParaSaidaAtual(logging.Handler):

    def emit(self, registro):
        try:
            print(self.format(registro))
        except Exception:
            pass


def configurar_log():
    raiz = logging.getLogger("feksa")
    if getattr(raiz, "_configurado", False):
        return
    raiz.setLevel(logging.INFO)
    raiz.propagate = False
    tela = _ParaSaidaAtual()
    tela.setFormatter(logging.Formatter("%(message)s"))
    raiz.addHandler(tela)
    try:
        PASTA_RESULTADOS.mkdir(parents=True, exist_ok=True)
        arquivo = RotatingFileHandler(
            PASTA_RESULTADOS / "cliente.log", maxBytes=2_000_000, backupCount=5, encoding="utf-8"
        )
        arquivo.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        raiz.addHandler(arquivo)
    except OSError as erro:
        print(f"[AVISO] Não foi possível criar o arquivo de log: {erro}")
    raiz._configurado = True


def preparar_pastas():
    pastas = (
        PASTA_ENTRADA_FOTOS,
        PASTA_ENTRADA_VIDEOS,
        PASTA_ENVIADAS_FOTOS,
        PASTA_ENVIADAS_VIDEOS,
        PASTA_ERROS_FOTOS,
        PASTA_ERROS_VIDEOS,
        PASTA_RESULTADOS,
    )
    for pasta in pastas:
        pasta.mkdir(parents=True, exist_ok=True)

    organizar_midias_antigas(PASTA_ENTRADA, PASTA_ENTRADA_FOTOS, PASTA_ENTRADA_VIDEOS)
    organizar_midias_antigas(PASTA_ENVIADAS, PASTA_ENVIADAS_FOTOS, PASTA_ENVIADAS_VIDEOS)
    organizar_midias_antigas(PASTA_ERROS, PASTA_ERROS_FOTOS, PASTA_ERROS_VIDEOS)


def caminho_sem_sobrescrever(pasta: Path, nome: str) -> Path:
    destino = pasta / nome
    indice = 1
    while destino.exists():
        destino = pasta / f"{Path(nome).stem}_{indice}{Path(nome).suffix}"
        indice += 1
    return destino


def organizar_midias_antigas(pasta_raiz: Path, pasta_fotos: Path, pasta_videos: Path):
    for midia in pasta_raiz.iterdir():
        if not midia.is_file():
            continue

        extensao = midia.suffix.lower()
        if extensao in EXTENSOES_FOTO:
            pasta_destino = pasta_fotos
        elif extensao in EXTENSOES_VIDEO:
            pasta_destino = pasta_videos
        else:
            continue

        try:
            shutil.move(str(midia), str(caminho_sem_sobrescrever(pasta_destino, midia.name)))
        except OSError as erro:
            log.warning("Não foi possível organizar '%s' agora: %s", midia.name, erro)


def aguardar_arquivo_estavel(caminho: Path) -> bool:
    espera = 1.5 if caminho.suffix.lower() in EXTENSOES_VIDEO else 0.5
    try:
        tamanho_inicial = caminho.stat().st_size
        time.sleep(espera)
        info = caminho.stat()
        if info.st_size <= 0 or tamanho_inicial != info.st_size:
            return False
        if not os.access(caminho, os.W_OK):
            return time.time() - info.st_mtime >= 2.0
        with caminho.open("rb+"):
            pass
        return True
    except (FileNotFoundError, PermissionError, OSError):
        return False


def calcular_hash(caminho: Path) -> str:
    h = hashlib.sha256()
    with caminho.open("rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def _ler_json(caminho: Path, padrao):
    try:
        return json.loads(caminho.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return padrao


def _gravar_json(caminho: Path, dados):
    temporario = caminho.with_name(caminho.name + ".tmp")
    temporario.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
    temporario.replace(caminho)


def _arquivo_pendentes() -> Path:
    return ARQUIVO_CSV_LOG.with_name("historico_pendente.jsonl")


def _ler_cabecalho_csv() -> list[str] | None:
    try:
        with ARQUIVO_CSV_LOG.open(encoding="utf-8-sig", newline="") as f:
            return next(csv.reader(f, delimiter=";"), [])
    except UnicodeDecodeError:
        return None


def _escrever_no_csv(linhas: list[list]):
    if ARQUIVO_CSV_LOG.exists() and ARQUIVO_CSV_LOG.stat().st_size > 0:
        if _ler_cabecalho_csv() != CABECALHO_CSV:
            antigo = caminho_sem_sobrescrever(
                ARQUIVO_CSV_LOG.parent, f"{ARQUIVO_CSV_LOG.stem}_ate_{datetime.now():%Y%m%d}.csv"
            )
            ARQUIVO_CSV_LOG.replace(antigo)
            log.info("Histórico em outro formato guardado como %s; um novo foi iniciado.", antigo.name)

    arquivo_novo = not ARQUIVO_CSV_LOG.exists() or ARQUIVO_CSV_LOG.stat().st_size == 0
    codificacao = "utf-8-sig" if arquivo_novo else "utf-8"
    with ARQUIVO_CSV_LOG.open("a", newline="", encoding=codificacao) as f:
        escritor = csv.writer(f, delimiter=";")
        if arquivo_novo:
            escritor.writerow(CABECALHO_CSV)
        escritor.writerows(linhas)


def _ler_pendentes() -> list[list]:
    arquivo = _arquivo_pendentes()
    if not arquivo.exists():
        return []
    validas, ruins = [], []
    for texto in arquivo.read_text(encoding="utf-8", errors="replace").splitlines():
        if not texto.strip():
            continue
        try:
            linha = json.loads(texto)
            if not isinstance(linha, list):
                raise ValueError("linha não é uma lista")
            validas.append(linha)
        except ValueError:
            ruins.append(texto)
    if ruins:
        guarda = arquivo.with_name(f"historico_pendente_ilegivel_{datetime.now():%Y%m%d_%H%M%S}.txt")
        guarda.write_text("\n".join(ruins) + "\n", encoding="utf-8")
        log.warning("%s linha(s) pendente(s) ilegível(is) guardada(s) em %s.", len(ruins), guarda.name)
    return validas


def registrar_csv(dados_resposta: dict, situacao: str = "analisada"):
    resultado_ia = dados_resposta.get("resultado_ia", {}) or {}
    linha = [
        datetime.now().isoformat(timespec="seconds"),
        dados_resposta.get("tipo_midia", ""),
        dados_resposta.get("arquivo_original", ""),
        dados_resposta.get("arquivo_servidor", ""),
        resultado_ia.get("classe_predita", ""),
        resultado_ia.get("confianca", ""),
        resultado_ia.get("contagem_detectada", ""),
        json.dumps(resultado_ia, ensure_ascii=False),
        situacao,
    ]
    try:
        pendentes = _ler_pendentes()
        _escrever_no_csv(pendentes + [linha])
    except Exception as erro:
        try:
            with _arquivo_pendentes().open("a", encoding="utf-8") as f:
                f.write(json.dumps(linha, ensure_ascii=False) + "\n")
            log.warning("[HISTÓRICO] Não foi possível gravar em %s (%s); a linha entra na planilha "
                        "na próxima gravação.", ARQUIVO_CSV_LOG.name, erro)
        except Exception as erro_pendente:
            log.error("[HISTÓRICO] Linha perdida: nem a planilha nem o arquivo de pendentes aceitaram "
                      "gravação (%s / %s). Dados: %s", erro, erro_pendente, linha)
        return
    if pendentes:
        try:
            _arquivo_pendentes().unlink(missing_ok=True)
            log.info("[HISTÓRICO] %s linha(s) pendente(s) gravada(s) na planilha.", len(pendentes))
        except OSError as erro:
            log.error("[HISTÓRICO] Linhas pendentes gravadas, mas %s não pôde ser apagado: %s",
                      _arquivo_pendentes().name, erro)


def _arquivo_tentativas() -> Path:
    return PASTA_RESULTADOS / "tentativas_envio.json"


def _somar_tentativa(chave: str) -> int:
    dados = _ler_json(_arquivo_tentativas(), {})
    dados[chave] = int(dados.get(chave, 0)) + 1
    _gravar_json(_arquivo_tentativas(), dados)
    return dados[chave]


def _zerar_tentativas(chave: str | None):
    if not chave:
        return
    dados = _ler_json(_arquivo_tentativas(), {})
    if dados.pop(chave, None) is not None:
        _gravar_json(_arquivo_tentativas(), dados)


def _zerar_tentativas_do_arquivo(caminho: Path):
    try:
        if not _ler_json(_arquivo_tentativas(), {}):
            return
        _zerar_tentativas(calcular_hash(caminho))
    except OSError as erro:
        log.warning("Não foi possível atualizar as tentativas de '%s': %s", caminho.name, erro)


def _mover(origem: Path, destino: Path):
    try:
        os.replace(origem, destino)
    except OSError as erro:
        if erro.errno == errno.EXDEV:
            shutil.move(str(origem), str(destino))
        else:
            raise


def _mover_para_erros(caminho_midia: Path, eh_video: bool):
    pasta_erro = PASTA_ERROS_VIDEOS if eh_video else PASTA_ERROS_FOTOS
    if caminho_midia.exists():
        _mover(caminho_midia, caminho_sem_sobrescrever(pasta_erro, caminho_midia.name))


def _classificar_http(codigo: int) -> str:
    if codigo in (408, 429, 502, 503, 504, 507):
        return REDE
    if codigo in (401, 403):
        return CONFIGURACAO
    if codigo in (400, 413, 415, 422):
        return ERRO
    return REPETIR


def _detalhe_erro(resposta) -> str:
    try:
        return str(resposta.json().get("detail", resposta.text))
    except Exception:
        return getattr(resposta, "text", "") or str(getattr(resposta, "status_code", ""))


def url_base_servidor() -> str:
    url = SERVIDOR_FEKSA_URL.rstrip("/")
    return url[: -len("/analisar")] if url.endswith("/analisar") else url


def baixar_imagem_marcada(nome_servidor: str, nome_base: str) -> Path | None:
    headers = {"X-API-Key": API_KEY} if API_KEY else {}
    resposta = requests.get(
        f"{url_base_servidor()}/imagem/{quote(nome_servidor)}",
        headers=headers,
        timeout=TIMEOUT_FOTO_SEG,
    )
    resposta.raise_for_status()
    pasta = PASTA_RESULTADOS / "imagens_marcadas"
    pasta.mkdir(parents=True, exist_ok=True)
    destino = caminho_sem_sobrescrever(pasta, f"{nome_base}_marcada.jpg")
    destino.write_bytes(resposta.content)
    return destino


def montar_quadrante(lote: str, pasta_destino: Path, arquivos_servidor: list[str] | None = None) -> dict:
    headers = {"X-API-Key": API_KEY} if API_KEY else {}
    corpo = {"arquivos_servidor": arquivos_servidor} if arquivos_servidor is not None else None
    resposta = requests.post(f"{url_base_servidor()}/quadrante/{quote(lote)}", headers=headers,
                             json=corpo, timeout=TIMEOUT_QUADRANTE_SEG)
    if resposta.status_code >= 400:
        raise RuntimeError(f"O servidor não montou o quadrante: {_detalhe_erro(resposta)}")
    dados = resposta.json()
    resultado = dados["resultado_quadrante"]
    nome = resultado.get("imagem_marcada")
    if nome:
        imagem = requests.get(f"{url_base_servidor()}/imagem/{quote(nome)}", headers=headers, timeout=TIMEOUT_VIDEO_SEG)
        imagem.raise_for_status()
        pasta_destino.mkdir(parents=True, exist_ok=True)
        (pasta_destino / "quadrante.jpg").write_bytes(imagem.content)
        resultado["imagem_local"] = "quadrante.jpg"
    return resultado


def enviar_midia(caminho_midia: Path) -> bool:
    status, _, _ = enviar_midia_detalhado(caminho_midia)
    return status == OK


def _completar_registro_local(dados: dict, nome_base: str):
    nome_imagem = dados["resultado_ia"].get("imagem_marcada")
    if isinstance(nome_imagem, str) and nome_imagem:
        try:
            local = baixar_imagem_marcada(nome_imagem, nome_base)
            dados["resultado_ia"]["imagem_marcada_local"] = local.relative_to(PASTA_RESULTADOS).as_posix()
        except Exception as erro:
            log.warning("[AVISO] Não foi possível baixar a imagem marcada de '%s': %s", nome_base, erro)
    try:
        caminho_json = caminho_sem_sobrescrever(PASTA_RESULTADOS, f"{nome_base}_resultado.json")
        caminho_json.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as erro:
        log.error("[AVISO] Não foi possível gravar o JSON de '%s': %s", nome_base, erro)


def enviar_midia_detalhado(
    caminho_midia: Path,
    conf: float | None = None,
    lote: str | None = None,
    tentativas_maximas: int | None = None,
    nome_envio: str | None = None,
):
    eh_video = caminho_midia.suffix.lower() in EXTENSOES_VIDEO
    tipo = "vídeo" if eh_video else "foto"
    timeout_seg = TIMEOUT_VIDEO_SEG if eh_video else TIMEOUT_FOTO_SEG
    limite = TENTATIVAS_MAXIMAS if tentativas_maximas is None else tentativas_maximas
    nome_envio = nome_envio or caminho_midia.name
    nome_base = Path(nome_envio).stem

    headers = {}
    if API_KEY:
        headers["X-API-Key"] = API_KEY
    dados_formulario = {}
    if conf is not None:
        dados_formulario["conf"] = str(conf)
    if lote:
        dados_formulario["lote"] = lote
    dados_formulario = dados_formulario or None

    log.info("[ENVIO] Enviando %s '%s' para o servidor do Feksa...", tipo, nome_envio)
    dados = None
    chave_tentativa = None

    try:
        with caminho_midia.open("rb") as f:
            arquivos = {"arquivo": (nome_envio, f, "application/octet-stream")}
            resposta = requests.post(
                SERVIDOR_FEKSA_URL,
                files=arquivos,
                data=dados_formulario,
                headers=headers,
                timeout=timeout_seg,
            )

        codigo = getattr(resposta, "status_code", 200)
        if isinstance(codigo, int) and codigo >= 400:
            acao = _classificar_http(codigo)
            detalhe = _detalhe_erro(resposta)
            if acao == REPETIR:
                chave_tentativa = calcular_hash(caminho_midia)
                n = _somar_tentativa(chave_tentativa)
                if n < limite:
                    log.warning("[ERRO DO SERVIDOR %s] '%s' (tentativa %s de %s): %s",
                                codigo, nome_envio, n, limite, detalhe)
                    return REPETIR, None, detalhe
                acao = ERRO
            if acao == ERRO:
                log.error("[ERRO] '%s' recusada pelo servidor (%s): %s; movida para midias_com_erro.",
                          nome_envio, codigo, detalhe)
                if chave_tentativa:
                    _zerar_tentativas(chave_tentativa)
                else:
                    _zerar_tentativas_do_arquivo(caminho_midia)
                _mover_para_erros(caminho_midia, eh_video)
                return ERRO, None, detalhe
            if acao == CONFIGURACAO:
                log.error("[CONFIGURAÇÃO] O servidor recusou a chave de acesso (%s). Confira FEKSA_API_KEY.", codigo)
                return CONFIGURACAO, None, detalhe
            log.warning("[SERVIDOR INDISPONÍVEL %s] '%s' continua na fila: %s", codigo, nome_envio, detalhe)
            return REDE, None, detalhe

        resposta.raise_for_status()
        dados = resposta.json()
        if (
            not isinstance(dados, dict)
            or dados.get("status") != "sucesso"
            or not isinstance(dados.get("resultado_ia"), dict)
        ):
            raise ValueError("Resposta inválida do servidor: estrutura JSON inesperada.")

        log.info("[RESULTADO] %s (%s) -> %s", nome_envio, tipo, dados.get("resultado_ia"))
        if dados["resultado_ia"].get("analise_concluida") is not True:
            mensagem = "O servidor não confirmou a conclusão da análise; a mídia não será removida."
            log.error("[ERRO] '%s': %s", nome_envio, mensagem)
            _mover_para_erros(caminho_midia, eh_video)
            _completar_registro_local(dados, nome_base)
            registrar_csv(dados, situacao="nao_confirmada")
            return NAO_CONCLUIDA, dados, mensagem

        pasta_enviada = PASTA_ENVIADAS_VIDEOS if eh_video else PASTA_ENVIADAS_FOTOS
        caminho_enviado = caminho_sem_sobrescrever(pasta_enviada, caminho_midia.name)
        _mover(caminho_midia, caminho_enviado)
        try:
            registrar_midia_processada(
                caminho_enviado,
                PASTA_ENVIADAS,
                ARQUIVO_CONTROLE_RETENCAO,
            )
        except Exception:
            _mover(caminho_enviado, caminho_midia)
            raise

        _zerar_tentativas_do_arquivo(caminho_enviado)
        _completar_registro_local(dados, nome_base)
        registrar_csv(dados, situacao="analisada")
        return OK, dados, None

    except requests.RequestException as erro:
        log.warning("[ERRO DE REDE/SERVIDOR] Falha ao enviar '%s': %s", nome_envio, erro)
        return REDE, dados, str(erro)
    except PermissionError as erro:
        log.warning(
            "[ARQUIVO EM USO] '%s' está aberto em outro programa; nova tentativa no próximo ciclo: %s",
            nome_envio, erro,
        )
        return EM_USO, dados, str(erro)
    except Exception as erro:
        log.error("[ERRO] Falha inesperada em '%s': %s", nome_envio, erro)
        try:
            _mover_para_erros(caminho_midia, eh_video)
        except OSError as erro_mover:
            log.error("[ERRO] Também não foi possível mover '%s' para midias_com_erro: %s",
                      nome_envio, erro_mover)
        return ERRO, dados, str(erro)


def _limpar_retencao():
    try:
        removidas = limpar_midias_do_dia_anterior(PASTA_ENVIADAS, ARQUIVO_CONTROLE_RETENCAO)
        if removidas:
            log.info("[RETENÇÃO] Removidas %s mídia(s) analisada(s) de dias anteriores.", removidas)
    except Exception:
        log.exception("[RETENÇÃO] Falha na limpeza das mídias de dias anteriores.")


def _verificar_espaco():
    try:
        verificar_espaco_e_solicitar_remocao(
            PASTA_ENVIADAS,
            ARQUIVO_CONTROLE_RETENCAO,
            ESPACO_LIVRE_MINIMO_BYTES,
            confirmacao=solicitar_confirmacao_interativa,
        )
    except Exception:
        log.exception("[ESPAÇO] Falha ao verificar o espaço em disco.")


def monitorar_pasta():
    configurar_log()
    preparar_pastas()
    log.info("=== Cliente do Laboratório Iniciado (Fotos e Vídeos) ===")
    log.info("Coloque fotos em: %s", PASTA_ENTRADA_FOTOS)
    log.info("Coloque vídeos em: %s", PASTA_ENTRADA_VIDEOS)
    log.info("Servidor de destino: %s", SERVIDOR_FEKSA_URL)
    log.info("Pressione Ctrl+C para encerrar.\n")

    _limpar_retencao()
    _verificar_espaco()
    ultimo_alerta_espaco = time.monotonic()
    data_ultima_limpeza = datetime.now().date()
    espera_servidor = INTERVALO_VERIFICACAO_SEG

    while True:
        try:
            data_atual = datetime.now().date()
            if data_atual != data_ultima_limpeza:
                _limpar_retencao()
                data_ultima_limpeza = data_atual

            arquivos = sorted(
                p
                for pasta in (PASTA_ENTRADA_FOTOS, PASTA_ENTRADA_VIDEOS)
                for p in pasta.iterdir()
                if p.is_file() and p.suffix.lower() in EXTENSOES_VALIDAS
            )
            espera = INTERVALO_VERIFICACAO_SEG
            for midia in arquivos:
                if not aguardar_arquivo_estavel(midia):
                    continue
                status, _, _ = enviar_midia_detalhado(midia)
                if status in (REDE, CONFIGURACAO):
                    espera_servidor = min(ESPERA_MAXIMA_SERVIDOR_SEG, espera_servidor * 2)
                    espera = espera_servidor
                    log.info("Nova tentativa em %.0f s.", espera)
                    break
                espera_servidor = INTERVALO_VERIFICACAO_SEG
                if status == OK and (time.monotonic() - ultimo_alerta_espaco) >= INTERVALO_ALERTA_ESPACO_SEG:
                    _verificar_espaco()
                    ultimo_alerta_espaco = time.monotonic()

            time.sleep(espera)
        except KeyboardInterrupt:
            log.info("Monitoramento encerrado pelo usuário.")
            break
        except Exception:
            log.exception("[ERRO] Falha inesperada no monitoramento; continuando em 5 s.")
            try:
                time.sleep(5)
            except KeyboardInterrupt:
                log.info("Monitoramento encerrado pelo usuário.")
                break


if __name__ == "__main__":
    monitorar_pasta()
