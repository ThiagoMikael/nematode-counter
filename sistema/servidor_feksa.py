"""
Servidor do Feksa - Recebimento de Fotos e Vídeos e Inferência com IA
=====================================================================
Cria a estrutura de armazenamento para fotos e vídeos enviados pelo laboratório,
executa o modelo de IA treinado para reconhecimento de nematoides (tanto em
imagens estáticas quanto em vídeos) e devolve o resultado em JSON.

Dependências:
    pip install fastapi uvicorn python-multipart opencv-python

Como executar no servidor do Feksa (com GPU):
    uvicorn servidor_feksa:app --host 0.0.0.0 --port 8000 --workers 1
"""

from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
import asyncio
import json
import logging
import os
import shutil
import uuid

from fastapi import FastAPI, File, Header, HTTPException, UploadFile
from fastapi.responses import JSONResponse

from gerenciador_armazenamento import limpar_armazenamento_servidor

# ==============================================================================
# CONFIGURAÇÕES (ajuste conforme o ambiente do servidor do Feksa)
# ==============================================================================
BASE_DIR = Path(__file__).resolve().parent
PASTA_FOTOS_RECEBIDAS = BASE_DIR / "armazenamento_feksa" / "fotos_recebidas"
PASTA_VIDEOS_RECEBIDOS = BASE_DIR / "armazenamento_feksa" / "videos_recebidos"
PASTA_RESULTADOS = BASE_DIR / "armazenamento_feksa" / "resultados"

# Chave simples de autenticação entre o PC do laboratório e o servidor.
# Deixe como None para desativar durante testes iniciais em rede local.
API_KEY_ESPERADA = os.getenv("FEKSA_API_KEY", None)

EXTENSOES_FOTO = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}
EXTENSOES_VIDEO = {".mp4", ".avi", ".mov", ".mkv", ".wmv"}
EXTENSOES_PERMITIDAS = EXTENSOES_FOTO | EXTENSOES_VIDEO

# Para análise de vídeo por amostragem de frames (ex.: analisar 2 frames por segundo).
FRAMES_POR_SEGUNDO_ANALISE = 2
INTERVALO_LIMPEZA_SEG = 60 * 60
TAREFA_LIMPEZA = None
LOCK_INFERENCIA = asyncio.Lock()
logger = logging.getLogger(__name__)

for pasta in (PASTA_FOTOS_RECEBIDAS, PASTA_VIDEOS_RECEBIDOS, PASTA_RESULTADOS):
    pasta.mkdir(parents=True, exist_ok=True)

# ==============================================================================
# CARREGAMENTO E EXECUÇÃO DO MODELO DE IA
# ==============================================================================
MODELO_IA = None


def carregar_modelo():
    """
    Carrega o modelo de IA treinado uma única vez na GPU na inicialização.
    Substituuir pelo carregamento real do modelo .
    """

    return "MODELO_EXEMPLO_CARREGADO"


def executar_ia_foto(caminho_imagem: Path) -> dict:
    """
    Executa a IA em uma foto estática salva no servidor do Feksa.
    Substitua a lógica de exemplo pela inferência real do modelo.
    """
    if MODELO_IA is None:
        raise RuntimeError("Modelo de IA não foi carregado.")

    # --- INÍCIO DA LÓGICA DA IA PARA FOTO (SUBSTITUIR PELO SEU CÓDIGO) ---
    # predicoes = MODELO_IA(str(caminho_imagem), device=0)
    tamanho_bytes = caminho_imagem.stat().st_size
    return {
        "classe_predita": "[SUBSTITUIR_PELA_CLASSE_DA_IA]",
        "confianca": 0.0,
        "contagem_detectada": 0,
        "analise_concluida": False,
        "observacoes": "Inferência de exemplo em foto; conecte seu modelo em executar_ia_foto().",
        "tamanho_arquivo_bytes": tamanho_bytes,
    }
    # --- FIM DA LÓGICA DA IA PARA FOTO ---


