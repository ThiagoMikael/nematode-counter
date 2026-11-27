"""Logica de contagem compartilhada entre o terminal (predict.py) e o servidor Feksa."""
import csv
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

BASE_DIR = Path(__file__).resolve().parent.parent
PESOS_PADRAO = BASE_DIR / "runs" / "detect" / "treino_nematoides" / "weights" / "best.pt"
PASTA_RESULTADOS = BASE_DIR / "resultados"
EXTENSOES = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}
IMGSZ = 1280


@dataclass
class ResultadoImagem:
    arquivo: str
    caminho_original: Path
    caminho_marcado: Path
    total: int
    por_classe: dict = field(default_factory=dict)


def listar_imagens(pasta) -> list:
    pasta = Path(pasta)
    return sorted(p for p in pasta.iterdir() if p.is_file() and p.suffix.lower() in EXTENSOES)


def escolher_dispositivo():
    import torch
    if torch.cuda.is_available():
        return 0, f"GPU {torch.cuda.get_device_name(0)}"
    if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
        return "mps", "GPU Apple (MPS)"
    return "cpu", "CPU"


def carregar_modelo(pesos):
    from ultralytics import YOLO
    return YOLO(str(pesos))


def _resumo(modelo, ids_classe: list, confiancas: list) -> dict:
    """Campos comuns da resposta: total, contagem por classe, classe mais frequente e confianca media."""
    nomes = modelo.names
    por_classe = {nomes[i]: ids_classe.count(i) for i in sorted(nomes)}
    if ids_classe:
        classe_predita = nomes[Counter(ids_classe).most_common(1)[0][0]]
        confianca = round(sum(confiancas) / len(confiancas), 4)
    else:
        classe_predita, confianca = "nenhuma", 0.0
    return {
        "classe_predita": classe_predita,
        "confianca": confianca,
        "contagem_detectada": len(ids_classe),
        "contagem_por_classe": por_classe,
    }


def analisar_imagem(modelo, caminho, conf: float = 0.35, device=None, salvar_marcada=None, com_caixas=False) -> dict:
    """Conta as deteccoes de uma foto. Se `salvar_marcada` vier, grava a foto com as caixas.
    Com `com_caixas`, inclui a lista de deteccoes (classe, confianca, caixa xyxy em pixels)."""
    import cv2

    imagem = cv2.imread(str(caminho))
    if imagem is None:
        raise ValueError(f"Não foi possível abrir a foto {Path(caminho).name} (arquivo corrompido ou formato não suportado).")
    r = modelo.predict(source=imagem, conf=conf, imgsz=IMGSZ, device=device, verbose=False)[0]
    ids = [int(c) for c in r.boxes.cls.tolist()] if r.boxes is not None else []
    confs = r.boxes.conf.tolist() if r.boxes is not None else []
    if salvar_marcada:
        Path(salvar_marcada).parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(salvar_marcada), r.plot())
    resumo = _resumo(modelo, ids, confs)
    if com_caixas:
        caixas = r.boxes.xyxy.tolist() if r.boxes is not None else []
        resumo["deteccoes"] = [
            {"classe": modelo.names[c], "confianca": round(cf, 4), "caixa": [round(v, 1) for v in cx]}
            for c, cf, cx in zip(ids, confs, caixas)
        ]
    return resumo


