from datetime import datetime
from html import escape
from pathlib import Path

from PySide6.QtCore import QMarginsF, QSizeF, QUrl
from PySide6.QtGui import QImage, QPageLayout, QPageSize, QPdfWriter, QTextDocument

SITUACAO = {"ok": "Analisada", "nao_concluida": "Não confirmada", "erro": "Erro", "rede": "Não enviada",
            "configuracao": "Não enviada", "em_uso": "Erro"}

_CSS = """
body { font-family: 'Segoe UI', 'Helvetica Neue', Arial; font-size: 10pt; color: #17211C; }
h1 { font-size: 17pt; margin: 0; }
h2 { font-size: 12pt; margin-top: 14px; margin-bottom: 4px; color: #14523A; }
.sub { color: #5B6B63; font-size: 9pt; }
.numero { font-size: 26pt; font-weight: bold; color: #14523A; }
table.dados td { padding: 2px 10px 2px 0; }
table.resultado td { padding: 0 40px 0 0; }
table.lista { border-collapse: collapse; width: 100%; }
table.lista th { background: #F4F6F5; text-align: left; padding: 4px; font-size: 9pt; }
table.lista td { padding: 4px; border-bottom: 1px solid #E2E8E4; font-size: 9pt; }
.erro { color: #B42318; }
.aviso { color: #B54708; }
.rodape { color: #8A978F; font-size: 8pt; margin-top: 16px; }
"""


def separar_contagem(por_classe) -> tuple[int, int]:
    """Separa a contagem em (nematoides, ovos). Toda classe com "egg" ou "ovo" no nome é ovo."""
    nematoides = ovos = 0
    for classe, n in (por_classe or {}).items():
        if "egg" in classe.lower() or "ovo" in classe.lower():
            ovos += n or 0
        else:
            nematoides += n or 0
    return nematoides, ovos


def _por_classe(por_classe: dict) -> str:
    partes = [f"{escape(c)}: {n}" for c, n in (por_classe or {}).items() if n]
    return ", ".join(partes) or "-"


