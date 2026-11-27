"""
Interface do Laboratório - Contador de Nematoides
=================================================
Nova análise: escolha a pasta com as fotos (e vídeos) do microscópio e envie ao servidor
do Feksa. A IA marca cada foto, monta o quadrante completo costurando as fotos pelas bordas
sobrepostas e conta cada nematoide uma vez só.
Relatórios: o resultado de cada pasta enviada (quadrante, fotos marcadas e planilha).

As fotos da pasta escolhida não são alteradas: cópias entram na fila do cliente
(midias_para_enviar) e, depois de analisadas, vão para midias_enviadas, com as mesmas
regras de retenção do cliente_laboratorio.py.

Rodar: python interface_laboratorio.py   (no Windows: duas vezes em Iniciar.bat)
"""
import json
import os
import sys
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QByteArray, QSettings, QSize, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QIcon, QImage, QImageReader, QPainter, QPixmap
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QButtonGroup, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
    QFrame, QGraphicsPixmapItem, QGraphicsScene, QGraphicsView, QGridLayout, QHBoxLayout, QHeaderView,
    QLabel, QLineEdit, QListView, QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QPlainTextEdit,
    QProgressBar, QPushButton, QSizePolicy, QStackedWidget, QTableWidget, QTableWidgetItem, QVBoxLayout,
    QWidget,
)

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cliente_laboratorio as cl  # noqa: E402
from envio_lote import (  # noqa: E402
    PASTA_RELATORIOS, SITUACAO, EmissorLog, EnvioLote, SaidaParaJanela, limpar_fila_interface, listar_midias,
)
from gerenciador_armazenamento import (  # noqa: E402
    limpar_midias_do_dia_anterior,
    verificar_espaco_e_solicitar_remocao,
)

# ----------------------------------------------------------------- identidade visual

C = {
    "lateral": "#10231B", "lateral_hover": "#183328", "lateral_ativo": "#21453A",
    "lateral_texto": "#B7C9C0", "lateral_texto_forte": "#FFFFFF",
    "primaria": "#1C7C54", "primaria_hover": "#17694A", "primaria_clara": "#E7F3EC", "primaria_escura": "#14523A",
    "fundo": "#F4F6F5", "superficie": "#FFFFFF", "borda": "#E2E8E4", "borda_forte": "#CBD5CF",
    "texto": "#17211C", "texto2": "#5B6B63", "texto3": "#8A978F",
    "erro": "#B42318", "alerta": "#B54708", "alerta_fundo": "#FEF6E7", "visor": "#0F1613",
}

ESTILO = f"""
* {{ font-size: 13px; color: {C['texto']}; }}
QMainWindow, QWidget#conteudo {{ background: {C['fundo']}; }}
QFrame#lateral {{ background: {C['lateral']}; }}
QFrame#lateral QLabel {{ color: {C['lateral_texto']}; background: transparent; }}
QLabel#marca {{ color: {C['lateral_texto_forte']}; font-size: 15px; font-weight: 600; }}
QLabel#marcaSub {{ color: {C['lateral_texto']}; font-size: 11px; }}
QPushButton#nav {{ color: {C['lateral_texto']}; background: transparent; border: none; border-radius: 8px;
    text-align: left; padding: 10px 12px; font-size: 13px; }}
QPushButton#nav:hover {{ background: {C['lateral_hover']}; color: {C['lateral_texto_forte']}; }}
QPushButton#nav:checked {{ background: {C['lateral_ativo']}; color: {C['lateral_texto_forte']}; font-weight: 600; }}
QFrame#statusServidor {{ background: {C['lateral_hover']}; border-radius: 10px; }}
QLabel#statusTitulo {{ color: {C['lateral_texto_forte']}; font-weight: 600; }}
QLabel#statusDetalhe {{ color: {C['lateral_texto']}; font-size: 11px; }}
QPushButton#lateralBotao {{ color: {C['lateral_texto_forte']}; background: transparent; border: 1px solid #2E5446;
    border-radius: 7px; padding: 6px 10px; font-size: 12px; }}
QPushButton#lateralBotao:hover {{ background: {C['lateral_ativo']}; }}

QLabel#tituloPagina {{ font-size: 24px; font-weight: 600; }}
QLabel#subtituloPagina {{ color: {C['texto2']}; font-size: 13px; }}
QFrame#cartao {{ background: {C['superficie']}; border: 1px solid {C['borda']}; border-radius: 12px; }}
QLabel#tituloCartao {{ font-size: 14px; font-weight: 600; }}
QLabel#secundario {{ color: {C['texto2']}; }}
QLabel#terciario {{ color: {C['texto3']}; font-size: 12px; }}
QLabel#nomePasta {{ font-size: 17px; font-weight: 600; }}
QLabel#chip {{ background: {C['fundo']}; border: 1px solid {C['borda']}; border-radius: 11px; padding: 3px 10px;
    color: {C['texto2']}; font-size: 12px; }}
QLabel#chipClasse {{ background: {C['superficie']}; border: 1px solid #CFE5D8; border-radius: 11px; padding: 3px 10px;
    color: {C['primaria_escura']}; font-size: 12px; font-weight: 600; }}

QFrame#soltar {{ background: #FAFCFB; border: 2px dashed {C['borda_forte']}; border-radius: 12px; }}
QFrame#soltar[ativo="true"] {{ background: {C['primaria_clara']}; border-color: {C['primaria']}; }}
QLabel#soltarTitulo {{ font-size: 15px; font-weight: 600; }}

QPushButton {{ background: {C['superficie']}; border: 1px solid {C['borda_forte']}; border-radius: 8px; padding: 8px 14px; }}
QPushButton:hover {{ background: {C['fundo']}; }}
QPushButton:disabled {{ color: {C['texto3']}; }}
QPushButton#primario {{ background: {C['primaria']}; color: white; border: none; font-size: 14px; font-weight: 600;
    padding: 13px 18px; border-radius: 10px; }}
QPushButton#primario:hover {{ background: {C['primaria_hover']}; }}
QPushButton#primario:disabled {{ background: #B5D3C3; color: #F4F6F5; }}
QPushButton#link {{ background: transparent; border: none; color: {C['primaria']}; font-weight: 600; padding: 4px 2px; }}
QPushButton#link:hover {{ color: {C['primaria_escura']}; text-decoration: underline; }}
QPushButton#segmento {{ background: transparent; border: none; border-radius: 7px; padding: 7px 16px; color: {C['texto2']}; }}
QPushButton#segmento:checked {{ background: {C['superficie']}; color: {C['texto']}; font-weight: 600; border: 1px solid {C['borda']}; }}
QFrame#segmentos {{ background: {C['fundo']}; border-radius: 9px; }}

QProgressBar {{ border: none; border-radius: 4px; background: {C['fundo']}; max-height: 8px; }}
QProgressBar::chunk {{ background: {C['primaria']}; border-radius: 4px; }}

QFrame#destaque {{ background: {C['primaria_clara']}; border: 1px solid #CFE5D8; border-radius: 12px; }}
QLabel#destaqueRotulo {{ color: {C['primaria_escura']}; font-size: 11px; font-weight: 600; letter-spacing: 0.5px; }}
QLabel#destaqueNumero {{ color: {C['primaria_escura']}; font-size: 46px; font-weight: 700; }}
QFrame#mini {{ background: {C['superficie']}; border: 1px solid {C['borda']}; border-radius: 12px; }}
QLabel#miniNumero {{ font-size: 22px; font-weight: 600; }}
QLabel#miniRotulo {{ color: {C['texto2']}; font-size: 12px; }}
QLabel#aviso {{ background: {C['alerta_fundo']}; border: 1px solid #F6DDB0; border-radius: 8px; padding: 8px 12px;
    color: {C['alerta']}; }}

QListWidget {{ background: transparent; border: none; outline: none; }}
QListWidget#relatorios::item {{ border-radius: 10px; margin: 2px 0; }}
QListWidget#relatorios::item:selected {{ background: {C['primaria_clara']}; }}
QListWidget#relatorios::item:hover:!selected {{ background: {C['fundo']}; }}
QListWidget#miniaturas::item {{ border-radius: 8px; padding: 4px; color: {C['texto2']}; }}
QListWidget#miniaturas::item:selected {{ background: {C['primaria_clara']}; color: {C['primaria_escura']}; }}
QLabel#badge {{ background: {C['primaria_clara']}; color: {C['primaria_escura']}; border-radius: 10px; padding: 2px 9px;
    font-weight: 700; }}
QLabel#badgeAlerta {{ background: {C['alerta_fundo']}; color: {C['alerta']}; border-radius: 10px; padding: 2px 9px; font-weight: 700; }}

QTableWidget {{ background: {C['superficie']}; border: none; gridline-color: transparent;
    selection-background-color: {C['primaria_clara']}; selection-color: {C['texto']}; }}
QTableWidget::item {{ padding: 6px; border-bottom: 1px solid {C['fundo']}; }}
QHeaderView::section {{ background: {C['superficie']}; border: none; border-bottom: 1px solid {C['borda']};
    padding: 8px 6px; color: {C['texto2']}; font-size: 12px; font-weight: 600; }}
QPlainTextEdit {{ background: {C['superficie']}; border: none; font-family: Consolas, Menlo, monospace; font-size: 12px; }}
QGraphicsView {{ background: {C['visor']}; border: none; border-radius: 10px; }}
QScrollBar:vertical {{ width: 10px; background: transparent; }}
QScrollBar::handle:vertical {{ background: {C['borda_forte']}; border-radius: 5px; min-height: 30px; }}
QScrollBar:horizontal {{ height: 10px; background: transparent; }}
QScrollBar::handle:horizontal {{ background: {C['borda_forte']}; border-radius: 5px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QLineEdit {{ background: {C['superficie']}; border: 1px solid {C['borda_forte']}; border-radius: 8px; padding: 8px 10px; }}
QLineEdit:focus {{ border-color: {C['primaria']}; }}
"""

