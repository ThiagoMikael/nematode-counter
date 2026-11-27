"""
Cliente do Laboratório - Envio Automático de Fotos e Vídeos para o Servidor Feksa
=================================================================================
Monitora uma pasta no computador do laboratório, envia automaticamente novas
fotos e vídeos para o servidor do Feksa, recebe a resposta da IA e salva os
resultados localmente (em JSON individual e em uma planilha CSV consolidada).

Coloque as mídias em midias_para_enviar/fotos ou midias_para_enviar/videos.

Dependências:
    pip install requests

Como executar no computador do laboratório:
    python cliente_laboratorio.py
"""

from datetime import datetime
from pathlib import Path
import csv
import json
import os
import shutil
import time

import requests

from gerenciador_armazenamento import (
    limpar_midias_do_dia_anterior,
    registrar_midia_processada,
    solicitar_confirmacao_interativa,
    verificar_espaco_e_solicitar_remocao,
)

# ==============================================================================
# CONFIGURAÇÕES (ajuste com o IP/porta real do servidor do Feksa)
# ==============================================================================
SERVIDOR_FEKSA_URL = os.getenv(
    "FEKSA_SERVER_URL",
    "http://[IP_DO_SERVIDOR_FEKSA]:8000/analisar",
)
API_KEY = os.getenv("FEKSA_API_KEY", None)

BASE_DIR = Path(__file__).resolve().parent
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
TIMEOUT_FOTO_SEG = 60
TIMEOUT_VIDEO_SEG = 600  # 10 minutos para envio e processamento de vídeos na GPU
ESPACO_LIVRE_MINIMO_BYTES = 100_000_000_000
INTERVALO_ALERTA_ESPACO_SEG = 3600  # 1 hora entre alertas caso o usuário recuse a limpeza

EXTENSOES_FOTO = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}
EXTENSOES_VIDEO = {".mp4", ".avi", ".mov", ".mkv", ".wmv"}
EXTENSOES_VALIDAS = EXTENSOES_FOTO | EXTENSOES_VIDEO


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
    """Gera um caminho livre, preservando mídias com nomes repetidos."""
    destino = pasta / nome
    indice = 1
    while destino.exists():
        destino = pasta / f"{Path(nome).stem}_{indice}{Path(nome).suffix}"
        indice += 1
    return destino


def organizar_midias_antigas(pasta_raiz: Path, pasta_fotos: Path, pasta_videos: Path):
    """Move mídias que estavam diretamente nas pastas antigas para as subpastas."""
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

        shutil.move(str(midia), str(caminho_sem_sobrescrever(pasta_destino, midia.name)))


def aguardar_arquivo_estavel(caminho: Path) -> bool:
    """
    Garante que o software da câmera/microscópio terminou de gravar a foto ou vídeo
    e liberou o bloqueio do arquivo no sistema operacional.
    Vídeos recebem uma janela de verificação maior antes do envio.
    """
    espera = 1.5 if caminho.suffix.lower() in EXTENSOES_VIDEO else 0.5
    try:
        tamanho_inicial = caminho.stat().st_size
        time.sleep(espera)
        tamanho_final = caminho.stat().st_size
        if tamanho_final <= 0 or tamanho_inicial != tamanho_final:
            return False
        with caminho.open("rb+"):
            pass
        return True
    except (FileNotFoundError, PermissionError, OSError):
        return False


def registrar_csv(dados_resposta: dict):
    """Acrescenta uma linha no CSV local do laboratório com o resultado da IA."""
    arquivo_novo = not ARQUIVO_CSV_LOG.exists() or ARQUIVO_CSV_LOG.stat().st_size == 0
    resultado_ia = dados_resposta.get("resultado_ia", {})
    codificacao = "utf-8-sig" if arquivo_novo else "utf-8"

    with ARQUIVO_CSV_LOG.open("a", newline="", encoding=codificacao) as f:
        escritor = csv.writer(f, delimiter=";")
        if arquivo_novo:
            escritor.writerow([
                "data_hora_local",
                "tipo_midia",
                "arquivo_original",
                "arquivo_servidor",
                "classe_predita",
                "confianca",
                "contagem_detectada",
                "detalhes_json",
            ])

        escritor.writerow([
            datetime.now().isoformat(timespec="seconds"),
            dados_resposta.get("tipo_midia", ""),
            dados_resposta.get("arquivo_original", ""),
            dados_resposta.get("arquivo_servidor", ""),
            resultado_ia.get("classe_predita", ""),
            resultado_ia.get("confianca", ""),
            resultado_ia.get("contagem_detectada", ""),
            json.dumps(resultado_ia, ensure_ascii=False),
        ])


