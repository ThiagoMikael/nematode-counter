"""Monta o quadrante completo do microscopio a partir de fotos com sobreposicao e conta sem repetir.

Como funciona:
1. Acha pontos caracteristicos (SIFT) em cada foto e compara todos os pares.
2. Para cada par com sobreposicao, estima o deslocamento entre as fotos (a platina do
   microscopio so desliza, entao o modelo e de translacao pura, com RANSAC contra ruido).
3. Resolve a posicao de todas as fotos de uma vez (minimos quadrados), o que corrige o
   acumulo de erro de foto em foto.
4. Cola as fotos numa tela unica, leva as caixas de deteccao de cada foto para essa tela e
   remove as duplicadas: duas caixas de fotos diferentes que cobrem o mesmo lugar contam uma vez.
"""
from itertools import combinations
from pathlib import Path

import numpy as np

LADO_ANALISE = 1200        # fotos reduzidas para achar a sobreposicao (rapido e suficiente)
MIN_CORRESPONDENCIAS = 20  # pontos concordantes minimos para aceitar que duas fotos se encostam
TOLERANCIA_PX = 3.0        # erro aceito (na escala reduzida) entre deslocamentos concordantes
LIMITE_SOBREPOSICAO = 0.5  # fracao da caixa menor coberta pela outra para considerar o mesmo nematoide
LIMITE_IOU_OUTRA_CLASSE = 0.5  # classes diferentes so sao o mesmo objeto se as caixas quase coincidem
PONTOS_POR_FOTO = 3000
TODOS_OS_PARES_ATE = 30    # ate esse numero de fotos compara todos os pares (exato)
CANDIDATOS_POR_FOTO = 10   # acima disso, cada foto so e comparada com as 10 mais parecidas
LIMITE_SOBREPOSICAO_CORTADA = 0.1  # mais tolerante quando uma das caixas foi cortada pela borda da foto
MARGEM_BORDA_PX = 4        # caixa a essa distancia da borda da foto e tratada como nematoide cortado
LADO_MAX_MOSAICO = 8000    # o quadrante salvo e reduzido se passar disso


def _carregar(caminho):
    import cv2

    img = cv2.imread(str(caminho))
    if img is None:
        raise ValueError(f"Nao foi possivel abrir a foto: {Path(caminho).name}")
    h, w = img.shape[:2]
    esc = min(1.0, LADO_ANALISE / max(h, w))
    pequena = cv2.resize(img, (round(w * esc), round(h * esc)), interpolation=cv2.INTER_AREA) if esc < 1 else img
    cinza = cv2.cvtColor(pequena, cv2.COLOR_BGR2GRAY)
    cinza = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(cinza)  # realca textura fraca da lamina
    return img, cinza, esc


def _deslocamento(a, b, rng):
    """Posicao da foto b no sistema da foto a (pixels reais), ou None se nao se sobrepoem."""
    if a["desc"] is None or b["desc"] is None or len(a["kp"]) < 2 or len(b["kp"]) < 2:
        return None
    pares = _matcher().knnMatch(a["desc"], b["desc"], k=2)
    bons = [p[0] for p in pares if len(p) == 2 and p[0].distance < 0.75 * p[1].distance]
    if len(bons) < MIN_CORRESPONDENCIAS:
        return None

    pa = np.float32([a["kp"][m.queryIdx].pt for m in bons]) / a["esc"]
    pb = np.float32([b["kp"][m.trainIdx].pt for m in bons]) / b["esc"]
    d = pa - pb  # cada correspondencia "vota" num deslocamento
    tol = TOLERANCIA_PX / min(a["esc"], b["esc"])

    melhor = None
    for i in rng.choice(len(d), size=min(len(d), 300), replace=False):
        inl = np.linalg.norm(d - d[i], axis=1) < tol
        if melhor is None or inl.sum() > melhor.sum():
            melhor = inl
    if melhor.sum() < MIN_CORRESPONDENCIAS:
        return None
    t = d[melhor].mean(axis=0)
    ha, wa = a["forma"]
    hb, wb = b["forma"]
    if not (-wb < t[0] < wa and -hb < t[1] < ha):  # deslocamento sem area em comum: falso positivo
        return None
    return t, int(melhor.sum())


def _matcher():
    import cv2

    return cv2.FlannBasedMatcher(dict(algorithm=1, trees=4), dict(checks=48))