# ícones em traço (24x24), no estilo Lucide
_ICONES = {
    "microscopio": '<path d="M6 18h8"/><path d="M3 22h18"/><path d="M14 22a7 7 0 1 0 0-14h-1"/><path d="M9 14h2"/>'
                   '<path d="M9 12a2 2 0 0 1-2-2V6h6v4a2 2 0 0 1-2 2Z"/><path d="M12 6V3a1 1 0 0 0-1-1H9a1 1 0 0 0-1 1v3"/>',
    "pasta": '<path d="M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z"/>',
    "enviar": '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m17 8-5-5-5 5"/><path d="M12 3v12"/>',
    "relatorio": '<path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z"/><path d="M14 2v4a2 2 0 0 0 2 2h4"/>'
                 '<path d="M8 18v-2"/><path d="M12 18v-6"/><path d="M16 18v-4"/>',
    "registro": '<path d="m4 17 6-6-6-6"/><path d="M12 19h8"/>',
    "servidor": '<rect x="2" y="2" width="20" height="8" rx="2"/><rect x="2" y="14" width="20" height="8" rx="2"/>'
                '<path d="M6 6h.01"/><path d="M6 18h.01"/>',
    "planilha": '<path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z"/><path d="M14 2v4a2 2 0 0 0 2 2h4"/>'
                '<path d="M8 13h2"/><path d="M14 13h2"/><path d="M8 17h2"/><path d="M14 17h2"/>',
    "imagem": '<rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="9" cy="9" r="2"/>'
              '<path d="m21 15-3.09-3.09a2 2 0 0 0-2.82 0L6 21"/>',
    "check": '<path d="M20 6 9 17l-5-5"/>',
}


def icone(nome, cor, tamanho=18):
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{cor}" '
           f'stroke-width="2" stroke-linecap="round" stroke-linejoin="round">{_ICONES[nome]}</svg>')
    escala = 2
    pix = QPixmap(tamanho * escala, tamanho * escala)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    QSvgRenderer(QByteArray(svg.encode())).render(p)
    p.end()
    pix.setDevicePixelRatio(escala)
    return QIcon(pix)


def icone_label(nome, cor, tamanho=18):
    l = QLabel()
    l.setPixmap(icone(nome, cor, tamanho).pixmap(tamanho, tamanho))
    l.setStyleSheet("background: transparent;")
    return l


def rotulo(texto, nome=None):
    l = QLabel(texto)
    if nome:
        l.setObjectName(nome)
        if nome in ("chip", "chipClasse", "badge", "badgeAlerta"):
            l.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
    return l


def largura_segmento(botao):
    """Largura que cabe o texto em negrito (o botão ativo fica em negrito e não pode cortar)."""
    f = QFont(botao.font())
    f.setBold(True)
    from PySide6.QtGui import QFontMetrics
    botao.setMinimumWidth(QFontMetrics(f).horizontalAdvance(botao.text()) + 40)


def cartao(nome="cartao"):
    f = QFrame()
    f.setObjectName(nome)
    return f


def repolir(w):
    w.style().unpolish(w)
    w.style().polish(w)


def texto_por_classe(por_classe):
    return ", ".join(f"{c}: {n}" for c, n in (por_classe or {}).items() if n) or "-"


def tamanho_legivel(n):
    for unidade in ("B", "KB", "MB", "GB"):
        if n < 1024 or unidade == "GB":
            return f"{n:.0f} {unidade}" if unidade in ("B", "KB") else f"{n:.1f} {unidade}".replace(".", ",")
        n /= 1024


# ----------------------------------------------------------------- componentes

class CarregadorMiniaturas(QThread):
    """Lê miniaturas fora da janela (fotos de microscópio são grandes)."""
    pronta = Signal(int, QImage)

    def __init__(self, caminhos, lado=220):
        super().__init__()
        self.caminhos, self.lado, self._parar = caminhos, lado, False

    def parar(self):
        self._parar = True

    def run(self):
        for i, caminho in enumerate(self.caminhos):
            if self._parar:
                return
            leitor = QImageReader(str(caminho))
            leitor.setAutoTransform(True)
            tam = leitor.size()
            if tam.isValid() and max(tam.width(), tam.height()) > self.lado:
                leitor.setScaledSize(tam.scaled(self.lado, self.lado, Qt.KeepAspectRatio))
            img = leitor.read()
            if not img.isNull():
                self.pronta.emit(i, img)


class VisualizadorImagem(QGraphicsView):
    """Imagem com zoom na roda do mouse, arrastar para mover e duplo clique para ajustar."""

    def __init__(self, aviso_inicial=""):
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self._item = QGraphicsPixmapItem()
        self._item.setTransformationMode(Qt.SmoothTransformation)
        self.scene().addItem(self._item)
        self.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setToolTip("Roda do mouse: zoom · arrastar: mover · duplo clique: ajustar")
        self._aviso = QLabel(self)
        self._aviso.setStyleSheet("color: #8FA39A; background: transparent; font-size: 13px;")
        self._aviso.setAlignment(Qt.AlignCenter)
        self._aviso.setWordWrap(True)
        self.mostrar(None, aviso_inicial)

    def mostrar(self, caminho, aviso=""):
        pix = QPixmap(str(caminho)) if caminho else QPixmap()
        self._item.setPixmap(pix)
        self.scene().setSceneRect(self._item.boundingRect())
        self._aviso.setText(aviso if pix.isNull() else "")
        self._aviso.setVisible(pix.isNull())
        self.ajustar()

    def ajustar(self):
        if not self._item.pixmap().isNull():
            self.fitInView(self._item.boundingRect().adjusted(-8, -8, 8, 8), Qt.KeepAspectRatio)

    def wheelEvent(self, e):
        fator = 1.2 if e.angleDelta().y() > 0 else 1 / 1.2
        self.scale(fator, fator)

    def mouseDoubleClickEvent(self, e):
        self.ajustar()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._aviso.setGeometry(self.rect().adjusted(24, 0, -24, 0))
        self.ajustar()


