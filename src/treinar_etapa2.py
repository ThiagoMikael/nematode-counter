"""Etapa 2 do treino em duas etapas, para rodar fora do Colab (GPU do professor).

Faz o mesmo que as células 6 a 21 de notebooks/treino_duas_etapas.ipynb:
baixa a versão 3 do Roboflow, tira as fotos marcadas "excluir", faz o ajuste fino
a partir do modelo da etapa 1, treina o modelo só do laboratório (A) para comparar,
compara os três nas fotos de teste e copia o vencedor para best_final.pt.

Uso:
    export ROBOFLOW_API_KEY=...        # nunca escrever a chave em arquivo do repo
    python src/treinar_etapa2.py --etapa1 ~/nematoides/etapa1_best.pt

Se cair no meio, rode o mesmo comando de novo: cada treino continua de onde parou.
"""

import argparse
import os
import shutil
import sys
from pathlib import Path

import numpy as np
import yaml

IMGSZ = 1280
LAB = ("thiago-mikael", "projeto-prototipo")
LAB_VERSAO = 3
CLASSES = ["nematode", "nematode_egg"]
CONF_SERVIDOR = 0.35

# Fotos com a tag "excluir" no Roboflow: quase repetidas (vazariam do treino pro teste) ou duvidosas.
EXCLUIR = {f"21112026_TC_{n}.jpg" for n in [4, 17, 19, 40, 41, 53, 54, 55, 56, 71, 76, 77, 78, 79, 89, 111, 113]}
EXCLUIR |= {f"11092026_TC_{n}.jpg" for n in [7, 12, 24, 70, 105, 108, 109, 112, 118, 124, 139, 170, 184,
                                              201, 202, 207, 208, 210, 213, 238]}


def argumentos():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--etapa1", required=True, type=Path, help="best.pt da etapa 1 (baixado do Drive)")
    p.add_argument("--pasta", type=Path, default=Path.home() / "nematoides",
                   help="onde ficam dataset, treinos e resultado (padrão ~/nematoides)")
    p.add_argument("--device", default="0", help="GPU a usar (padrão 0)")
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--sem-a", action="store_true", help="pula o modelo A (só laboratório) e economiza tempo")
    return p.parse_args()


def baixar_lab(destino):
    if (destino / "data.yaml").exists():
        print("Dataset já baixado em", destino)
        return destino
    chave = os.environ.get("ROBOFLOW_API_KEY")
    if not chave:
        sys.exit("Falta a variável ROBOFLOW_API_KEY. Rode: export ROBOFLOW_API_KEY=sua_chave")
    from roboflow import Roboflow
    projeto = Roboflow(api_key=chave).workspace(LAB[0]).project(LAB[1])
    projeto.version(LAB_VERSAO).download("yolov11", location=str(destino))
    return destino


def aplicar_exclusao(lab_dir):
    removidas = 0
    for foto in lab_dir.glob("*/images/*"):
        original = foto.name.split("_jpg.rf.")[0] + ".jpg"
        if original in EXCLUIR:
            foto.unlink()
            (foto.parent.parent / "labels" / f"{foto.stem}.txt").unlink(missing_ok=True)
            removidas += 1
    print(f"Removidas {removidas} fotos da lista EXCLUIR (total na lista: {len(EXCLUIR)})")


def preparar_yaml(lab_dir):
    dados = yaml.safe_load((lab_dir / "data.yaml").read_text())
    nomes = dados["names"] if isinstance(dados["names"], list) else [dados["names"][k] for k in sorted(dados["names"])]
    if nomes != CLASSES:
        sys.exit(f"Classes do laboratório deviam ser {CLASSES}, vieram {nomes}")
    partes = {"train": "train", "val": "valid", "test": "test"}
    dados.update({"path": str(lab_dir), "names": CLASSES})
    for chave, pasta in partes.items():
        if (lab_dir / pasta / "images").exists():
            dados[chave] = f"{pasta}/images"
        else:
            dados.pop(chave, None)
    if "test" not in dados:
        sys.exit("O dataset não tem a parte de teste; sem ela não dá para comparar os modelos.")
    arquivo = lab_dir / "data.yaml"
    arquivo.write_text(yaml.safe_dump(dados, allow_unicode=True))
    for pasta in partes.values():
        if (lab_dir / pasta / "labels").exists():
            n = contar_pasta(lab_dir / pasta / "labels")
            fotos = len(list((lab_dir / pasta / "images").glob("*")))
            print(f"Laboratório {pasta}: {fotos} fotos, {n[0]} nematoides, {n[1]} ovos")
    return arquivo


def contar_arquivo(rotulo):
    c = [0] * len(CLASSES)
    if rotulo.exists():
        for linha in rotulo.read_text().split("\n"):
            if linha.strip():
                c[int(float(linha.split()[0]))] += 1
    return c


def contar_pasta(pasta_labels):
    total = [0] * len(CLASSES)
    for txt in Path(pasta_labels).glob("*.txt"):
        for k, v in enumerate(contar_arquivo(txt)):
            total[k] += v
    return total