def enviar_midia(caminho_midia: Path) -> bool:
    eh_video = caminho_midia.suffix.lower() in EXTENSOES_VIDEO
    tipo = "vídeo" if eh_video else "foto"
    timeout_seg = TIMEOUT_VIDEO_SEG if eh_video else TIMEOUT_FOTO_SEG

    headers = {}
    if API_KEY:
        headers["X-API-Key"] = API_KEY

    print(f"[ENVIO] Enviando {tipo} '{caminho_midia.name}' para o servidor do Feksa...")

    try:
        with caminho_midia.open("rb") as f:
            arquivos = {"arquivo": (caminho_midia.name, f, "application/octet-stream")}
            resposta = requests.post(
                SERVIDOR_FEKSA_URL,
                files=arquivos,
                headers=headers,
                timeout=timeout_seg,
            )

        resposta.raise_for_status()
        dados = resposta.json()
        if (
            not isinstance(dados, dict)
            or dados.get("status") != "sucesso"
            or not isinstance(dados.get("resultado_ia"), dict)
        ):
            raise ValueError("Resposta inválida do servidor: estrutura JSON inesperada.")

        caminho_json = caminho_sem_sobrescrever(
            PASTA_RESULTADOS,
            f"{caminho_midia.stem}_resultado.json",
        )
        caminho_json.write_text(
            json.dumps(dados, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        registrar_csv(dados)

        print(f"[RESULTADO] {caminho_midia.name} ({tipo}) -> {dados.get('resultado_ia')}")
        if dados["resultado_ia"].get("analise_concluida") is not True:
            raise ValueError(
                "O servidor não confirmou a conclusão da análise; "
                "a mídia não será removida."
            )

        pasta_enviada = PASTA_ENVIADAS_VIDEOS if eh_video else PASTA_ENVIADAS_FOTOS
        caminho_enviado = caminho_sem_sobrescrever(pasta_enviada, caminho_midia.name)
        shutil.move(str(caminho_midia), str(caminho_enviado))
        try:
            registrar_midia_processada(
                caminho_enviado,
                PASTA_ENVIADAS,
                ARQUIVO_CONTROLE_RETENCAO,
            )
        except Exception:
            shutil.move(str(caminho_enviado), str(caminho_midia))
            raise
        return True

    except requests.RequestException as erro:
        print(f"[ERRO DE REDE/SERVIDOR] Falha ao enviar '{caminho_midia.name}': {erro}")
        return False
    except PermissionError as erro:
        print(
            f"[ARQUIVO EM USO] '{caminho_midia.name}' ou o histórico CSV está aberto em "
            f"outro programa; nova tentativa no próximo ciclo: {erro}"
        )
        return False
    except Exception as erro:
        print(f"[ERRO] Falha inesperada em '{caminho_midia.name}': {erro}")
        pasta_erro = PASTA_ERROS_VIDEOS if eh_video else PASTA_ERROS_FOTOS
        if caminho_midia.exists():
            shutil.move(
                str(caminho_midia),
                str(caminho_sem_sobrescrever(pasta_erro, caminho_midia.name)),
            )
        return False


def monitorar_pasta():
    preparar_pastas()
    print("=== Cliente do Laboratório Iniciado (Fotos e Vídeos) ===")
    print(f"Coloque fotos em: {PASTA_ENTRADA_FOTOS}")
    print(f"Coloque vídeos em: {PASTA_ENTRADA_VIDEOS}")
    print(f"Servidor de destino: {SERVIDOR_FEKSA_URL}")
    print("Pressione Ctrl+C para encerrar.\n")

    removidas = limpar_midias_do_dia_anterior(
        PASTA_ENVIADAS,
        ARQUIVO_CONTROLE_RETENCAO,
    )
    if removidas:
        print(f"[RETENÇÃO] Removidas {removidas} mídia(s) analisada(s) de dias anteriores.")
    verificar_espaco_e_solicitar_remocao(
        PASTA_ENVIADAS,
        ARQUIVO_CONTROLE_RETENCAO,
        ESPACO_LIVRE_MINIMO_BYTES,
        confirmacao=solicitar_confirmacao_interativa,
    )
    ultimo_alerta_espaco = time.monotonic()
    data_ultima_limpeza = datetime.now().date()

    while True:
        try:
            data_atual = datetime.now().date()
            if data_atual != data_ultima_limpeza:
                removidas = limpar_midias_do_dia_anterior(
                    PASTA_ENVIADAS,
                    ARQUIVO_CONTROLE_RETENCAO,
                )
                if removidas:
                    print(
                        f"[RETENÇÃO] Removidas {removidas} mídia(s) "
                        "analisada(s) de dias anteriores."
                    )
                data_ultima_limpeza = data_atual

            arquivos = sorted(
                p
                for pasta in (PASTA_ENTRADA_FOTOS, PASTA_ENTRADA_VIDEOS)
                for p in pasta.iterdir()
                if p.is_file() and p.suffix.lower() in EXTENSOES_VALIDAS
            )
            for midia in arquivos:
                if aguardar_arquivo_estavel(midia):
                    if enviar_midia(midia):
                        agora_mono = time.monotonic()
                        if (agora_mono - ultimo_alerta_espaco) >= INTERVALO_ALERTA_ESPACO_SEG:
                            verificar_espaco_e_solicitar_remocao(
                                PASTA_ENVIADAS,
                                ARQUIVO_CONTROLE_RETENCAO,
                                ESPACO_LIVRE_MINIMO_BYTES,
                                confirmacao=solicitar_confirmacao_interativa,
                            )
                            ultimo_alerta_espaco = time.monotonic()

            time.sleep(INTERVALO_VERIFICACAO_SEG)
        except KeyboardInterrupt:
            print("\nMonitoramento encerrado pelo usuário.")
            break


if __name__ == "__main__":
    monitorar_pasta()