def _pares_candidatos(dados):
    """
    Pares de fotos a comparar. Ate TODOS_OS_PARES_ATE fotos: todos (exato). Acima disso, comparar
    todos cresce ao quadrado (100 fotos = 4950 pares); entao um indice unico com os pontos de todas
    as fotos vota quais fotos se parecem, e cada foto so e comparada com as mais votadas.
    """
    n = len(dados)
    if n <= TODOS_OS_PARES_ATE:
        return list(combinations(range(n), 2))
    blocos, dono = [], []
    for i, d in enumerate(dados):
        if d["desc"] is not None and len(d["desc"]):
            blocos.append(d["desc"])
            dono.extend([i] * len(d["desc"]))
    if not blocos:
        return []
    dono = np.array(dono)
    indice = _matcher()
    indice.add([np.vstack(blocos).astype(np.float32)])
    indice.train()
    votos = np.zeros((n, n), dtype=np.int32)
    for i, d in enumerate(dados):
        if d["desc"] is None or not len(d["desc"]):
            continue
        for vizinhos in indice.knnMatch(d["desc"], k=4):
            outros = [m for m in vizinhos if dono[m.trainIdx] != i]
            if len(outros) >= 2 and outros[0].distance < 0.75 * outros[1].distance:
                votos[i, dono[outros[0].trainIdx]] += 1
    pares = set()
    for i in range(n):
        for j in np.argsort(-votos[i])[:CANDIDATOS_POR_FOTO]:
            j = int(j)
            if j != i and votos[i, j] > 0:
                pares.add((min(i, j), max(i, j)))
    return sorted(pares)


def _posicoes(n, arestas):
    """Posicoes globais por minimos quadrados, separadas por grupos de fotos conectadas."""
    vizinhos = {i: set() for i in range(n)}
    for i, j, _, _ in arestas:
        vizinhos[i].add(j)
        vizinhos[j].add(i)
    grupos, visto = [], set()
    for inicio in range(n):
        if inicio in visto:
            continue
        pilha, grupo = [inicio], []
        while pilha:
            k = pilha.pop()
            if k in visto:
                continue
            visto.add(k)
            grupo.append(k)
            pilha.extend(vizinhos[k] - visto)
        grupos.append(sorted(grupo))
    grupos.sort(key=len, reverse=True)

    pos = {}
    for grupo in grupos:
        idx = {f: k for k, f in enumerate(grupo)}
        ars = [a for a in arestas if a[0] in idx and a[1] in idx]
        if not ars:
            pos[grupo[0]] = np.zeros(2)
            continue
        # p_j - p_i = t_ij, pesado pelo numero de correspondencias; primeira foto fixa em (0, 0)
        linhas, alvo, pesos = [], [], []
        for i, j, t, peso in ars:
            linha = np.zeros(len(grupo))
            linha[idx[j]], linha[idx[i]] = 1, -1
            linhas.append(linha)
            alvo.append(t)
            pesos.append(np.sqrt(peso))
        ancora = np.zeros(len(grupo))
        ancora[0] = 1
        A = np.vstack(linhas + [ancora * 1000]) * np.array(pesos + [1.0])[:, None]
        B = np.vstack(alvo + [np.zeros(2)]) * np.array(pesos + [1.0])[:, None]
        sol, *_ = np.linalg.lstsq(A, B, rcond=None)
        for f in grupo:
            pos[f] = sol[idx[f]]
    return pos, grupos


def _iou(a, b):
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    uniao = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / uniao if uniao > 0 else 0.0


def _sobreposicao_relativa(a, b):
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    menor = min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1]))
    return inter / menor if menor > 0 else 0.0


def _cor(indice):
    paleta = [(56, 56, 255), (151, 157, 255), (31, 112, 255), (29, 178, 255), (49, 210, 207),
              (10, 249, 72), (23, 204, 146), (134, 219, 61), (211, 188, 0), (209, 99, 0)]
    return paleta[indice % len(paleta)]


