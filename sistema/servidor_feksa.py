"""
Servidor do Feksa - Recebimento de Fotos e Vídeos e Inferência com IA
=====================================================================
Cria a estrutura de armazenamento para fotos e vídeos enviados pelo laboratório,
executa o modelo de IA treinado para reconhecimento de nematoides (tanto em
imagens estáticas quanto em vídeos) e devolve o resultado em JSON.

Dependências:
    pip install -r requirements.txt   (na raiz do nematode-counter)

Como executar no servidor do Feksa (com GPU):
    uvicorn servidor_feksa:app --host 0.0.0.0 --port 8000 --workers 1
"""

from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
import asyncio
import hashlib
import json
import logging
import os
import re
import secrets
import shutil
import threading
import uuid

from typing import Annotated
import sys

from fastapi import Body, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from gerenciador_armazenamento import limpar_armazenamento_servidor

# ==============================================================================
# CONFIGURAÇÕES (ajuste conforme o ambiente do servidor do Feksa)
# ==============================================================================
BASE_DIR = Path(__file__).resolve().parent
RAIZ_REPOSITORIO = BASE_DIR.parent  # pasta do nematode-counter (código da IA em src/)
PASTA_FOTOS_RECEBIDAS = BASE_DIR / "armazenamento_feksa" / "fotos_recebidas"
PASTA_VIDEOS_RECEBIDOS = BASE_DIR / "armazenamento_feksa" / "videos_recebidos"
PASTA_RESULTADOS = BASE_DIR / "armazenamento_feksa" / "resultados"
PASTA_MARCADAS = BASE_DIR / "armazenamento_feksa" / "imagens_marcadas"
PASTA_DETECCOES = BASE_DIR / "armazenamento_feksa" / "deteccoes"  # caixas de cada foto, para o quadrante
PASTA_LOTES = BASE_DIR / "armazenamento_feksa" / "lotes"  # quais fotos pertencem a cada envio
PASTA_INDICE = BASE_DIR / "armazenamento_feksa" / "indice"  # hash do arquivo -> resposta já calculada

# Configurações podem vir do arquivo .env na raiz do repositório (nunca vai para o GitHub).
try:
    from dotenv import load_dotenv
    load_dotenv(RAIZ_REPOSITORIO / ".env")
except ImportError:
    pass

# Chave de autenticação entre o PC do laboratório e o servidor. Obrigatória: sem ela o
# servidor não sobe (só para testes locais: FEKSA_SEM_CHAVE=1).
API_KEY_ESPERADA = os.getenv("FEKSA_API_KEY", None)
# Maior arquivo aceito (vídeos longos podem ser grandes) e espaço livre mínimo no servidor.
LIMITE_UPLOAD_BYTES = int(float(os.getenv("FEKSA_LIMITE_UPLOAD_MB", "4096")) * 1024 * 1024)
ESPACO_MINIMO_SERVIDOR_BYTES = int(float(os.getenv("FEKSA_MIN_LIVRE_GB", "10")) * 1_000_000_000)

# Modelo treinado (best.pt) e confiança mínima padrão das detecções.
CAMINHO_MODELO = Path(os.getenv(
    "FEKSA_MODELO",
    str(RAIZ_REPOSITORIO / "runs" / "detect" / "treino_nematoides" / "weights" / "best.pt"),
))
CONFIANCA_PADRAO = float(os.getenv("FEKSA_CONF", "0.35"))

EXTENSOES_FOTO = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}
EXTENSOES_VIDEO = {".mp4", ".avi", ".mov", ".mkv", ".wmv"}
EXTENSOES_PERMITIDAS = EXTENSOES_FOTO | EXTENSOES_VIDEO

# Vídeo: 1 = analisa todos os quadros (melhor para o rastreamento); 2 = um a cada dois etc.
PASSO_QUADROS_VIDEO = int(os.getenv("FEKSA_PASSO_QUADROS_VIDEO", "1"))
# Um nematoide rastreado só conta se aparecer em pelo menos esse número de quadros analisados.
MIN_QUADROS_POR_NEMATOIDE = int(os.getenv("FEKSA_MIN_QUADROS", "3"))
INTERVALO_LIMPEZA_SEG = 60 * 60
TAREFA_LIMPEZA = None
LOCK_INFERENCIA = asyncio.Lock()
LOCK_QUADRANTE = asyncio.Lock()  # costura usa CPU: uma de cada vez, sem bloquear as análises na GPU
EM_ANDAMENTO: dict = {}  # chave do arquivo -> análise rodando agora (reenvios esperam por ela)
logger = logging.getLogger(__name__)