class AreaSoltar(QFrame):
    """Área tracejada: clique para escolher a pasta ou arraste a pasta aqui."""
    clicada = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("soltar")
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(210)
        v = QVBoxLayout(self)
        v.setAlignment(Qt.AlignCenter)
        v.setSpacing(6)
        circulo = QLabel()
        circulo.setFixedSize(56, 56)
        circulo.setAlignment(Qt.AlignCenter)
        circulo.setStyleSheet(f"background: {C['primaria_clara']}; border-radius: 28px;")
        circulo.setPixmap(icone("pasta", C["primaria"], 26).pixmap(26, 26))
        v.addWidget(circulo, 0, Qt.AlignCenter)
        v.addSpacing(6)
        t = rotulo("Arraste a pasta das fotos aqui", "soltarTitulo")
        t.setAlignment(Qt.AlignCenter)
        v.addWidget(t)
        s = rotulo("ou clique para escolher no computador", "secundario")
        s.setAlignment(Qt.AlignCenter)
        v.addWidget(s)

    def destacar(self, ativo):
        self.setProperty("ativo", "true" if ativo else "false")
        repolir(self)

    def mousePressEvent(self, e):
        self.clicada.emit()


class Etapas(QWidget):
    """Três etapas do envio com indicador: pendente, em andamento, concluída."""
    NOMES = ["Enviando fotos e vídeos para a IA", "Montando o quadrante completo", "Relatório pronto"]

    def __init__(self):
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        self.linhas = []
        for nome in self.NOMES:
            h = QHBoxLayout()
            h.setSpacing(10)
            bola = QLabel()
            bola.setFixedSize(22, 22)
            bola.setAlignment(Qt.AlignCenter)
            texto = QLabel(nome)
            detalhe = rotulo("", "terciario")
            col = QVBoxLayout()
            col.setSpacing(0)
            col.addWidget(texto)
            col.addWidget(detalhe)
            h.addWidget(bola, 0, Qt.AlignTop)
            h.addLayout(col, 1)
            v.addLayout(h)
            self.linhas.append((bola, texto, detalhe))
        self.definir(-1)

    def definir(self, atual, detalhe=""):
        for i, (bola, texto, det) in enumerate(self.linhas):
            if i < atual or atual >= len(self.linhas):
                bola.setStyleSheet(f"background: {C['primaria']}; border-radius: 11px;")
                bola.setPixmap(icone("check", "#FFFFFF", 13).pixmap(13, 13))
                texto.setStyleSheet(f"color: {C['texto2']};")
                det.setText("")
            elif i == atual:
                bola.setPixmap(QPixmap())
                bola.setStyleSheet(f"background: {C['superficie']}; border: 3px solid {C['primaria']}; border-radius: 11px;")
                texto.setStyleSheet("font-weight: 600;")
                det.setText(detalhe)
            else:
                bola.setPixmap(QPixmap())
                bola.setStyleSheet(f"background: {C['superficie']}; border: 2px solid {C['borda_forte']}; border-radius: 11px;")
                texto.setStyleSheet(f"color: {C['texto3']};")
                det.setText("")


class ItemRelatorio(QWidget):
    def __init__(self, rel):
        super().__init__()
        self.setAttribute(Qt.WA_TranslucentBackground)
        h = QHBoxLayout(self)
        h.setContentsMargins(12, 10, 12, 10)
        col = QVBoxLayout()
        col.setSpacing(2)
        nome = rotulo(Path(rel["pasta_origem"]).name)
        nome.setStyleSheet("font-weight: 600; background: transparent;")
        quando = datetime.fromisoformat(rel["criado_em"]).strftime("%d/%m/%Y · %H:%M")
        n_fotos = sum(1 for e in rel["itens"] if e["tipo"] == "foto")
        n_videos = len(rel["itens"]) - n_fotos
        partes = [quando, f"{n_fotos} foto{'s' if n_fotos != 1 else ''}"]
        if n_videos:
            partes.append(f"{n_videos} vídeo{'s' if n_videos != 1 else ''}")
        data = rotulo(" · ".join(partes), "terciario")
        data.setStyleSheet("background: transparent;")
        col.addWidget(nome)
        col.addWidget(data)
        h.addLayout(col, 1)
        q = rel.get("quadrante") or {}
        if rel.get("aviso") and not q:
            badge = rotulo("!", "badgeAlerta")
            badge.setToolTip(rel["aviso"])
        else:
            badge = rotulo(str(q.get("contagem_detectada", "-")), "badge")
            badge.setToolTip("nematoides no quadrante")
        h.addWidget(badge, 0, Qt.AlignVCenter)


def cabecalho_pagina(titulo, subtitulo):
    v = QVBoxLayout()
    v.setSpacing(2)
    v.addWidget(rotulo(titulo, "tituloPagina"))
    v.addWidget(rotulo(subtitulo, "subtituloPagina"))
    return v


def nova_tabela():
    t = QTableWidget(0, 5)
    t.setHorizontalHeaderLabels(["Arquivo", "Tipo", "Total", "Por classe", "Situação"])
    t.verticalHeader().setVisible(False)
    t.setShowGrid(False)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.setSelectionMode(QAbstractItemView.SingleSelection)
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.verticalHeader().setDefaultSectionSize(38)
    h = t.horizontalHeader()
    h.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    for col, modo in enumerate([QHeaderView.Stretch, QHeaderView.ResizeToContents, QHeaderView.ResizeToContents,
                                QHeaderView.Stretch, QHeaderView.ResizeToContents]):
        h.setSectionResizeMode(col, modo)
    return t


def adicionar_linha(tabela, e):
    linha = tabela.rowCount()
    tabela.insertRow(linha)
    total = e.get("contagem_detectada")
    valores = [e["arquivo"], "Vídeo" if e["tipo"] == "video" else "Foto", "" if total is None else total,
               texto_por_classe(e.get("contagem_por_classe")), SITUACAO.get(e["status"], e["status"])]
    for col, val in enumerate(valores):
        item = QTableWidgetItem()
        item.setData(Qt.DisplayRole, val)
        if col == 2:
            item.setFont(QFont(item.font().family(), -1, QFont.DemiBold))
        if col == 4:
            cor = C["primaria"] if e["status"] == "ok" else C["erro"]
            item.setForeground(QColor(cor))
            item.setToolTip(e.get("mensagem", ""))
        tabela.setItem(linha, col, item)


class DialogoServidor(QDialog):
    def __init__(self, pai, url, chave):
        super().__init__(pai)
        self.setWindowTitle("Servidor do Feksa")
        self.setMinimumWidth(440)
        self.setStyleSheet(f"QDialog {{ background: {C['superficie']}; }}")
        v = QVBoxLayout(self)
        v.setContentsMargins(22, 20, 22, 18)
        v.setSpacing(4)
        v.addWidget(rotulo("Conexão com o servidor", "tituloCartao"))
        d = rotulo("Endereço e chave combinados com quem cuida do servidor do Feksa.", "secundario")
        d.setWordWrap(True)
        v.addWidget(d)
        v.addSpacing(12)
        form = QFormLayout()
        form.setVerticalSpacing(10)
        self.ed_url = QLineEdit(url)
        self.ed_url.setPlaceholderText("http://192.168.1.50:8000")
        self.ed_chave = QLineEdit(chave)
        self.ed_chave.setEchoMode(QLineEdit.Password)
        self.ed_chave.setPlaceholderText("Mesma FEKSA_API_KEY do servidor")
        form.addRow("Endereço", self.ed_url)
        form.addRow("Chave de acesso", self.ed_chave)
        v.addLayout(form)
        v.addSpacing(14)
        botoes = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        botoes.button(QDialogButtonBox.Save).setText("Salvar")
        botoes.button(QDialogButtonBox.Save).setObjectName("primario")
        botoes.button(QDialogButtonBox.Cancel).setText("Cancelar")
        botoes.accepted.connect(self.accept)
        botoes.rejected.connect(self.reject)
        v.addWidget(botoes)