def gerar_laudo_pdf(relatorio: dict, pasta: Path, destino: Path) -> Path:
    q = relatorio.get("quadrante") or {}
    itens = relatorio.get("itens", [])
    fotos = [e for e in itens if e["tipo"] == "foto"]
    videos = [e for e in itens if e["tipo"] == "video"]
    erros = [e for e in itens if e["status"] != "ok"]
    conf = relatorio.get("conferencia") or {}
    quando = datetime.fromisoformat(relatorio["criado_em"]).strftime("%d/%m/%Y às %H:%M")
    amostra = relatorio.get("amostra") or Path(relatorio["pasta_origem"]).name

    doc = QTextDocument()
    doc.setDefaultStyleSheet(_CSS)
    h = ["<h1>Laudo de contagem de nematoides</h1>",
         f"<p class='sub'>Amostra <b>{escape(amostra)}</b> · analisada em {quando}</p>",
         "<table class='dados'>",
         f"<tr><td>Pasta das fotos</td><td>{escape(relatorio['pasta_origem'])}</td></tr>",
         f"<tr><td>Arquivos</td><td>{len(fotos)} foto(s), {len(videos)} vídeo(s)</td></tr>"]
    if relatorio.get("confianca_minima") is not None:
        h.append(f"<tr><td>Confiança mínima da IA</td><td>{relatorio['confianca_minima']:.2f}".replace(".", ",")
                 + "</td></tr>")
    if relatorio.get("observacoes"):
        h.append(f"<tr><td>Observações</td><td>{escape(relatorio['observacoes'])}</td></tr>")
    h.append("</table>")

    h.append("<h2>Resultado</h2>")
    if q:
        nem, ovos = separar_contagem(q.get("contagem_por_classe"))
        h.append("<table class='resultado'><tr>"
                 f"<td><span class='numero'>{nem}</span><br>nematoides</td>"
                 f"<td><span class='numero'>{ovos}</span><br>ovos</td></tr></table>")
        h.append("<p class='sub'>Contagem da IA no quadrante, sem repetições entre fotos vizinhas.</p>")
        h.append("<table class='dados'>"
                 f"<tr><td>Fotos encaixadas no quadrante</td><td>{q.get('fotos_encaixadas')}/{q.get('fotos_total')}</td></tr>"
                 f"<tr><td>Repetidos nas bordas, removidos</td><td>{q.get('repetidas_removidas', 0)}</td></tr>"
                 "</table>")
        if q.get("fotos_fora_do_quadrante"):
            h.append("<p class='aviso'>Sem sobreposição com as outras fotos (não entraram no quadrante): "
                     + escape(", ".join(q["fotos_fora_do_quadrante"])) + "</p>")
    else:
        h.append("<p class='aviso'>Este envio não tem quadrante montado.</p>")
    videos_ok = [e for e in videos if e["status"] == "ok"]
    if videos_ok:
        nv = [separar_contagem(e.get("contagem_por_classe")) for e in videos_ok]
        h.append(f"<p>Nos vídeos (cada indivíduo rastreado conta uma vez): "
                 f"<b>{sum(a for a, _ in nv)}</b> nematoides e <b>{sum(b for _, b in nv)}</b> ovos</p>")

    h.append("<h2>Conferência do técnico</h2>")
    if conf:
        em = datetime.fromisoformat(conf["em"]).strftime("%d/%m/%Y às %H:%M")
        diferenca = ""
        if q:
            d = conf["contagem"] - separar_contagem(q.get("contagem_por_classe"))[0]
            diferenca = f" (diferença de {d:+d} em relação à IA)"
        h.append(f"<p>Nematoides conferidos: <b>{conf['contagem']}</b>{diferenca}, registrado em {em}.</p>")
        if conf.get("observacao"):
            h.append(f"<p>{escape(conf['observacao'])}</p>")
    else:
        h.append("<p class='sub'>Não conferida. ______________________ (nematoides) &nbsp; "
                 "______________________ (assinatura)</p>")

    if relatorio.get("aviso"):
        h.append(f"<p class='aviso'>Aviso: {escape(relatorio['aviso'])}</p>")

    imagem = pasta / q["imagem_local"] if q.get("imagem_local") else None
    if imagem and imagem.exists():
        img = QImage(str(imagem))
        if not img.isNull():
            img = img.scaledToWidth(min(img.width(), 1600))
            doc.addResource(QTextDocument.ImageResource, QUrl("quadrante.jpg"), img)
            largura = min(640, int(430 * img.width() / max(1, img.height())))
            h.append("<h2>Quadrante montado</h2>")
            h.append(f"<p><img src='quadrante.jpg' width='{largura}'></p>")

    h.append("<h2>Arquivos</h2><table class='lista'><tr><th>Arquivo</th><th>Tipo</th><th>Nematoides</th>"
             "<th>Ovos</th><th>Situação</th></tr>")
    for e in itens:
        ok = e["status"] == "ok"
        nem, ovos = separar_contagem(e.get("contagem_por_classe"))
        classe = "" if ok else "erro"
        h.append(f"<tr><td>{escape(e['arquivo'])}</td><td>{'Vídeo' if e['tipo'] == 'video' else 'Foto'}</td>"
                 f"<td>{nem if ok else ''}</td><td>{ovos if ok else ''}</td>"
                 f"<td class='{classe}'>{SITUACAO.get(e['status'], e['status'])}</td></tr>")
    h.append("</table>")
    if erros:
        h.append(f"<p class='erro'>{len(erros)} arquivo(s) com erro:</p><ul>")
        for e in erros:
            h.append(f"<li>{escape(e['arquivo'])}: {escape(e.get('mensagem') or 'sem detalhe')}</li>")
        h.append("</ul>")

    h.append(f"<p class='rodape'>Gerado pelo Contador de Nematoides em {datetime.now():%d/%m/%Y às %H:%M}. "
             "Contagem automática por IA (YOLOv11); recomenda-se conferir por amostragem.</p>")
    doc.setHtml("".join(h))

    destino = Path(destino)
    escritor = QPdfWriter(str(destino))
    escritor.setPageLayout(QPageLayout(QPageSize(QPageSize.A4), QPageLayout.Portrait, QMarginsF(15, 15, 15, 15),
                                       QPageLayout.Millimeter))
    escritor.setResolution(110)
    escritor.setTitle(f"Laudo - {amostra}")
    doc.setPageSize(QSizeF(escritor.width(), escritor.height()))
    doc.print_(escritor)
    return destino