for pasta in (PASTA_FOTOS_RECEBIDAS, PASTA_VIDEOS_RECEBIDOS, PASTA_RESULTADOS, PASTA_MARCADAS,
              PASTA_DETECCOES, PASTA_LOTES, PASTA_INDICE):
    pasta.mkdir(parents=True, exist_ok=True)

sys.path.insert(0, str(RAIZ_REPOSITORIO / "src"))

# ==============================================================================
# CARREGAMENTO E EXECUÇÃO DO MODELO DE IA
# ==============================================================================
MODELO_IA = None
IDENTIDADE_MODELO = ""  # muda quando o best.pt ou os parâmetros mudam: invalida respostas guardadas
DISPOSITIVO = None
NOME_DISPOSITIVO = ""
ERRO_MODELO = None


def carregar_modelo():
    """
    Carrega o modelo YOLOv11 treinado (best.pt) uma única vez, na GPU se houver.
    Se o arquivo não existir, o servidor sobe mesmo assim e o /saude mostra o problema.
    """
    global DISPOSITIVO, NOME_DISPOSITIVO, ERRO_MODELO, IDENTIDADE_MODELO
    if not CAMINHO_MODELO.is_file():
        ERRO_MODELO = f"Modelo não encontrado em {CAMINHO_MODELO}"
        logger.error(ERRO_MODELO)
        return None

    from contagem import carregar_modelo as carregar_yolo, escolher_dispositivo

    DISPOSITIVO, NOME_DISPOSITIVO = escolher_dispositivo()
    modelo = carregar_yolo(CAMINHO_MODELO)
    h = hashlib.sha256()
    with CAMINHO_MODELO.open("rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    h.update(f"|{PASSO_QUADROS_VIDEO}|{MIN_QUADROS_POR_NEMATOIDE}".encode())
    IDENTIDADE_MODELO = h.hexdigest()[:12]
    ERRO_MODELO = None
    logger.info("Modelo %s carregado em %s", CAMINHO_MODELO.name, NOME_DISPOSITIVO)
    return modelo


def executar_ia_foto(caminho_imagem: Path, conf: float | None = None) -> dict:
    """Executa a IA em uma foto estática salva no servidor do Feksa."""
    if MODELO_IA is None:
        raise RuntimeError(ERRO_MODELO or "Modelo de IA não foi carregado.")

    from contagem import analisar_imagem

    conf = CONFIANCA_PADRAO if conf is None else conf
    marcada = PASTA_MARCADAS / f"{caminho_imagem.stem}.jpg"
    resultado = analisar_imagem(MODELO_IA, caminho_imagem, conf, DISPOSITIVO, salvar_marcada=marcada, com_caixas=True)
    # as caixas ficam no servidor (para montar o quadrante); a resposta leva só a contagem
    (PASTA_DETECCOES / f"{caminho_imagem.stem}.json").write_text(
        json.dumps(resultado.pop("deteccoes"), ensure_ascii=False), encoding="utf-8"
    )
    resultado.update({
        "analise_concluida": True,  # inclusive quando nenhuma detecção foi encontrada
        "confianca_minima": conf,
        "imagem_marcada": marcada.name,
        "tamanho_arquivo_bytes": caminho_imagem.stat().st_size,
    })
    return resultado


def executar_ia_video(caminho_video: Path, conf: float | None = None) -> dict:
    """
    Executa a IA em um vídeo salvo no servidor do Feksa, rastreando cada nematoide
    (YOLO + ByteTrack) para não contar o mesmo indivíduo em vários quadros.
    """
    if MODELO_IA is None:
        raise RuntimeError(ERRO_MODELO or "Modelo de IA não foi carregado.")

    from contagem import analisar_video

    conf = CONFIANCA_PADRAO if conf is None else conf
    marcada = PASTA_MARCADAS / f"{caminho_video.stem}.jpg"
    resultado = analisar_video(
        MODELO_IA, caminho_video, conf, DISPOSITIVO,
        salvar_quadro=marcada,
        vid_stride=PASSO_QUADROS_VIDEO,
        min_quadros_por_id=MIN_QUADROS_POR_NEMATOIDE,
    )
    resultado.update({
        "analise_concluida": True,
        "confianca_minima": conf,
        "imagem_marcada": marcada.name if marcada.exists() else None,
        "tamanho_arquivo_bytes": caminho_video.stat().st_size,
    })
    return resultado


async def limpar_armazenamento_periodicamente():
    while True:
        await asyncio.sleep(INTERVALO_LIMPEZA_SEG)
        try:
            removidos = await asyncio.to_thread(
                limpar_armazenamento_servidor,
                (PASTA_FOTOS_RECEBIDAS, PASTA_VIDEOS_RECEBIDOS, PASTA_MARCADAS, PASTA_DETECCOES, PASTA_LOTES, PASTA_INDICE),
                PASTA_RESULTADOS,
            )
        except OSError:
            logger.exception("Falha ao limpar mídias antigas do armazenamento do servidor.")
        else:
            if removidos:
                logger.info("Limpeza de retenção removeu %s arquivo(s) antigo(s).", removidos)


def verificar_configuracao():
    """Recusa subir sem chave de acesso: com --host 0.0.0.0, qualquer máquina da rede poderia enviar arquivos."""
    sem_chave = os.getenv("FEKSA_SEM_CHAVE", "").strip().lower() in {"1", "true", "s", "sim"}
    if not API_KEY_ESPERADA and not sem_chave:
        raise RuntimeError(
            "FEKSA_API_KEY não definida. Coloque a chave no arquivo .env do servidor "
            "(ou FEKSA_SEM_CHAVE=1 apenas para testes locais)."
        )
    if not API_KEY_ESPERADA:
        logger.warning("Servidor SEM chave de acesso (FEKSA_SEM_CHAVE=1). Use só para testes locais.")


async def ao_iniciar():
    global MODELO_IA
    global TAREFA_LIMPEZA
    verificar_configuracao()
    MODELO_IA = carregar_modelo()
    removidos = await asyncio.to_thread(
        limpar_armazenamento_servidor,
        (PASTA_FOTOS_RECEBIDAS, PASTA_VIDEOS_RECEBIDOS, PASTA_MARCADAS, PASTA_DETECCOES, PASTA_LOTES, PASTA_INDICE),
        PASTA_RESULTADOS,
    )
    if removidos:
        logger.info("Limpeza inicial removeu %s arquivo(s) antigo(s).", removidos)
    TAREFA_LIMPEZA = asyncio.create_task(limpar_armazenamento_periodicamente())


async def ao_encerrar():
    global TAREFA_LIMPEZA
    if TAREFA_LIMPEZA is not None:
        TAREFA_LIMPEZA.cancel()
        try:
            await TAREFA_LIMPEZA
        except asyncio.CancelledError:
            pass
        TAREFA_LIMPEZA = None


@asynccontextmanager
async def lifespan(_: FastAPI):
    await ao_iniciar()
    try:
        yield
    finally:
        await ao_encerrar()


app = FastAPI(
    title="Servidor Feksa - Análise de Nematoides (Fotos e Vídeos)",
    version="2.0.0",
    lifespan=lifespan,
)


LOTE_VALIDO = re.compile(r"[A-Za-z0-9_\-]{1,100}")


_LOCK_LOTES = threading.Lock()


def _registrar_no_lote(lote: str, nome_original: str, caminho_midia: Path, tipo_midia: str):
    with _LOCK_LOTES:  # dois envios do mesmo lote ao mesmo tempo não podem perder uma foto
        arquivo = PASTA_LOTES / f"{lote}.json"
        itens = json.loads(arquivo.read_text(encoding="utf-8")) if arquivo.exists() else []
        item = {"arquivo_original": nome_original, "arquivo_servidor": caminho_midia.name, "tipo_midia": tipo_midia}
        if item not in itens:
            itens.append(item)
        temporario = arquivo.with_name(arquivo.name + ".tmp")
        temporario.write_text(json.dumps(itens, ensure_ascii=False, indent=2), encoding="utf-8")
        temporario.replace(arquivo)


def executar_quadrante(lote: str, arquivos_servidor: list[str] | None = None) -> dict:
    """
    Costura as fotos do lote (com sobreposição) e conta cada nematoide uma vez só.
    `arquivos_servidor`: se vier, só essas fotos entram (as que o laboratório arquivou como analisadas).
    """
    from quadrante import montar_quadrante

    arquivo = PASTA_LOTES / f"{lote}.json"
    if not arquivo.exists():
        raise FileNotFoundError(f"Lote '{lote}' não encontrado no servidor (fotos com mais de 48 h são apagadas).")
    fotos = []
    for item in json.loads(arquivo.read_text(encoding="utf-8")):
        if item["tipo_midia"] != "foto":
            continue
        if arquivos_servidor is not None and item["arquivo_servidor"] not in arquivos_servidor:
            continue
        caminho = PASTA_FOTOS_RECEBIDAS / item["arquivo_servidor"]
        deteccoes = PASTA_DETECCOES / f"{caminho.stem}.json"
        if caminho.exists() and deteccoes.exists():
            fotos.append({
                "caminho": caminho,
                "nome": item["arquivo_original"],
                "deteccoes": json.loads(deteccoes.read_text(encoding="utf-8")),
            })
    if not fotos:
        raise FileNotFoundError(f"O lote '{lote}' não tem fotos analisadas.")
    nomes = [MODELO_IA.names[i] for i in sorted(MODELO_IA.names)] if MODELO_IA is not None else []
    destino = PASTA_MARCADAS / f"quadrante_{lote}.jpg"
    resultado = montar_quadrante(fotos, nomes, destino)
    resultado.update({"analise_concluida": True, "imagem_marcada": destino.name})
    return resultado


class ArquivoGrandeDemais(Exception):
    pass


def _salvar_upload_com_hash(origem, destino: Path, limite_bytes: int) -> str:
    """Grava o upload em blocos, calculando o SHA-256 e parando se passar do limite."""
    h = hashlib.sha256()
    total = 0
    try:
        with destino.open("wb") as buffer:
            while True:
                bloco = origem.read(1 << 20)
                if not bloco:
                    break
                total += len(bloco)
                if total > limite_bytes:
                    raise ArquivoGrandeDemais(
                        f"Arquivo maior que o limite de {limite_bytes // (1024 * 1024)} MB (FEKSA_LIMITE_UPLOAD_MB)."
                    )
                h.update(bloco)
                buffer.write(bloco)
    except BaseException:
        destino.unlink(missing_ok=True)
        raise
    return h.hexdigest()


def _resposta_em_cache(chave: str) -> dict | None:
    """Resposta já calculada para o mesmo arquivo, confiança e modelo (enquanto o servidor guardar)."""
    indice = PASTA_INDICE / f"{chave}.json"
    try:
        nome_salvo = json.loads(indice.read_text(encoding="utf-8"))["arquivo_servidor"]
        resposta = json.loads((PASTA_RESULTADOS / f"{Path(nome_salvo).stem}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError, KeyError):
        return None
    pasta = PASTA_VIDEOS_RECEBIDOS if resposta.get("tipo_midia") == "video" else PASTA_FOTOS_RECEBIDAS
    if not (pasta / nome_salvo).exists():
        return None
    _renovar_prazo(nome_salvo, chave, resposta.get("tipo_midia"))
    return resposta


def _renovar_prazo(nome_salvo: str, chave: str, tipo_midia: str | None):
    """Reaproveitar uma análise conta como uso: os arquivos dela ganham mais 48 h no servidor."""
    stem = Path(nome_salvo).stem
    pasta = PASTA_VIDEOS_RECEBIDOS if tipo_midia == "video" else PASTA_FOTOS_RECEBIDAS
    for caminho in (pasta / nome_salvo, PASTA_RESULTADOS / f"{stem}.json", PASTA_DETECCOES / f"{stem}.json",
                    PASTA_MARCADAS / f"{stem}.jpg", PASTA_INDICE / f"{chave}.json"):
        try:
            if caminho.exists():
                os.utime(caminho, None)
        except OSError:
            pass


def _autorizar(x_api_key: str | None):
    if API_KEY_ESPERADA and not secrets.compare_digest(
        (x_api_key or "").encode("utf-8"), API_KEY_ESPERADA.encode("utf-8")
    ):
        raise HTTPException(status_code=401, detail="Chave de API inválida.")


# ==============================================================================
# ROTAS DA API
# ==============================================================================
@app.get("/saude")
def verificar_saude():
    """Verifica se o servidor do Feksa e o modelo estão ativos."""
    return {
        "status": "online",
        "modelo_carregado": MODELO_IA is not None,
        "modelo": CAMINHO_MODELO.name,
        "erro_modelo": ERRO_MODELO,
        "dispositivo": NOME_DISPOSITIVO,
        "classes": [MODELO_IA.names[i] for i in sorted(MODELO_IA.names)] if MODELO_IA is not None else [],
        "confianca_padrao": CONFIANCA_PADRAO,
        "formatos_foto": sorted(EXTENSOES_FOTO),
        "formatos_video": sorted(EXTENSOES_VIDEO),
    }


@app.post("/analisar")
async def receber_e_analisar_midia(
    arquivo: UploadFile = File(...),
    x_api_key: str | None = Header(default=None),
    conf: Annotated[float | None, Form()] = None,
    lote: Annotated[str | None, Form()] = None,
):
    """
    Recebe uma foto ou vídeo do computador do laboratório, salva na pasta
    correspondente no servidor do Feksa, executa a IA e devolve o resultado em JSON.

    O mesmo arquivo (mesmo conteúdo, mesma confiança) nunca é analisado duas vezes:
    se ele chegar de novo (reenvio depois de timeout, planilha travada etc.), a resposta
    guardada é devolvida; se a primeira análise ainda estiver rodando, o reenvio espera por ela.
    """
    _autorizar(x_api_key)
    if MODELO_IA is None:
        # 503 mantém a mídia na fila do laboratório para nova tentativa
        raise HTTPException(status_code=503, detail=ERRO_MODELO or "Modelo de IA não foi carregado.")
    if conf is not None and not 0.0 < conf < 1.0:
        raise HTTPException(status_code=400, detail="A confiança mínima precisa estar entre 0 e 1.")
    if lote is not None and not LOTE_VALIDO.fullmatch(lote):
        raise HTTPException(status_code=400, detail="Identificador de lote inválido.")

    nome_original = Path(arquivo.filename or "midia.jpg").name
    extensao = Path(nome_original).suffix.lower()
    if extensao not in EXTENSOES_PERMITIDAS:
        raise HTTPException(
            status_code=400,
            detail=f"Formato '{extensao}' não suportado. Use: {sorted(EXTENSOES_PERMITIDAS)}",
        )

    eh_video = extensao in EXTENSOES_VIDEO
    tipo_midia = "video" if eh_video else "foto"
    pasta_destino = PASTA_VIDEOS_RECEBIDOS if eh_video else PASTA_FOTOS_RECEBIDAS

    if shutil.disk_usage(pasta_destino).free < ESPACO_MINIMO_SERVIDOR_BYTES:
        # 507: a mídia fica na fila do laboratório até liberarem espaço no servidor
        raise HTTPException(status_code=507, detail="Servidor sem espaço em disco para receber mídias.")

    temporario = pasta_destino / f".recebendo_{uuid.uuid4().hex}{extensao}"
    try:
        sha = await asyncio.to_thread(_salvar_upload_com_hash, arquivo.file, temporario, LIMITE_UPLOAD_BYTES)
    except ArquivoGrandeDemais as erro:
        raise HTTPException(status_code=413, detail=str(erro)) from erro
    finally:
        await arquivo.close()

    conf_usada = CONFIANCA_PADRAO if conf is None else conf
    chave = f"{sha}_{conf_usada:.4f}_{IDENTIDADE_MODELO}"

    # cache, análise em andamento e registro da nova análise sem nenhum await no meio: no asyncio
    # isso é atômico, então dois envios do mesmo arquivo nunca disparam duas análises
    resposta = _resposta_em_cache(chave)
    if resposta is None and chave in EM_ANDAMENTO:
        try:
            resposta = await asyncio.shield(EM_ANDAMENTO[chave])
        except Exception as erro:
            temporario.unlink(missing_ok=True)
            raise HTTPException(status_code=500, detail=f"Erro ao executar a IA ({tipo_midia}): {erro}") from erro
    if resposta is not None:
        temporario.unlink(missing_ok=True)
        logger.info("Mídia '%s' já analisada; devolvendo a resposta guardada.", nome_original)
        if lote:
            await asyncio.to_thread(_registrar_no_lote, lote, nome_original,
                                    Path(resposta["arquivo_servidor"]), tipo_midia)
        # o nome é o deste envio (o mesmo conteúdo pode ter chegado antes com outro nome)
        return JSONResponse(content={**resposta, "arquivo_original": nome_original, "reaproveitada": True},
                            status_code=200)

    carimbo = datetime.now().strftime("%Y%m%d_%H%M%S")
    id_unico = uuid.uuid4().hex[:8]
    nome_salvo = f"{carimbo}_{id_unico}_{nome_original}"
    caminho_midia = pasta_destino / nome_salvo
    temporario.replace(caminho_midia)

    futuro = asyncio.get_running_loop().create_future()
    EM_ANDAMENTO[chave] = futuro
    try:
        async with LOCK_INFERENCIA:
            if eh_video:
                analise = await asyncio.to_thread(executar_ia_video, caminho_midia, conf)
            else:
                analise = await asyncio.to_thread(executar_ia_foto, caminho_midia, conf)

        resposta = {
            "status": "sucesso",
            "tipo_midia": tipo_midia,
            "arquivo_original": nome_original,
            "arquivo_servidor": nome_salvo,
            "processado_em": datetime.now().isoformat(timespec="seconds"),
            "resultado_ia": analise,
        }
        caminho_json = PASTA_RESULTADOS / f"{Path(nome_salvo).stem}.json"
        await asyncio.to_thread(
            caminho_json.write_text,
            json.dumps(resposta, ensure_ascii=False, indent=2),
            "utf-8",
        )
        if analise.get("analise_concluida") is True:
            await asyncio.to_thread(
                (PASTA_INDICE / f"{chave}.json").write_text,
                json.dumps({"arquivo_servidor": nome_salvo}),
                "utf-8",
            )
        futuro.set_result(resposta)
    except Exception as erro:
        futuro.set_exception(erro)
        futuro.exception()  # marca a exceção como tratada (pode não haver ninguém esperando)
        raise HTTPException(
            status_code=500,
            detail=f"Erro ao executar a IA em '{nome_salvo}' ({tipo_midia}): {erro}",
        ) from erro
    finally:
        EM_ANDAMENTO.pop(chave, None)

    if lote:
        await asyncio.to_thread(_registrar_no_lote, lote, nome_original, caminho_midia, tipo_midia)
    return JSONResponse(content=resposta, status_code=200)


@app.get("/imagem/{nome}")
def baixar_imagem_marcada(nome: str, x_api_key: str | None = Header(default=None)):
    """Devolve a foto (ou o quadro do vídeo) com as detecções desenhadas."""
    _autorizar(x_api_key)
    caminho = PASTA_MARCADAS / Path(nome).name
    if Path(nome).name != nome or not caminho.is_file():
        raise HTTPException(status_code=404, detail="Imagem marcada não encontrada.")
    return FileResponse(caminho, media_type="image/jpeg")


class PedidoQuadrante(BaseModel):
    arquivos_servidor: list[str] | None = None


@app.post("/quadrante/{lote}")
async def montar_quadrante_do_lote(
    lote: str,
    x_api_key: str | None = Header(default=None),
    pedido: Annotated[PedidoQuadrante | None, Body()] = None,
):
    """
    Junta as fotos já analisadas de um lote num quadrante único (costura pelas bordas
    sobrepostas) e devolve a contagem sem repetir o nematoide que aparece em duas fotos.
    """
    _autorizar(x_api_key)
    if not LOTE_VALIDO.fullmatch(lote):
        raise HTTPException(status_code=400, detail="Identificador de lote inválido.")
    arquivos = pedido.arquivos_servidor if pedido is not None else None
    try:
        async with LOCK_QUADRANTE:
            resultado = await asyncio.to_thread(executar_quadrante, lote, arquivos)
    except FileNotFoundError as erro:
        raise HTTPException(status_code=404, detail=str(erro)) from erro
    except Exception as erro:
        raise HTTPException(status_code=500, detail=f"Erro ao montar o quadrante: {erro}") from erro

    resposta = {
        "status": "sucesso",
        "lote": lote,
        "processado_em": datetime.now().isoformat(timespec="seconds"),
        "resultado_quadrante": resultado,
    }
    await asyncio.to_thread(
        (PASTA_RESULTADOS / f"quadrante_{lote}.json").write_text,
        json.dumps(resposta, ensure_ascii=False, indent=2),
        "utf-8",
    )
    return JSONResponse(content=resposta, status_code=200)