def analisar_video(
    modelo,
    caminho,
    conf: float = 0.35,
    device=None,
    salvar_quadro=None,
    vid_stride: int = 1,
    min_quadros_por_id: int = 3,
) -> dict:
    """Conta nematoides num video rastreando cada um (ByteTrack), para nao contar o mesmo duas vezes.

    Cada ID rastreado vale 1 e recebe a classe que teve na maioria dos quadros.
    IDs vistos em menos de `min_quadros_por_id` quadros sao descartados (ruido de um quadro so).
    Tambem informa o maximo visto num unico quadro, como referencia.
    `salvar_quadro` grava o quadro com mais deteccoes, marcado.
    """
    import cv2

    captura = cv2.VideoCapture(str(caminho))
    if not captura.isOpened():
        raise RuntimeError(f"Nao foi possivel abrir o video: {Path(caminho).name}")
    fps = captura.get(cv2.CAP_PROP_FPS) or 30.0
    total_quadros = int(captura.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    captura.release()

    classes_por_id: dict = {}
    confs_por_id: dict = {}
    max_quadro, quadros, melhor_plot = 0, 0, None

    resultados = modelo.track(
        source=str(caminho), tracker="bytetrack.yaml", stream=True, persist=False,
        conf=conf, imgsz=IMGSZ, device=device, vid_stride=vid_stride, verbose=False,
    )
    for r in resultados:
        quadros += 1
        b = r.boxes
        n = len(b) if b is not None else 0
        if melhor_plot is None or n > max_quadro:
            max_quadro, melhor_plot = n, r.plot()
        if b is None or b.id is None:
            continue
        for tid, c, cf in zip(b.id.int().tolist(), b.cls.int().tolist(), b.conf.tolist()):
            classes_por_id.setdefault(tid, Counter())[c] += 1
            confs_por_id.setdefault(tid, []).append(cf)

    # vídeo truncado ou corrompido não pode virar contagem definitiva (o laboratório apagaria o original)
    if quadros == 0:
        raise RuntimeError("Nenhum quadro do vídeo pôde ser lido (arquivo corrompido ou formato não suportado).")
    esperado = -(-total_quadros // max(1, vid_stride)) if total_quadros > 0 else 0
    if esperado and quadros < 0.9 * esperado:
        raise RuntimeError(
            f"Vídeo incompleto: só {quadros} de {esperado} quadros puderam ser lidos "
            "(gravação interrompida ou cópia incompleta)."
        )

    validos = [tid for tid, cnt in classes_por_id.items() if sum(cnt.values()) >= min_quadros_por_id]
    ids_classe = [classes_por_id[tid].most_common(1)[0][0] for tid in validos]
    confs = [sum(confs_por_id[tid]) / len(confs_por_id[tid]) for tid in validos]

    if salvar_quadro and melhor_plot is not None:
        Path(salvar_quadro).parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(salvar_quadro), melhor_plot)

    resumo = _resumo(modelo, ids_classe, confs)
    resumo.update({
        "metodo_contagem_video": "rastreamento_bytetrack",
        "maximo_em_um_quadro": max_quadro,
        "ids_descartados_curtos": len(classes_por_id) - len(validos),
        "duracao_video_seg": round(total_quadros / fps, 2) if fps > 0 else 0.0,
        "fps_original": round(fps, 2),
        "total_frames": total_quadros,
        "frames_analisados": quadros,
    })
    return resumo


def salvar_csv(caminho_csv: Path, resultados: list, nomes_classes: dict) -> Path:
    """Planilha com ';' para abrir direto no Excel em PT-BR."""
    ids = sorted(nomes_classes)
    caminho_csv.parent.mkdir(parents=True, exist_ok=True)
    with open(caminho_csv, mode="w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f, delimiter=";")
        writer.writerow(["Arquivo", "Total_Deteccoes"] + [nomes_classes[i] for i in ids])
        for r in resultados:
            writer.writerow([r.arquivo, r.total] + [r.por_classe.get(nomes_classes[i], 0) for i in ids])
    return caminho_csv


def analisar_pasta(
    pasta_fotos,
    modelo,
    conf: float = 0.35,
    device=None,
    ao_processar: Optional[Callable[[int, int, ResultadoImagem], None]] = None,
    cancelado: Optional[Callable[[], bool]] = None,
):
    """Roda o modelo em todas as imagens da pasta, salva as fotos marcadas e o CSV (uso local, sem servidor).

    Retorna (lista de ResultadoImagem, pasta de saida, caminho do CSV).
    """
    pasta_fotos = Path(pasta_fotos)
    imagens = listar_imagens(pasta_fotos)
    if not imagens:
        raise ValueError("Nenhuma imagem encontrada na pasta selecionada.")

    if device is None:
        device, _ = escolher_dispositivo()

    nome_lote = pasta_fotos.name
    pasta_saida = PASTA_RESULTADOS / nome_lote
    pasta_saida.mkdir(parents=True, exist_ok=True)

    resultados = []
    total = len(imagens)
    for i, img in enumerate(imagens, start=1):
        if cancelado and cancelado():
            break
        marcado = pasta_saida / img.name
        resumo = analisar_imagem(modelo, img, conf, device, salvar_marcada=marcado)
        res = ResultadoImagem(
            arquivo=img.name,
            caminho_original=img,
            caminho_marcado=marcado,
            total=resumo["contagem_detectada"],
            por_classe=resumo["contagem_por_classe"],
        )
        resultados.append(res)
        if ao_processar:
            ao_processar(i, total, res)

    caminho_csv = salvar_csv(pasta_saida / f"contagem_{nome_lote}.csv", resultados, modelo.names)
    return resultados, pasta_saida, caminho_csv