def treinar(treinos, nome, inicial, data, device, workers, **opcoes):
    from ultralytics import YOLO
    pasta = treinos / nome
    ultimo, feito = pasta / "weights" / "last.pt", pasta / "CONCLUIDO"
    if feito.exists():
        print(nome, "já concluído.")
    elif ultimo.exists():
        print(nome, ": continuando de", ultimo)
        YOLO(str(ultimo)).train(resume=True)
        feito.touch()
    else:
        print(nome, ": começando de", inicial)
        YOLO(str(inicial)).train(data=str(data), imgsz=IMGSZ, batch=-1, workers=workers, device=device,
                                 project=str(treinos), name=nome, exist_ok=True, **opcoes)
        feito.touch()
    return pasta / "weights" / "best.pt"


def comparar(candidatos, lab_dir, lab_yaml, pasta, device):
    from ultralytics import YOLO
    fotos_teste = sorted((lab_dir / "test" / "images").glob("*"))
    reais = np.array([contar_arquivo(lab_dir / "test" / "labels" / f"{f.stem}.txt") for f in fotos_teste])

    resultados = {}
    for nome, peso in candidatos.items():
        if not Path(peso).exists():
            print(nome, ": sem modelo, pulando")
            continue
        modelo = YOLO(str(peso))
        r = modelo.val(data=str(lab_yaml), split="test", imgsz=IMGSZ, batch=8, device=device, plots=False,
                       verbose=False, project=str(pasta / "comparacao"), name=nome[0], exist_ok=True)
        por_classe = {int(c): (float(r.box.ap50[i]), float(r.box.r[i])) for i, c in enumerate(r.box.ap_class_index)}
        contados = np.array([[int((res.boxes.cls == k).sum()) for k in range(len(CLASSES))]
                             for res in modelo.predict([str(f) for f in fotos_teste], imgsz=IMGSZ,
                                                       conf=CONF_SERVIDOR, device=device, verbose=False,
                                                       stream=True)])
        resultados[nome] = {"peso": peso, "classe": por_classe, "contados": contados}

    linhas = [f"Teste do laboratório: {len(fotos_teste)} fotos, {reais[:, 0].sum()} nematoides, "
              f"{reais[:, 1].sum()} ovos", ""]
    for nome, res in resultados.items():
        linhas.append(nome)
        for k, rotulo in enumerate(["Nematoides", "Ovos"]):
            ap, rec = res["classe"].get(k, (float("nan"), float("nan")))
            erro = np.abs(res["contados"][:, k] - reais[:, k]).mean()
            linhas.append(f"  {rotulo:10s} mAP50 {ap:.3f}  recall {rec:.3f}  contou {res['contados'][:, k].sum()} "
                          f"de {reais[:, k].sum()}  erro médio {erro:.2f}/foto")

    def nota(res):
        return 0.7 * res["classe"].get(0, (0, 0))[0] + 0.3 * res["classe"].get(1, (0, 0))[0]

    vencedor = max(resultados, key=lambda n: nota(resultados[n]))
    final = pasta / "best_final.pt"
    shutil.copy(resultados[vencedor]["peso"], final)
    linhas += ["", f"Vencedor: {vencedor}. Salvo em {final}"]
    texto = "\n".join(linhas)
    print("\n" + texto)
    (pasta / "comparacao.txt").write_text(texto + "\n")
    return final


def main():
    args = argumentos()
    import torch
    if not torch.cuda.is_available():
        sys.exit("Sem GPU visível para o PyTorch. Confira nvidia-smi e se o torch instalado tem CUDA.")
    print(torch.cuda.get_device_name(0), f"{torch.cuda.mem_get_info()[1] / 1024**3:.1f} GB")

    etapa1 = args.etapa1.expanduser().resolve()
    if not etapa1.exists():
        sys.exit(f"Não achei o modelo da etapa 1 em {etapa1}")
    pasta = args.pasta.expanduser().resolve()
    treinos = pasta / "treinos"
    treinos.mkdir(parents=True, exist_ok=True)

    lab_dir = pasta / f"lab_v{LAB_VERSAO}"
    baixar_lab(lab_dir)
    aplicar_exclusao(lab_dir)
    lab_yaml = preparar_yaml(lab_dir)

    melhor_etapa2 = treinar(treinos, "etapa2_ajuste_lab", etapa1, lab_yaml, args.device, args.workers,
                            epochs=40, patience=15, freeze=10, optimizer="AdamW", lr0=0.0005,
                            warmup_epochs=1, cache="ram")
    candidatos = {"B (etapa 1: público + lab)": etapa1, "C (etapa 2: ajuste fino)": melhor_etapa2}
    if not args.sem_a:
        candidatos["A (só laboratório)"] = treinar(treinos, "A_so_lab", "yolo11m.pt", lab_yaml, args.device,
                                                   args.workers, epochs=100, patience=25, cache="ram")

    final = comparar(candidatos, lab_dir, lab_yaml, pasta, args.device)
    print("\nPronto. Para o servidor usar este modelo, copie para runs/detect/treino_nematoides/weights/best.pt "
          f"ou defina FEKSA_MODELO={final}")


if __name__ == "__main__":
    main()
