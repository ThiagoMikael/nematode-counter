import os
from pathlib import Path
from getpass import getpass
import torch
from dotenv import load_dotenv
from roboflow import Roboflow
from ultralytics import YOLO

def main():
    base_dir = Path(__file__).resolve().parent.parent
    os.chdir(base_dir)
    load_dotenv()

    # Pede a API Key no terminal ou lê do arquivo .env (seguro para o GitHub)
    api_key = os.getenv("ROBOFLOW_API_KEY")
    if not api_key:
        api_key = getpass("Cole a API Key do Roboflow (nao aparece ao digitar): ").strip()

    # Baixa o dataset rotulado do Roboflow
    rf = Roboflow(api_key=api_key)
    project = rf.workspace("thiago-mikael").project("projeto-prototipo")
    version = project.version(2)
    dataset = version.download("yolov11")

    # Configura o hardware automaticamente (RTX 5080/5090, Colab ou CPU)
    if torch.cuda.is_available():
        device = 0
        gpu_name = torch.cuda.get_device_name(0)
        vram_gb = torch.cuda.get_device_properties(0).total_memory / (1024 ** 3)
        print(f"GPU detectada: {gpu_name} ({vram_gb:.1f} GB VRAM)")

        if vram_gb >= 24:      # RTX 5090
            batch_size, img_size, use_cache = 32, 1280, True
        elif vram_gb >= 14:    # RTX 5080 / T4 Colab
            batch_size, img_size, use_cache = 16, 1280, True
        else:
            batch_size, img_size, use_cache = 8, 1024, False
    else:
        device = "cpu"
        batch_size, img_size, use_cache = 2, 640, False
        print("AVISO: Rodando em CPU.")

    num_workers = 2 if os.name == "nt" else 4

    # Modelo Medium recomendado para diferenciar estiletes e ovos pequenos
    model = YOLO("yolo11m.pt")

    model.train(
        data=f"{dataset.location}/data.yaml",
        epochs=100,
        patience=25,
        imgsz=img_size,
        batch=batch_size,
        workers=num_workers,
        cache=use_cache,
        device=device,
        project="runs/detect",
        name="treino_nematoides",
        exist_ok=True
    )

if __name__ == "__main__":
    main()