def montar_quadrante(fotos, nomes_classes, destino_imagem=None) -> dict:
    """
    fotos: lista de dicts {"caminho": Path, "deteccoes": [{"classe", "confianca", "caixa": [x1,y1,x2,y2]}], "nome": str}
    nomes_classes: lista com os nomes das classes do modelo (para zerar as que nao aparecem).
    Grava o quadrante marcado em `destino_imagem` e devolve a contagem sem repeticoes.
    """
    import cv2

    if not fotos:
        raise ValueError("Nenhuma foto para montar o quadrante.")

    sift = cv2.SIFT_create(nfeatures=PONTOS_POR_FOTO)
    dados = []
    for f in fotos:
        img, cinza, esc = _carregar(f["caminho"])
        kp, desc = sift.detectAndCompute(cinza, None)
        dados.append({"img": img, "esc": esc, "kp": kp, "desc": desc, "forma": img.shape[:2]})

    rng = np.random.default_rng(0)
    arestas = []
    for i, j in _pares_candidatos(dados):
        r = _deslocamento(dados[i], dados[j], rng)
        if r:
            arestas.append((i, j, r[0], r[1]))

    pos, grupos = _posicoes(len(dados), arestas)

    # grupos que nao encaixaram no principal ficam embaixo, separados, para nao sumirem da imagem
    margem = 40
    deslocamento_grupo = {}
    base_y = 0.0
    for g in grupos:
        xs0 = min(pos[f][0] for f in g)
        ys0 = min(pos[f][1] for f in g)
        ys1 = max(pos[f][1] + dados[f]["forma"][0] for f in g)
        for f in g:
            deslocamento_grupo[f] = np.array([-xs0, base_y - ys0])
        base_y += (ys1 - ys0) + margem
    global_pos = {f: pos[f] + deslocamento_grupo[f] for f in pos}

    largura = max(global_pos[f][0] + dados[f]["forma"][1] for f in global_pos)
    altura = max(global_pos[f][1] + dados[f]["forma"][0] for f in global_pos)
    esc = min(1.0, LADO_MAX_MOSAICO / max(largura, altura))
    tela = np.full((int(np.ceil(altura * esc)), int(np.ceil(largura * esc)), 3), 24, dtype=np.uint8)

    for f, d in enumerate(dados):
        h, w = d["forma"]
        x, y = global_pos[f] * esc
        nw, nh = max(1, round(w * esc)), max(1, round(h * esc))
        peca = cv2.resize(d["img"], (nw, nh), interpolation=cv2.INTER_AREA) if esc < 1 else d["img"]
        x0, y0 = int(round(x)), int(round(y))
        x1, y1 = min(tela.shape[1], x0 + nw), min(tela.shape[0], y0 + nh)
        tela[y0:y1, x0:x1] = peca[: y1 - y0, : x1 - x0]

    # caixas no sistema do quadrante; a de maior confianca fica e as repetidas de outras fotos saem
    # um nematoide cortado pela borda de uma foto aparece inteiro (ou a outra parte) na vizinha:
    # caixas cortadas se fundem com qualquer caixa de outra foto que encoste nelas
    todas = []
    for f, foto in enumerate(fotos):
        ox, oy = global_pos[f]
        h, w = dados[f]["forma"]
        for det in foto.get("deteccoes", []):
            x1, y1, x2, y2 = det["caixa"]
            cortada = (x1 <= MARGEM_BORDA_PX or y1 <= MARGEM_BORDA_PX
                       or x2 >= w - MARGEM_BORDA_PX or y2 >= h - MARGEM_BORDA_PX)
            todas.append({**det, "foto": f, "cortada": cortada,
                          "caixa_global": [x1 + ox, y1 + oy, x2 + ox, y2 + oy]})
    todas.sort(key=lambda d: (d["cortada"], -d["confianca"]))  # inteiras e confiantes primeiro
    mantidas = []
    for det in todas:
        for m in mantidas:
            if m["foto"] == det["foto"]:
                continue
            if det["classe"] == m["classe"]:
                # mesma classe: mede quanto da caixa menor está dentro da outra (pega também o nematoide
                # cortado pela borda de uma foto, que aparece inteiro na vizinha)
                sobre = _sobreposicao_relativa(m["caixa_global"], det["caixa_global"])
                cortada = det["cortada"] or m["cortada"]
                limite = LIMITE_SOBREPOSICAO_CORTADA if cortada else LIMITE_SOBREPOSICAO
            else:
                # classes diferentes: só é o mesmo objeto (classificado diferente em cada foto) se as
                # caixas quase coincidem. Um ovo dentro da caixa de um J2 é outro objeto e não some.
                sobre = _iou(m["caixa_global"], det["caixa_global"])
                cortada = False
                limite = LIMITE_IOU_OUTRA_CLASSE
            if sobre > limite:
                if cortada and m["cortada"] and det["cortada"]:  # duas metades: a caixa passa a cobrir as duas
                    a, b = m["caixa_global"], det["caixa_global"]
                    m["caixa_global"] = [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]
                break
        else:
            mantidas.append(det)

    indice_classe = {c: i for i, c in enumerate(nomes_classes)}
    espessura = max(2, round(3 * max(tela.shape) / 4000))
    for det in mantidas:
        x1, y1, x2, y2 = (int(round(v * esc)) for v in det["caixa_global"])
        cor = _cor(indice_classe.get(det["classe"], 0))
        cv2.rectangle(tela, (x1, y1), (x2, y2), cor, espessura)
        cv2.putText(tela, f"{det['classe']} {det['confianca']:.2f}", (x1, max(0, y1 - 6)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5 * espessura / 2, cor, max(1, espessura // 2), cv2.LINE_AA)

    if destino_imagem:
        Path(destino_imagem).parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(destino_imagem), tela, [cv2.IMWRITE_JPEG_QUALITY, 90])

    por_classe = {c: 0 for c in nomes_classes}
    for det in mantidas:
        por_classe[det["classe"]] = por_classe.get(det["classe"], 0) + 1
    principal = grupos[0] if grupos else []
    soma_fotos = sum(len(f.get("deteccoes", [])) for f in fotos)
    return {
        "contagem_detectada": len(mantidas),
        "contagem_por_classe": por_classe,
        "soma_das_fotos": soma_fotos,
        "repetidas_removidas": soma_fotos - len(mantidas),
        "fotos_total": len(fotos),
        "fotos_encaixadas": len(principal),
        "fotos_fora_do_quadrante": [fotos[f]["nome"] for g in grupos[1:] for f in g],
        "pares_sobrepostos": len(arestas),
        "posicoes": {fotos[f]["nome"]: [round(float(v), 1) for v in global_pos[f]] for f in global_pos},
        "tamanho_quadrante_px": [int(round(largura)), int(round(altura))],
        "escala_imagem": round(esc, 4),
    }
