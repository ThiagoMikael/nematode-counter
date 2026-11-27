import argparse
import os
from pathlib import Path

from contagem import BASE_DIR, PESOS_PADRAO, analisar_pasta, carregar_modelo, escolher_dispositivo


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
    os.chdir(BASE_DIR)
    parser = argparse.ArgumentParser(description="Processamento e contagem de nematoides")
    parser.add_argument("--pasta", type=str, default="", help="Caminho da pasta baixada do Drive")
    parser.add_argument("--weights", type=str, default=str(PESOS_PADRAO), help="Caminho do best.pt")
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

    device, nome_device = escolher_dispositivo()
    print(f"Usando: {nome_device}")
    modelo = carregar_modelo(weights_path)

    def progresso(i, total, res):
        print(f"[{i}/{total}] {res.arquivo}: {res.total} deteccoes")

    _, pasta_saida, csv_path = analisar_pasta(pasta_fotos, modelo, args.conf, device, progresso)

    print("\nProcessamento concluido!")
    print(f"Imagens marcadas salvas em: {pasta_saida}")
    print(f"Planilha CSV com as contagens: {csv_path}")


if __name__ == "__main__":
    main()
