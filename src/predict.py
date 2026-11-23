import os
import csv
import argparse
from pathlib import Path
import torch
from ultralytics import YOLO

def selecionar_pasta_windows() -> str:
    try:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        pasta = filedialog.askdirectory(title="Selecione a pasta com as fotos baixadas do Google Drive")
        root.destroy()
        return pasta
    except Exception:
        return input("Digite ou cole o caminho completo da pasta com as fotos: ").strip().strip('"')

def main():
    base_dir = Path(__file__).resolve().parent.parent
    os.chdir(base_dir)

    parser = argparse.ArgumentParser(description="Processamento e contagem de nematoides")
    parser.add_argument("--pasta", type=str, default="", help="Caminho da pasta baixada do Drive")
    parser.add_argument("--weights", type=str, default="runs/detect/treino_nematoides/weights/best.pt", help="Caminho do best.pt")
    parser.add_argument("--conf", type=float, default=0.35, help="Confianca minima (0.0 a 1.0)")
    args = parser.parse_args()

    pasta_fotos = args.pasta if args.pasta else selecionar_pasta_windows()
    if not pasta_fotos or not Path(pasta_fotos).exists():
        print("Nenhuma pasta valida foi selecionada. Encerrando.")
        return

    weights_path = Path(args.weights)
    if not weights_path.exists():
        print(f"Modelo nao encontrado em: {weights_path}")
        print("Rode 'python src/train.py' primeiro ou coloque o arquivo 'best.pt' nessa pasta.")
        return

    device = 0 if torch.cuda.is_available() else "cpu"
    model = YOLO(str(weights_path))

    nome_lote = Path(pasta_fotos).name
    pasta_saida = base_dir / "resultados" / nome_lote

    # Processa todas as imagens da pasta escolhida
    results = model.predict(
        source=pasta_fotos,
        conf=args.conf,
        imgsz=1280,
        device=device,
        save=True,
        project=str(base_dir / "resultados"),
        name=nome_lote,
        exist_ok=True
    )

    # Gera planilha CSV com a contagem por imagem (separada por ';' para o Excel em PT-BR)
    csv_path = pasta_saida / f"contagem_{nome_lote}.csv"
    nomes_classes = model.names

    with open(csv_path, mode="w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f, delimiter=";")
        cabecalho = ["Arquivo", "Total_Deteccoes"] + [nomes_classes[i] for i in sorted(nomes_classes)]
        writer.writerow(cabecalho)

        for r in results:
            nome_img = Path(r.path).name
            classes_detectadas = r.boxes.cls.tolist() if r.boxes is not None else []
            contagem_por_classe = [classes_detectadas.count(i) for i in sorted(nomes_classes)]
            writer.writerow([nome_img, len(classes_detectadas)] + contagem_por_classe)

    print("\nProcessamento concluido!")
    print(f"Imagens marcadas salvas em: {pasta_saida}")
    print(f"Planilha CSV com as contagens: {csv_path}")

if __name__ == "__main__":
    main()