def executar_ia_video(caminho_video: Path) -> dict:
    """
    Executa a IA em um vídeo salvo no servidor do Feksa.
    Lê os metadados e percorre os frames com OpenCV.
    """
    if MODELO_IA is None:
        raise RuntimeError("Modelo de IA não foi carregado.")

    try:
        import cv2
    except ImportError as erro:
        raise RuntimeError(
            "OpenCV não está instalado no servidor. Execute: pip install opencv-python"
        ) from erro

    # --- OPÇÃO 1: TRACKING CONTÍNUO (recomendado para contar nematoides sem duplicar) ---
    # Exemplo com Ultralytics YOLO + ByteTrack:
    # resultados = MODELO_IA.track(
    #     source=str(caminho_video),
    #     tracker="bytetrack.yaml",
    #     device=0,
    #     stream=True,
    # )
    # ids_unicos = set()
    # for r in resultados:
    #     if r.boxes.id is not None:
    #         ids_unicos.update(r.boxes.id.int().tolist())

    # --- OPÇÃO 2: LEITURA POR AMOSTRAGEM DE FRAMES COM OPENCV ---
    captura = cv2.VideoCapture(str(caminho_video))
    if not captura.isOpened():
        raise RuntimeError(f"Não foi possível abrir o vídeo: {caminho_video.name}")

    try:
        fps_video = captura.get(cv2.CAP_PROP_FPS) or 30.0
        total_frames = int(captura.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        duracao_seg = round(total_frames / fps_video, 2) if fps_video > 0 else 0.0
        passo_frames = max(1, int(round(fps_video / FRAMES_POR_SEGUNDO_ANALISE)))

        frames_analisados = 0
        indice_frame = 0

        while True:
            ok, frame = captura.read()
            if not ok:
                break

            if indice_frame % passo_frames == 0:
                # Conecte aqui a inferência do seu modelo para cada `frame` (numpy array BGR)
                # Ex.: pred = MODELO_IA(frame, device=0)
                frames_analisados += 1

            indice_frame += 1
    finally:
        captura.release()

    return {
        "classe_predita": "[SUBSTITUIR_PELA_CLASSE_DA_IA]",
        "confianca": 0.0,
        "contagem_detectada": 0,
        "analise_concluida": False,
        "duracao_video_seg": duracao_seg,
        "fps_original": round(fps_video, 2),
        "total_frames": total_frames,
        "frames_analisados": frames_analisados,
        "observacoes": "Inferência de exemplo em vídeo; conecte seu modelo em executar_ia_video().",
        "tamanho_arquivo_bytes": caminho_video.stat().st_size,
    }


async def limpar_armazenamento_periodicamente():
    while True:
        await asyncio.sleep(INTERVALO_LIMPEZA_SEG)
        try:
            removidos = await asyncio.to_thread(
                limpar_armazenamento_servidor,
                (PASTA_FOTOS_RECEBIDAS, PASTA_VIDEOS_RECEBIDOS),
                PASTA_RESULTADOS,
            )
        except OSError:
            logger.exception("Falha ao limpar mídias antigas do armazenamento do servidor.")
        else:
            if removidos:
                logger.info("Limpeza de retenção removeu %s arquivo(s) antigo(s).", removidos)


async def ao_iniciar():
    global MODELO_IA
    global TAREFA_LIMPEZA
    MODELO_IA = carregar_modelo()
    removidos = await asyncio.to_thread(
        limpar_armazenamento_servidor,
        (PASTA_FOTOS_RECEBIDAS, PASTA_VIDEOS_RECEBIDOS),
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


def _salvar_upload_em_disco(origem, destino: Path):
    with destino.open("wb") as buffer:
        shutil.copyfileobj(origem, buffer)


# ==============================================================================
# ROTAS DA API
# ==============================================================================
@app.get("/saude")
def verificar_saude():
    """Verifica se o servidor do Feksa e o modelo estão ativos."""
    return {
        "status": "online",
        "modelo_carregado": MODELO_IA is not None,
        "formatos_foto": sorted(EXTENSOES_FOTO),
        "formatos_video": sorted(EXTENSOES_VIDEO),
        "pasta_fotos": str(PASTA_FOTOS_RECEBIDAS),
        "pasta_videos": str(PASTA_VIDEOS_RECEBIDOS),
    }


@app.post("/analisar")
async def receber_e_analisar_midia(
    arquivo: UploadFile = File(...),
    x_api_key: str | None = Header(default=None),
):
    """
    Recebe uma foto ou vídeo do computador do laboratório, salva na pasta
    correspondente no servidor do Feksa, executa a IA e devolve o resultado em JSON.
    """
    if API_KEY_ESPERADA and x_api_key != API_KEY_ESPERADA:
        raise HTTPException(status_code=401, detail="Chave de API inválida.")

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

    carimbo = datetime.now().strftime("%Y%m%d_%H%M%S")
    id_unico = uuid.uuid4().hex[:8]
    nome_salvo = f"{carimbo}_{id_unico}_{nome_original}"
    caminho_midia = pasta_destino / nome_salvo

    try:
        await asyncio.to_thread(_salvar_upload_em_disco, arquivo.file, caminho_midia)
    finally:
        await arquivo.close()

    try:
        async with LOCK_INFERENCIA:
            if eh_video:
                analise = await asyncio.to_thread(executar_ia_video, caminho_midia)
            else:
                analise = await asyncio.to_thread(executar_ia_foto, caminho_midia)
    except Exception as erro:
        raise HTTPException(
            status_code=500,
            detail=f"Erro ao executar a IA em '{nome_salvo}' ({tipo_midia}): {erro}",
        ) from erro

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

    return JSONResponse(content=resposta, status_code=200)