# ----------------------------------------------------------------- janela

class JanelaLaboratorio(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Contador de Nematoides")
        self.resize(1360, 860)
        self.setMinimumSize(1120, 720)
        self.setAcceptDrops(True)
        self.config = QSettings("nematode-counter", "laboratorio")
        self.servidor_ok = False
        self.envio = None
        self.miniaturas = None
        self._carregadores_antigos = []  # mantidos vivos até terminar: QThread destruído rodando fecha o app
        self.pasta = None
        self.itens_envio = []
        self.relatorios = []
        self.relatorio_atual = None

        raiz = QWidget()
        self.setCentralWidget(raiz)
        h = QHBoxLayout(raiz)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        h.addWidget(self._lateral())
        conteudo = QWidget()
        conteudo.setObjectName("conteudo")
        vc = QVBoxLayout(conteudo)
        vc.setContentsMargins(32, 28, 32, 28)
        self.paginas = QStackedWidget()
        self.paginas.addWidget(self._pagina_analise())
        self.paginas.addWidget(self._pagina_relatorios())
        self.paginas.addWidget(self._pagina_registro())
        vc.addWidget(self.paginas)
        h.addWidget(conteudo, 1)

        self.emissor = EmissorLog()
        self.emissor.texto.connect(lambda t: self.log.appendPlainText(f"{datetime.now():%H:%M:%S}  {t}"))
        sys.stdout = SaidaParaJanela(self.emissor, sys.__stdout__)
        sys.stderr = SaidaParaJanela(self.emissor, sys.__stderr__)

        cl.preparar_pastas()
        cl.configurar_log()  # mensagens do cliente aparecem em "Registro" e em resultados_recebidos/cliente.log
        limpar_fila_interface()  # cópias que sobraram se a janela foi fechada no meio de um envio
        PASTA_RELATORIOS.mkdir(parents=True, exist_ok=True)
        self.url = self.config.value("url", os.getenv("FEKSA_SERVER_URL", ""))
        self.chave = self.config.value("chave", os.getenv("FEKSA_API_KEY", ""))
        self._aplicar_servidor()
        self._carregar_relatorios()
        ultima = self.config.value("pasta", "")
        if ultima and Path(ultima).is_dir():
            self._definir_pasta(Path(ultima))

        self.rede = QNetworkAccessManager(self)
        self.timer_saude = QTimer(self)
        self.timer_saude.timeout.connect(self._checar_servidor)
        self.timer_saude.start(8000)
        self._checar_servidor()

        self.data_retencao = None
        self.timer_retencao = QTimer(self)
        self.timer_retencao.timeout.connect(self._retencao)
        self.timer_retencao.start(60 * 60 * 1000)
        QTimer.singleShot(800, self._retencao)

    # ---- barra lateral
    def _lateral(self):
        f = QFrame()
        f.setObjectName("lateral")
        f.setFixedWidth(232)
        v = QVBoxLayout(f)
        v.setContentsMargins(14, 22, 14, 16)
        v.setSpacing(4)

        marca = QHBoxLayout()
        marca.setSpacing(10)
        logo = QLabel()
        logo.setFixedSize(36, 36)
        logo.setAlignment(Qt.AlignCenter)
        logo.setStyleSheet(f"background: {C['primaria']}; border-radius: 9px;")
        logo.setPixmap(icone("microscopio", "#FFFFFF", 20).pixmap(20, 20))
        marca.addWidget(logo)
        col = QVBoxLayout()
        col.setSpacing(0)
        col.addWidget(rotulo("Nematoides", "marca"))
        col.addWidget(rotulo("Contador com IA", "marcaSub"))
        marca.addLayout(col, 1)
        v.addLayout(marca)
        v.addSpacing(26)

        self.grupo_nav = QButtonGroup(self)
        self.botoes_nav = []
        for i, (nome, ic) in enumerate([("Nova análise", "enviar"), ("Relatórios", "relatorio"), ("Registro", "registro")]):
            b = QPushButton(f"  {nome}")
            b.setObjectName("nav")
            b.setCheckable(True)
            b.setIcon(icone(ic, C["lateral_texto"]))
            b.setIconSize(QSize(18, 18))
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=i: self._ir_para(k))
            self.grupo_nav.addButton(b, i)
            self.botoes_nav.append((b, ic))
            v.addWidget(b)
        v.addStretch()

        caixa = QFrame()
        caixa.setObjectName("statusServidor")
        vs = QVBoxLayout(caixa)
        vs.setContentsMargins(12, 12, 12, 12)
        vs.setSpacing(4)
        linha = QHBoxLayout()
        linha.setSpacing(8)
        self.bolinha = QLabel()
        self.bolinha.setFixedSize(9, 9)
        linha.addWidget(self.bolinha)
        self.lbl_servidor = rotulo("Verificando servidor", "statusTitulo")
        linha.addWidget(self.lbl_servidor, 1)
        vs.addLayout(linha)
        self.lbl_servidor_det = rotulo("", "statusDetalhe")
        self.lbl_servidor_det.setWordWrap(True)
        vs.addWidget(self.lbl_servidor_det)
        vs.addSpacing(6)
        b = QPushButton("  Configurar servidor")
        b.setObjectName("lateralBotao")
        b.setIcon(icone("servidor", "#FFFFFF", 14))
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(self._configurar_servidor)
        vs.addWidget(b)
        v.addWidget(caixa)
        self._ir_para(0)
        return f

    def _ir_para(self, indice):
        self.grupo_nav.button(indice).setChecked(True)
        for i, (b, ic) in enumerate(self.botoes_nav):
            b.setIcon(icone(ic, "#FFFFFF" if i == indice else C["lateral_texto"]))
        if hasattr(self, "paginas"):
            self.paginas.setCurrentIndex(indice)

    # ---- página: nova análise
    def _pagina_analise(self):
        p = QWidget()
        v = QVBoxLayout(p)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(22)
        v.addLayout(cabecalho_pagina(
            "Nova análise",
            "Escolha a pasta com as fotos do quadrante. A IA conta os nematoides e monta o quadrante completo.",
        ))
        h = QHBoxLayout()
        h.setSpacing(20)

        esquerda = QVBoxLayout()
        esquerda.setSpacing(16)
        self.cartao_pasta = cartao()
        self.cartao_pasta.setFixedWidth(400)
        vp = QVBoxLayout(self.cartao_pasta)
        vp.setContentsMargins(20, 18, 20, 20)
        vp.setSpacing(12)
        vp.addWidget(rotulo("Pasta das fotos", "tituloCartao"))
        self.area_soltar = AreaSoltar()
        self.area_soltar.clicada.connect(self._escolher_pasta)
        vp.addWidget(self.area_soltar)
        self.bloco_pasta = self._pasta_escolhida()
        self.bloco_pasta.setVisible(False)
        vp.addWidget(self.bloco_pasta)
        esquerda.addWidget(self.cartao_pasta)

        self.btn_analisar = QPushButton("  Analisar pasta")
        self.btn_analisar.setObjectName("primario")
        self.btn_analisar.setIcon(icone("enviar", "#FFFFFF", 18))
        self.btn_analisar.setIconSize(QSize(18, 18))
        self.btn_analisar.setCursor(Qt.PointingHandCursor)
        self.btn_analisar.clicked.connect(self._enviar)
        esquerda.addWidget(self.btn_analisar)

        self.cartao_progresso = cartao()
        vpr = QVBoxLayout(self.cartao_progresso)
        vpr.setContentsMargins(20, 18, 20, 18)
        vpr.setSpacing(14)
        cab = QHBoxLayout()
        cab.addWidget(rotulo("Andamento", "tituloCartao"))
        cab.addStretch()
        self.btn_parar = QPushButton("Parar")
        self.btn_parar.setObjectName("link")
        self.btn_parar.setCursor(Qt.PointingHandCursor)
        self.btn_parar.clicked.connect(self._cancelar)
        cab.addWidget(self.btn_parar)
        vpr.addLayout(cab)
        self.etapas = Etapas()
        vpr.addWidget(self.etapas)
        self.barra = QProgressBar()
        self.barra.setTextVisible(False)
        vpr.addWidget(self.barra)
        self.cartao_progresso.setVisible(False)
        esquerda.addWidget(self.cartao_progresso)
        esquerda.addStretch()
        h.addLayout(esquerda)

        direita = cartao()
        vd = QVBoxLayout(direita)
        vd.setContentsMargins(20, 18, 20, 20)
        vd.setSpacing(12)
        cab_d = QHBoxLayout()
        self.lbl_direita = rotulo("Pré-visualização", "tituloCartao")
        cab_d.addWidget(self.lbl_direita)
        cab_d.addStretch()
        self.lbl_direita_det = rotulo("", "secundario")
        cab_d.addWidget(self.lbl_direita_det)
        vd.addLayout(cab_d)
        self.pilha_direita = QStackedWidget()
        vazio = QWidget()
        vv = QVBoxLayout(vazio)
        vv.setAlignment(Qt.AlignCenter)
        vv.addWidget(icone_label("imagem", C["borda_forte"], 44), 0, Qt.AlignCenter)
        t = rotulo("As fotos da pasta aparecem aqui", "secundario")
        t.setAlignment(Qt.AlignCenter)
        vv.addWidget(t)
        self.pilha_direita.addWidget(vazio)
        self.lista_miniaturas = QListWidget()
        self.lista_miniaturas.setObjectName("miniaturas")
        self.lista_miniaturas.setViewMode(QListView.IconMode)
        self.lista_miniaturas.setIconSize(QSize(168, 126))
        self.lista_miniaturas.setGridSize(QSize(188, 162))
        self.lista_miniaturas.setResizeMode(QListView.Adjust)
        self.lista_miniaturas.setMovement(QListView.Static)
        self.lista_miniaturas.setSelectionMode(QAbstractItemView.NoSelection)
        self.lista_miniaturas.setSpacing(4)
        self.pilha_direita.addWidget(self.lista_miniaturas)
        self.vis_envio = VisualizadorImagem("Aguardando a primeira foto voltar da IA...")
        self.pilha_direita.addWidget(self.vis_envio)
        vd.addWidget(self.pilha_direita, 1)
        h.addWidget(direita, 1)
        v.addLayout(h, 1)
        self._atualizar_botao()
        return p

    def _pasta_escolhida(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 4, 0, 0)
        v.setSpacing(10)
        linha = QHBoxLayout()
        linha.setSpacing(12)
        circulo = QLabel()
        circulo.setFixedSize(44, 44)
        circulo.setAlignment(Qt.AlignCenter)
        circulo.setStyleSheet(f"background: {C['primaria_clara']}; border-radius: 10px;")
        circulo.setPixmap(icone("pasta", C["primaria"], 22).pixmap(22, 22))
        linha.addWidget(circulo, 0, Qt.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(2)
        self.lbl_nome_pasta = rotulo("", "nomePasta")
        self.lbl_caminho = rotulo("", "terciario")
        col.addWidget(self.lbl_nome_pasta)
        col.addWidget(self.lbl_caminho)
        linha.addLayout(col, 1)
        v.addLayout(linha)
        self.chips = QHBoxLayout()
        self.chips.setSpacing(6)
        v.addLayout(self.chips)
        trocar = QPushButton("Trocar pasta")
        trocar.setObjectName("link")
        trocar.setCursor(Qt.PointingHandCursor)
        trocar.clicked.connect(self._escolher_pasta)
        v.addWidget(trocar, 0, Qt.AlignLeft)
        self.lbl_ja_enviada = rotulo("", "terciario")
        self.lbl_ja_enviada.setWordWrap(True)
        v.addWidget(self.lbl_ja_enviada)
        return w

    # ---- página: relatórios
    def _pagina_relatorios(self):
        p = QWidget()
        v = QVBoxLayout(p)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(22)
        v.addLayout(cabecalho_pagina("Relatórios", "Resultado que a IA devolveu para cada pasta enviada."))
        h = QHBoxLayout()
        h.setSpacing(20)

        lista_cartao = cartao()
        lista_cartao.setFixedWidth(300)
        vl = QVBoxLayout(lista_cartao)
        vl.setContentsMargins(8, 10, 8, 8)
        self.lista = QListWidget()
        self.lista.setObjectName("relatorios")
        self.lista.currentRowChanged.connect(self._selecionou_relatorio)
        vl.addWidget(self.lista)
        h.addWidget(lista_cartao)

        self.pilha_relatorio = QStackedWidget()
        vazio = cartao()
        vv = QVBoxLayout(vazio)
        vv.setAlignment(Qt.AlignCenter)
        vv.setSpacing(8)
        vv.addWidget(icone_label("relatorio", C["borda_forte"], 48), 0, Qt.AlignCenter)
        vv.addWidget(rotulo("Nenhum relatório ainda", "tituloCartao"), 0, Qt.AlignCenter)
        vv.addWidget(rotulo("Envie uma pasta de fotos para a IA analisar.", "secundario"), 0, Qt.AlignCenter)
        b = QPushButton("Fazer uma análise")
        b.setObjectName("link")
        b.clicked.connect(lambda: self._ir_para(0))
        vv.addWidget(b, 0, Qt.AlignCenter)
        self.pilha_relatorio.addWidget(vazio)
        self.pilha_relatorio.addWidget(self._detalhe_relatorio())
        h.addWidget(self.pilha_relatorio, 1)
        v.addLayout(h, 1)
        return p

    def _detalhe_relatorio(self):
        c = cartao()
        v = QVBoxLayout(c)
        v.setContentsMargins(24, 20, 24, 20)
        v.setSpacing(16)

        topo = QHBoxLayout()
        col = QVBoxLayout()
        col.setSpacing(2)
        self.lbl_rel_titulo = rotulo("", "tituloPagina")
        self.lbl_rel_titulo.setStyleSheet("font-size: 20px;")
        self.lbl_rel_meta = rotulo("", "secundario")
        col.addWidget(self.lbl_rel_titulo)
        col.addWidget(self.lbl_rel_meta)
        topo.addLayout(col, 1)
        for texto, ic, alvo in [("Planilha", "planilha", "relatorio.csv"), ("Pasta", "pasta", "")]:
            b = QPushButton(f"  {texto}")
            b.setIcon(icone(ic, C["texto2"], 16))
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, a=alvo: self._abrir_do_relatorio(a))
            topo.addWidget(b, 0, Qt.AlignTop)
        v.addLayout(topo)

        numeros = QHBoxLayout()
        numeros.setSpacing(12)
        destaque = cartao("destaque")
        vd = QVBoxLayout(destaque)
        vd.setContentsMargins(20, 16, 20, 16)
        vd.setSpacing(2)
        self.lbl_destaque_rotulo = rotulo("NEMATOIDES NO QUADRANTE", "destaqueRotulo")
        vd.addWidget(self.lbl_destaque_rotulo)
        self.lbl_destaque = rotulo("-", "destaqueNumero")
        vd.addWidget(self.lbl_destaque)
        self.chips_classes = QHBoxLayout()
        self.chips_classes.setSpacing(6)
        vd.addLayout(self.chips_classes)
        numeros.addWidget(destaque, 3)
        grade = QGridLayout()
        grade.setSpacing(12)
        self.minis = {}
        for i, (chave, nome) in enumerate([
            ("encaixe", "fotos encaixadas no quadrante"),
            ("repetidos", "repetidos nas bordas, removidos"),
            ("videos", "nematoides nos vídeos"),
            ("erros", "arquivos com erro"),
        ]):
            m = cartao("mini")
            vm = QVBoxLayout(m)
            vm.setContentsMargins(16, 12, 16, 12)
            vm.setSpacing(0)
            n = rotulo("-", "miniNumero")
            vm.addWidget(n)
            r = rotulo(nome, "miniRotulo")
            r.setWordWrap(True)
            vm.addWidget(r)
            self.minis[chave] = n
            grade.addWidget(m, i // 2, i % 2)
        numeros.addLayout(grade, 4)
        v.addLayout(numeros)

        self.lbl_aviso = rotulo("", "aviso")
        self.lbl_aviso.setWordWrap(True)
        v.addWidget(self.lbl_aviso)

        seg = QFrame()
        seg.setObjectName("segmentos")
        hs = QHBoxLayout(seg)
        hs.setContentsMargins(4, 4, 4, 4)
        hs.setSpacing(4)
        self.grupo_vista = QButtonGroup(self)
        self.botoes_vista = []
        for i, nome in enumerate(["Quadrante", "Fotos", "Tabela"]):
            b = QPushButton(nome)
            b.setObjectName("segmento")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=i: self._vista(k))
            largura_segmento(b)
            self.grupo_vista.addButton(b, i)
            self.botoes_vista.append(b)
            hs.addWidget(b)
        linha_seg = QHBoxLayout()
        linha_seg.addWidget(seg)
        linha_seg.addStretch()
        self.lbl_vista_det = rotulo("", "terciario")
        linha_seg.addWidget(self.lbl_vista_det)
        v.addLayout(linha_seg)

        self.pilha_vista = QStackedWidget()
        self.vis_quadrante = VisualizadorImagem("Este envio não tem quadrante montado.")
        self.pilha_vista.addWidget(self.vis_quadrante)
        fotos = QWidget()
        vf = QVBoxLayout(fotos)
        vf.setContentsMargins(0, 0, 0, 0)
        vf.setSpacing(10)
        self.vis_foto = VisualizadorImagem("Escolha uma foto abaixo.")
        vf.addWidget(self.vis_foto, 1)
        self.tira = QListWidget()
        self.tira.setObjectName("miniaturas")
        self.tira.setViewMode(QListView.IconMode)
        self.tira.setFlow(QListView.LeftToRight)
        self.tira.setWrapping(False)
        self.tira.setIconSize(QSize(112, 80))
        self.tira.setGridSize(QSize(128, 112))
        self.tira.setFixedHeight(124)
        self.tira.setMovement(QListView.Static)
        self.tira.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.tira.currentRowChanged.connect(self._selecionou_foto)
        vf.addWidget(self.tira)
        self.pilha_vista.addWidget(fotos)
        self.tab_rel = nova_tabela()
        self.pilha_vista.addWidget(self.tab_rel)
        v.addWidget(self.pilha_vista, 1)
        return c

    # ---- página: registro
    def _pagina_registro(self):
        p = QWidget()
        v = QVBoxLayout(p)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(22)
        v.addLayout(cabecalho_pagina("Registro", "O que aconteceu em cada envio, para conferir quando algo der errado."))
        c = cartao()
        vc = QVBoxLayout(c)
        vc.setContentsMargins(14, 12, 14, 12)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(3000)
        vc.addWidget(self.log)
        v.addWidget(c, 1)
        return p

    # ---- servidor
    def _url_base(self):
        url = (self.url or "").strip().rstrip("/")
        if url and "://" not in url:
            url = "http://" + url
        if url.endswith("/analisar"):
            url = url[: -len("/analisar")]
        return url

    def _aplicar_servidor(self):
        base = self._url_base()
        if base:
            cl.SERVIDOR_FEKSA_URL = f"{base}/analisar"
        cl.API_KEY = (self.chave or "").strip() or None

    def _configurar_servidor(self):
        dlg = DialogoServidor(self, self._url_base(), self.chave or "")
        if dlg.exec() == QDialog.Accepted:
            self.url = dlg.ed_url.text().strip()
            self.chave = dlg.ed_chave.text().strip()
            self.config.setValue("url", self._url_base())
            self.config.setValue("chave", self.chave)
            self._aplicar_servidor()
            self._estado_servidor(False, "Testando conexão", C["texto3"])
            self._checar_servidor()

    def _checar_servidor(self):
        base = self._url_base()
        if not base:
            self._estado_servidor(False, "Servidor não configurado", C["texto3"], "Clique em Configurar servidor.")
            return
        pedido = QNetworkRequest(QUrl(f"{base}/saude"))
        pedido.setTransferTimeout(4000)
        resposta = self.rede.get(pedido)
        resposta.finished.connect(lambda r=resposta: self._saude_recebida(r))

    def _saude_recebida(self, resposta):
        resposta.deleteLater()
        if resposta.error() != QNetworkReply.NoError:
            self._estado_servidor(False, "Servidor fora do ar", "#E5484D", "Confira se ele está ligado e o endereço.")
            return
        try:
            dados = json.loads(bytes(resposta.readAll()).decode("utf-8"))
        except ValueError:
            self._estado_servidor(False, "Endereço errado", "#E5484D", "Não é o servidor do Feksa.")
            return
        if not dados.get("modelo_carregado"):
            self._estado_servidor(False, "IA não carregada", "#F5A524", dados.get("erro_modelo") or "")
            return
        classes = ", ".join(dados.get("classes") or [])
        self._estado_servidor(True, "Servidor online", "#3DD68C", f"IA pronta · {dados.get('dispositivo', '')}", classes)

    def _estado_servidor(self, ok, texto, cor, detalhe="", dica=""):
        self.servidor_ok = ok
        self.bolinha.setStyleSheet(f"background: {cor}; border-radius: 4px;")
        self.lbl_servidor.setText(texto)
        self.lbl_servidor_det.setText(detalhe)
        self.lbl_servidor_det.setToolTip(dica)
        self._atualizar_botao()

    # ---- pasta
    def _escolher_pasta(self):
        inicial = str(self.pasta) if self.pasta else ""
        pasta = QFileDialog.getExistingDirectory(self, "Pasta com as fotos do microscópio", inicial)
        if pasta:
            self._definir_pasta(Path(pasta))

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            self.area_soltar.destacar(True)

    def dragLeaveEvent(self, e):
        self.area_soltar.destacar(False)

    def dropEvent(self, e):
        self.area_soltar.destacar(False)
        for url in e.mimeData().urls():
            p = Path(url.toLocalFile())
            self._definir_pasta(p if p.is_dir() else p.parent)
            self._ir_para(0)
            break

    def _definir_pasta(self, pasta: Path):
        if self.envio is not None:
            return
        self.pasta = pasta
        self.config.setValue("pasta", str(pasta))
        fotos, videos = listar_midias(pasta)
        self.lbl_nome_pasta.setText(pasta.name)
        largura = 290
        self.lbl_caminho.setText(self.lbl_caminho.fontMetrics().elidedText(str(pasta.parent), Qt.ElideMiddle, largura))
        self.lbl_caminho.setToolTip(str(pasta))
        while self.chips.count():
            item = self.chips.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        tamanho = sum(p.stat().st_size for p in fotos + videos)
        for texto in [f"{len(fotos)} foto{'s' if len(fotos) != 1 else ''}",
                      f"{len(videos)} vídeo{'s' if len(videos) != 1 else ''}", tamanho_legivel(tamanho)]:
            self.chips.addWidget(rotulo(texto, "chip"))
        self.chips.addStretch()
        anteriores = [r for r in self.relatorios if r.get("pasta_origem") == str(pasta)]
        self.lbl_ja_enviada.setText(
            f"Esta pasta já foi analisada em {datetime.fromisoformat(anteriores[0]['criado_em']):%d/%m às %H:%M}. "
            "Enviar de novo gera outro relatório." if anteriores else ""
        )
        self.lbl_ja_enviada.setVisible(bool(anteriores))
        self.area_soltar.setVisible(False)
        self.bloco_pasta.setVisible(True)
        self._mostrar_miniaturas(fotos + videos)
        self._atualizar_botao()

    def _aposentar_carregador(self):
        """Para o carregador de miniaturas atual sem esperar: ler um TIFF grande pode levar vários segundos."""
        antigo = self.miniaturas
        self.miniaturas = None
        if antigo is None:
            return
        try:
            antigo.pronta.disconnect()  # miniaturas atrasadas da pasta anterior não entram na lista nova
        except (RuntimeError, TypeError):
            pass
        antigo.parar()
        if not antigo.isFinished():
            self._carregadores_antigos.append(antigo)
            antigo.finished.connect(
                lambda a=antigo: self._carregadores_antigos.remove(a) if a in self._carregadores_antigos else None
            )

    def _mostrar_miniaturas(self, midias):
        self._aposentar_carregador()
        self.lista_miniaturas.clear()
        self.lbl_direita.setText("Fotos da pasta")
        self.lbl_direita_det.setText(f"{len(midias)} arquivo{'s' if len(midias) != 1 else ''}")
        if not midias:
            self.pilha_direita.setCurrentIndex(0)
            return
        reserva = icone("imagem", C["borda_forte"], 48)
        fotos = []
        for p in midias:
            item = QListWidgetItem(reserva, p.name if len(p.name) <= 24 else p.name[:21] + "...")
            item.setToolTip(p.name)
            self.lista_miniaturas.addItem(item)
            fotos.append(p if p.suffix.lower() in cl.EXTENSOES_FOTO else None)
        self.pilha_direita.setCurrentIndex(1)
        self._indices_miniaturas = [i for i, p in enumerate(fotos) if p]
        self.miniaturas = CarregadorMiniaturas([p for p in fotos if p])
        self.miniaturas.pronta.connect(
            lambda i, img: self.lista_miniaturas.item(self._indices_miniaturas[i]).setIcon(QIcon(QPixmap.fromImage(img)))
        )
        self.miniaturas.start()

    def _atualizar_botao(self):
        if not hasattr(self, "btn_analisar"):
            return
        tem_midia = self.pasta is not None and self.lista_miniaturas.count() > 0
        rodando = self.envio is not None
        self.btn_analisar.setEnabled(tem_midia and not rodando)
        if rodando:
            self.btn_analisar.setText("  Analisando...")
        elif not self.servidor_ok and tem_midia:
            self.btn_analisar.setText("  Analisar pasta")
            self.btn_analisar.setToolTip("O servidor está fora do ar ou não configurado.")
        else:
            self.btn_analisar.setText("  Analisar pasta")
            self.btn_analisar.setToolTip("")

    # ---- envio
    def _enviar(self):
        if not self.servidor_ok:
            QMessageBox.warning(self, "Servidor indisponível",
                                f"{self.lbl_servidor.text()}. {self.lbl_servidor_det.text()}\n\n"
                                "Use 'Configurar servidor' na barra lateral para conferir o endereço e a chave.")
            return
        self.itens_envio = []
        self.envio = EnvioLote(self.pasta)
        self.envio.progresso.connect(self._progresso)
        self.envio.item.connect(self._item_enviado)
        self.envio.concluido.connect(self._envio_concluido)
        self.envio.finished.connect(self._fim_envio)
        self.cartao_progresso.setVisible(True)
        self.btn_parar.setVisible(True)
        self.btn_parar.setEnabled(True)
        self._quadrante_iniciado = False
        self.etapas.definir(0, "Preparando...")
        self.barra.setRange(0, 0)
        self.lbl_direita.setText("Resultado da IA")
        self.lbl_direita_det.setText("")
        self.vis_envio.mostrar(None, "Aguardando a primeira foto voltar da IA...")
        self.pilha_direita.setCurrentIndex(2)
        self.envio.start()
        self._atualizar_botao()

    def _cancelar(self):
        if self.envio:
            self.envio.cancelar()
            self.btn_parar.setEnabled(False)
            self.btn_parar.setText("Parando após o arquivo atual...")

    def _progresso(self, feitos, total, texto):
        self.barra.setRange(0, total)
        self.barra.setValue(feitos)
        if texto == "Concluído":
            self.etapas.definir(3)
        elif texto.startswith("Montando") or self._quadrante_iniciado:
            # depois do quadrante ainda podem vir os vídeos: a etapa não volta para trás
            self._quadrante_iniciado = True
            self.etapas.definir(1, texto)
        else:
            self.etapas.definir(0, texto)

    def _item_enviado(self, e):
        self.itens_envio.append(e)
        imagem = self.envio.destino / e["imagem"] if e.get("imagem") else None
        total = e.get("contagem_detectada")
        self.lbl_direita.setText(e["arquivo"])
        self.lbl_direita_det.setText(
            f"{'?' if total is None else total} detecç{'ão' if total == 1 else 'ões'}" if e["status"] == "ok"
            else SITUACAO.get(e["status"], e["status"])
        )
        self.vis_envio.mostrar(imagem, e.get("mensagem") or "Sem imagem marcada.")

    def _envio_concluido(self, caminho):
        rel = json.loads(Path(caminho).read_text(encoding="utf-8"))
        self._carregar_relatorios(selecionar=rel["lote"])
        self._ir_para(1)
        if rel.get("aviso"):
            QMessageBox.warning(self, "Envio com aviso", rel["aviso"])

    def _fim_envio(self):
        self.envio = None
        self.cartao_progresso.setVisible(False)
        self.btn_parar.setText("Parar")
        if self.pasta:
            self._definir_pasta(self.pasta)
        self._atualizar_botao()

    # ---- relatórios
    def _ler_relatorios(self):
        lista = []
        for arq in PASTA_RELATORIOS.glob("*/relatorio.json"):
            try:
                rel = json.loads(arq.read_text(encoding="utf-8"))
                rel["_pasta"] = arq.parent
                lista.append(rel)
            except (OSError, ValueError):
                continue
        return sorted(lista, key=lambda r: r.get("criado_em", ""), reverse=True)

    def _carregar_relatorios(self, selecionar=None):
        self.relatorios = self._ler_relatorios()
        self.lista.blockSignals(True)
        self.lista.clear()
        alvo = 0
        for i, r in enumerate(self.relatorios):
            w = ItemRelatorio(r)
            item = QListWidgetItem()
            item.setSizeHint(QSize(0, 62))
            self.lista.addItem(item)
            self.lista.setItemWidget(item, w)
            if r["lote"] == selecionar:
                alvo = i
        self.lista.blockSignals(False)
        self.pilha_relatorio.setCurrentIndex(1 if self.relatorios else 0)
        if self.relatorios:
            self.lista.setCurrentRow(alvo)
            self._selecionou_relatorio(alvo)

    def _selecionou_relatorio(self, linha):
        if not (0 <= linha < len(self.relatorios)):
            return
        r = self.relatorio_atual = self.relatorios[linha]
        q = r.get("quadrante") or {}
        itens = r["itens"]
        fotos = [e for e in itens if e["tipo"] == "foto"]
        videos = [e for e in itens if e["tipo"] == "video"]
        erros = [e for e in itens if e["status"] != "ok"]

        self.lbl_rel_titulo.setText(Path(r["pasta_origem"]).name)
        meta = [datetime.fromisoformat(r["criado_em"]).strftime("%d/%m/%Y às %H:%M"),
                f"{len(fotos)} foto{'s' if len(fotos) != 1 else ''}"]
        if videos:
            meta.append(f"{len(videos)} vídeo{'s' if len(videos) != 1 else ''}")
        if r.get("confianca_minima") is not None:
            meta.append(f"confiança mínima {r['confianca_minima']:.2f}".replace(".", ","))
        self.lbl_rel_meta.setText("  ·  ".join(meta))

        soma_videos = sum(e.get("contagem_detectada") or 0 for e in videos if e["status"] == "ok")
        if q:
            self.lbl_destaque_rotulo.setText("NEMATOIDES NO QUADRANTE")
            self.lbl_destaque.setText(str(q.get("contagem_detectada", 0)))
            por_classe = q.get("contagem_por_classe", {})
        elif videos:
            self.lbl_destaque_rotulo.setText("NEMATOIDES NOS VÍDEOS")
            self.lbl_destaque.setText(str(soma_videos))
            por_classe = {}
        else:
            self.lbl_destaque_rotulo.setText("NEMATOIDES NO QUADRANTE")
            self.lbl_destaque.setText("-")
            por_classe = {}
        while self.chips_classes.count():
            it = self.chips_classes.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        for classe, n in sorted(por_classe.items(), key=lambda kv: -kv[1]):
            if n:
                self.chips_classes.addWidget(rotulo(f"{classe}  {n}", "chipClasse"))
        self.chips_classes.addStretch()

        self.minis["encaixe"].setText(f"{q['fotos_encaixadas']}/{q['fotos_total']}" if q else "-")
        self.minis["repetidos"].setText(str(q.get("repetidas_removidas", "-")) if q else "-")
        self.minis["videos"].setText(str(soma_videos) if videos else "-")
        self.minis["erros"].setText(str(len(erros)))
        self.minis["erros"].setStyleSheet(f"color: {C['erro']};" if erros else "")

        avisos = []
        if r.get("aviso"):
            avisos.append(r["aviso"])
        if q.get("fotos_fora_do_quadrante"):
            avisos.append("Sem sobreposição com as outras (aparecem separadas, embaixo do quadrante): "
                          + ", ".join(q["fotos_fora_do_quadrante"]))
        self.lbl_aviso.setText("\n".join(avisos))
        self.lbl_aviso.setVisible(bool(avisos))

        self.vis_quadrante.mostrar(r["_pasta"] / q["imagem_local"] if q.get("imagem_local") else None,
                                   "Este envio não tem quadrante montado.")
        self.tira.blockSignals(True)
        self.tira.clear()
        for e in itens:
            caminho = r["_pasta"] / e["imagem"] if e.get("imagem") else None
            pix = QPixmap(str(caminho)).scaled(224, 160, Qt.KeepAspectRatio, Qt.SmoothTransformation) \
                if caminho and caminho.exists() else icone("imagem", C["borda_forte"], 40).pixmap(40, 40)
            total = e.get("contagem_detectada")
            legenda = f"{e['arquivo'][:14]}{'…' if len(e['arquivo']) > 14 else ''} · {'-' if total is None else total}"
            item = QListWidgetItem(QIcon(pix), legenda)
            item.setToolTip(e["arquivo"])
            self.tira.addItem(item)
        self.tira.blockSignals(False)
        self.tab_rel.setRowCount(0)
        for e in itens:
            adicionar_linha(self.tab_rel, e)
        self.botoes_vista[0].setText("Quadrante")
        self.botoes_vista[1].setText(f"Fotos e vídeos ({len(itens)})")
        largura_segmento(self.botoes_vista[1])
        self._vista(0 if q.get("imagem_local") else 1)
        if itens:
            self.tira.setCurrentRow(0)

    def _vista(self, k):
        self.grupo_vista.button(k).setChecked(True)
        self.pilha_vista.setCurrentIndex(k)
        dicas = ["Roda do mouse: zoom · arrastar: mover · duplo clique: ajustar",
                 "Clique numa miniatura para ver a foto marcada", ""]
        self.lbl_vista_det.setText(dicas[k])

    def _selecionou_foto(self, linha):
        r = self.relatorio_atual
        if not r or not (0 <= linha < len(r["itens"])):
            return
        e = r["itens"][linha]
        caminho = r["_pasta"] / e["imagem"] if e.get("imagem") else None
        self.vis_foto.mostrar(caminho if caminho and caminho.exists() else None,
                              e.get("mensagem") or "Sem imagem marcada para este arquivo.")

    def _abrir_do_relatorio(self, nome):
        if not self.relatorio_atual:
            return
        alvo = self.relatorio_atual["_pasta"] / nome if nome else self.relatorio_atual["_pasta"]
        if alvo.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(alvo)))

    # ---- retenção (mesmas regras do cliente)
    def _retencao(self):
        hoje = datetime.now().date()
        try:
            if self.data_retencao != hoje:
                removidas = limpar_midias_do_dia_anterior(cl.PASTA_ENVIADAS, cl.ARQUIVO_CONTROLE_RETENCAO)
                if removidas:
                    print(f"[RETENÇÃO] Removidas {removidas} mídia(s) analisada(s) de dias anteriores.")
                self.data_retencao = hoje
            verificar_espaco_e_solicitar_remocao(
                cl.PASTA_ENVIADAS, cl.ARQUIVO_CONTROLE_RETENCAO, cl.ESPACO_LIVRE_MINIMO_BYTES,
                confirmacao=self._confirmar_remocao,
            )
        except Exception as erro:
            print(f"[ERRO] Falha na retenção: {erro}")

    def _confirmar_remocao(self, mensagem):
        resposta = QMessageBox.question(
            self, "Pouco espaço em disco",
            mensagem.replace("[s/N]: ", "").strip() + "\n\nAs mídias removidas já foram analisadas.",
        )
        return "s" if resposta == QMessageBox.Yes else "n"

    def closeEvent(self, e):
        if self.envio and self.envio.isRunning():
            resposta = QMessageBox.question(
                self, "Análise em andamento",
                "Ainda há fotos sendo analisadas. Fechar mesmo assim?\n"
                "O relatório desta pasta ficará incompleto; é só enviar de novo depois.",
            )
            if resposta != QMessageBox.Yes:
                e.ignore()
                return
            sys.stdout, sys.stderr = sys.__stdout__, sys.__stderr__
            os._exit(0)  # o envio em curso não pode ser interrompido de forma limpa
        self._aposentar_carregador()
        for carregador in list(self._carregadores_antigos):
            carregador.wait(10000)
        sys.stdout, sys.stderr = sys.__stdout__, sys.__stderr__
        e.accept()


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    try:  # visual feito para tema claro; evita texto escuro em fundo escuro no Windows em modo escuro
        app.styleHints().setColorScheme(Qt.ColorScheme.Light)
    except AttributeError:
        pass
    fonte = QFont()
    fonte.setFamilies(["Segoe UI", "SF Pro Text", "Helvetica Neue", "Arial"])
    app.setFont(fonte)
    app.setStyleSheet(ESTILO)
    janela = JanelaLaboratorio()
    janela.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
