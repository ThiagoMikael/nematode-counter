import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QByteArray, QSettings, QSize, QStandardPaths, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QIcon, QImage, QImageReader, QPainter, QPixmap
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QButtonGroup, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
    QFrame, QGraphicsPixmapItem, QGraphicsScene, QGraphicsView, QGridLayout, QHBoxLayout, QHeaderView,
    QLabel, QLineEdit, QListView, QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QPlainTextEdit,
    QProgressBar, QPushButton, QScrollArea, QSizePolicy, QSpinBox, QStackedWidget, QTableWidget, QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cliente_laboratorio as cl
from envio_lote import (
    PASTA_RELATORIOS, SITUACAO, EmissorLog, EnvioLote, SaidaParaJanela, excluir_relatorio,
    exportar_planilha_geral, limpar_fila_interface, listar_midias, salvar_conferencia,
)
from laudo import gerar_laudo_pdf, separar_contagem
from gerenciador_armazenamento import (
    limpar_midias_do_dia_anterior,
    verificar_espaco_e_solicitar_remocao,
)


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
QLabel#marcaSub {{ color: {C['lateral_texto']}; font-size: 12px; }}
QPushButton#nav {{ color: {C['lateral_texto']}; background: transparent; border: none; border-radius: 8px;
    text-align: left; padding: 10px 12px; font-size: 13px; }}
QPushButton#nav:hover {{ background: {C['lateral_hover']}; color: {C['lateral_texto_forte']}; }}
QPushButton#nav:checked {{ background: {C['lateral_ativo']}; color: {C['lateral_texto_forte']}; font-weight: 600; }}
QFrame#statusServidor {{ background: {C['lateral_hover']}; border-radius: 10px; }}
QLabel#statusTitulo {{ color: {C['lateral_texto_forte']}; font-weight: 600; }}
QLabel#statusDetalhe {{ color: {C['lateral_texto']}; font-size: 12px; }}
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
QLabel#destaqueRotulo {{ color: {C['primaria_escura']}; font-size: 12px; font-weight: 600; letter-spacing: 0.5px; }}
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
QLineEdit, QSpinBox {{ background: {C['superficie']}; border: 1px solid {C['borda_forte']}; border-radius: 8px; padding: 8px 10px; }}
QLineEdit:focus, QSpinBox:focus {{ border: 2px solid {C['primaria']}; padding: 7px 9px; }}
QLabel#campo {{ color: {C['texto2']}; font-size: 12px; font-weight: 600; }}
QLabel#sucesso {{ background: {C['primaria_clara']}; border: 1px solid #CFE5D8; border-radius: 8px; padding: 9px 12px;
    color: {C['primaria_escura']}; font-weight: 600; }}
QFrame#avisoCaixa {{ background: {C['alerta_fundo']}; border: 1px solid #F6DDB0; border-radius: 8px; }}
QLabel#avisoTexto {{ color: {C['alerta']}; background: transparent; }}
QPushButton#perigo {{ color: {C['erro']}; border-color: #F1C6C2; }}
QPushButton#perigo:hover {{ background: #FDF1F0; }}
QFrame#conferencia {{ background: {C['superficie']}; border: 1px solid {C['borda']}; border-radius: 12px; }}
QPushButton:focus {{ border: 2px solid {C['primaria']}; }}
QPushButton#primario:focus {{ border: 2px solid {C['primaria_escura']}; }}
QPushButton#nav:focus {{ border: 2px solid #5FB98D; }}
QPushButton#link:focus, QPushButton#segmento:focus {{ border: 2px solid {C['primaria']}; }}
QListWidget:focus, QTableWidget:focus {{ border: 1px solid {C['primaria']}; border-radius: 8px; }}
"""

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
    "lixeira": '<path d="M3 6h18"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6"/>'
               '<path d="M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/>',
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
    f = QFont(botao.font())
    f.setBold(True)
    from PySide6.QtGui import QFontMetrics
    botao.setMinimumWidth(QFontMetrics(f).horizontalAdvance(botao.text()) + 40)


def cartao(nome="cartao"):
    f = QFrame()
    f.setObjectName(nome)
    return f


def limpar_layout(layout):
    while layout.count():
        item = layout.takeAt(0)
        w = item.widget()
        if w is not None:
            w.hide()
            w.setParent(None)
            w.deleteLater()


def repolir(w):
    w.style().unpolish(w)
    w.style().polish(w)


def tamanho_legivel(n):
    for unidade in ("B", "KB", "MB", "GB"):
        if n < 1024 or unidade == "GB":
            return f"{n:.0f} {unidade}" if unidade in ("B", "KB") else f"{n:.1f} {unidade}".replace(".", ",")
        n /= 1024


class CarregadorMiniaturas(QThread):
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
        nome = rotulo(rel.get("amostra") or Path(rel["pasta_origem"]).name)
        nome.setStyleSheet("font-weight: 600; background: transparent;")
        self.setToolTip(f"Pasta: {rel['pasta_origem']}")
        quando = datetime.fromisoformat(rel["criado_em"]).strftime("%d/%m/%Y · %H:%M")
        n_fotos = sum(1 for e in rel["itens"] if e["tipo"] == "foto")
        n_videos = len(rel["itens"]) - n_fotos
        partes = [quando, f"{n_fotos} foto{'s' if n_fotos != 1 else ''}"]
        if rel.get("conferencia"):
            partes.append("conferido")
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
            nem, ovos = separar_contagem(q.get("contagem_por_classe")) if q else ("-", "-")
            badge = rotulo(str(nem), "badge")
            badge.setToolTip(f"{nem} nematoides e {ovos} ovos no quadrante")
        h.addWidget(badge, 0, Qt.AlignVCenter)


def cabecalho_pagina(titulo, subtitulo):
    v = QVBoxLayout()
    v.setSpacing(2)
    v.addWidget(rotulo(titulo, "tituloPagina"))
    v.addWidget(rotulo(subtitulo, "subtituloPagina"))
    return v


def nova_tabela():
    t = QTableWidget(0, 5)
    t.setHorizontalHeaderLabels(["Arquivo", "Tipo", "Nematoides", "Ovos", "Situação"])
    t.verticalHeader().setVisible(False)
    t.setShowGrid(False)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.setSelectionMode(QAbstractItemView.SingleSelection)
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.verticalHeader().setDefaultSectionSize(38)
    h = t.horizontalHeader()
    h.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    for col, modo in enumerate([QHeaderView.Stretch, QHeaderView.ResizeToContents, QHeaderView.ResizeToContents,
                                QHeaderView.ResizeToContents, QHeaderView.ResizeToContents]):
        h.setSectionResizeMode(col, modo)
    return t


def adicionar_linha(tabela, e):
    linha = tabela.rowCount()
    tabela.insertRow(linha)
    ok = e["status"] == "ok"
    nem, ovos = separar_contagem(e.get("contagem_por_classe"))
    valores = [e["arquivo"], "Vídeo" if e["tipo"] == "video" else "Foto", nem if ok else "", ovos if ok else "",
               SITUACAO.get(e["status"], e["status"])]
    for col, val in enumerate(valores):
        item = QTableWidgetItem()
        item.setData(Qt.DisplayRole, val)
        if col in (2, 3):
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
        self._carregadores_antigos = []
        self.pasta = None
        self.itens_envio = []
        self.relatorios = []
        self.visiveis = []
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
        for botao in self.findChildren(QPushButton):
            botao.setFocusPolicy(Qt.TabFocus)
        conteudo.setFocusPolicy(Qt.ClickFocus)
        QTimer.singleShot(0, conteudo.setFocus)

        self.emissor = EmissorLog()
        self.emissor.texto.connect(lambda t: self.log.appendPlainText(f"{datetime.now():%H:%M:%S}  {t}"))
        sys.stdout = SaidaParaJanela(self.emissor, sys.__stdout__)
        sys.stderr = SaidaParaJanela(self.emissor, sys.__stderr__)

        cl.preparar_pastas()
        cl.configurar_log()
        limpar_fila_interface()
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

    def _pagina_analise(self):
        p = QWidget()
        v = QVBoxLayout(p)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(22)
        v.addLayout(cabecalho_pagina(
            "Nova análise",
            "Escolha a pasta com as fotos do quadrante. A IA conta os nematoides e os ovos e monta o quadrante completo.",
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
        self.lbl_tempo = rotulo("", "terciario")
        vpr.addWidget(self.lbl_tempo)
        self.timer_tempo = QTimer(self)
        self.timer_tempo.timeout.connect(self._atualizar_tempo)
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

        v.addSpacing(6)
        lbl = rotulo("Código da amostra", "campo")
        v.addWidget(lbl)
        self.ed_amostra = QLineEdit()
        self.ed_amostra.setPlaceholderText("Ex.: Soja talhão 3, repetição 2")
        self.ed_amostra.setAccessibleName("Código da amostra")
        lbl.setBuddy(self.ed_amostra)
        v.addWidget(self.ed_amostra)
        lbl = rotulo("Observações (opcional)", "campo")
        v.addWidget(lbl)
        self.ed_obs = QLineEdit()
        self.ed_obs.setPlaceholderText("Ex.: coleta de 20/11, solo argiloso")
        self.ed_obs.setAccessibleName("Observações da amostra")
        lbl.setBuddy(self.ed_obs)
        v.addWidget(self.ed_obs)
        return w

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
        vl.setContentsMargins(10, 12, 10, 10)
        vl.setSpacing(8)
        self.busca = QLineEdit()
        self.busca.setPlaceholderText("Buscar amostra ou pasta")
        self.busca.setAccessibleName("Buscar relatórios")
        self.busca.setClearButtonEnabled(True)
        self.busca.textChanged.connect(lambda _: self._preencher_lista())
        vl.addWidget(self.busca)
        self.lista = QListWidget()
        self.lista.setObjectName("relatorios")
        self.lista.setAccessibleName("Relatórios")
        self.lista.currentRowChanged.connect(self._selecionou_relatorio)
        vl.addWidget(self.lista, 1)
        self.lbl_sem_resultado = rotulo("", "secundario")
        self.lbl_sem_resultado.setWordWrap(True)
        self.lbl_sem_resultado.setAlignment(Qt.AlignCenter)
        self.lbl_sem_resultado.setVisible(False)
        vl.addWidget(self.lbl_sem_resultado)
        self.btn_planilha_geral = QPushButton("  Exportar planilha geral")
        self.btn_planilha_geral.setIcon(icone("planilha", C["texto2"], 16))
        self.btn_planilha_geral.setToolTip("Todos os relatórios numa planilha, uma linha por amostra")
        self.btn_planilha_geral.setCursor(Qt.PointingHandCursor)
        self.btn_planilha_geral.clicked.connect(self._exportar_planilha_geral)
        vl.addWidget(self.btn_planilha_geral)
        h.addWidget(lista_cartao)

        self.pilha_relatorio = QStackedWidget()
        vazio = cartao()
        vv = QVBoxLayout(vazio)
        vv.setAlignment(Qt.AlignCenter)
        vv.setSpacing(8)
        vv.addWidget(icone_label("relatorio", C["borda_forte"], 48), 0, Qt.AlignCenter)
        self.lbl_vazio_titulo = rotulo("Nenhum relatório ainda", "tituloCartao")
        vv.addWidget(self.lbl_vazio_titulo, 0, Qt.AlignCenter)
        self.lbl_vazio_texto = rotulo("Envie uma pasta de fotos para a IA analisar.", "secundario")
        vv.addWidget(self.lbl_vazio_texto, 0, Qt.AlignCenter)
        self.btn_vazio = QPushButton("Fazer uma análise")
        self.btn_vazio.setObjectName("link")
        self.btn_vazio.setCursor(Qt.PointingHandCursor)
        self.btn_vazio.clicked.connect(lambda: self.busca.clear() if self.busca.text() else self._ir_para(0))
        vv.addWidget(self.btn_vazio, 0, Qt.AlignCenter)
        self.pilha_relatorio.addWidget(vazio)
        # Em telas baixas (notebooks), o detalhe rola em vez de espremer os cartões uns sobre os outros.
        rolagem = QScrollArea()
        rolagem.setWidgetResizable(True)
        rolagem.setFrameShape(QFrame.NoFrame)
        rolagem.setStyleSheet("QScrollArea { background: transparent; }")
        rolagem.setWidget(self._detalhe_relatorio())
        self.pilha_relatorio.addWidget(rolagem)
        h.addWidget(self.pilha_relatorio, 1)
        v.addLayout(h, 1)
        return p

    def _detalhe_relatorio(self):
        c = cartao()
        v = QVBoxLayout(c)
        v.setContentsMargins(24, 20, 24, 20)
        v.setSpacing(16)

        self.lbl_sucesso = rotulo("", "sucesso")
        self.lbl_sucesso.setVisible(False)
        v.addWidget(self.lbl_sucesso)

        topo = QHBoxLayout()
        col = QVBoxLayout()
        col.setSpacing(2)
        self.lbl_rel_titulo = rotulo("", "tituloPagina")
        self.lbl_rel_titulo.setStyleSheet("font-size: 20px;")
        self.lbl_rel_titulo.setWordWrap(True)
        self.lbl_rel_meta = rotulo("", "secundario")
        self.lbl_rel_meta.setWordWrap(True)
        self.lbl_rel_obs = rotulo("", "secundario")
        self.lbl_rel_obs.setWordWrap(True)
        col.addWidget(self.lbl_rel_titulo)
        col.addWidget(self.lbl_rel_meta)
        col.addWidget(self.lbl_rel_obs)
        topo.addLayout(col, 1)
        v.addLayout(topo)
        topo = QHBoxLayout()
        topo.setSpacing(8)
        acoes = [("Laudo PDF", "relatorio", self._gerar_laudo, "Gera o laudo desta amostra para imprimir ou anexar"),
                 ("Planilha", "planilha", lambda: self._abrir_do_relatorio("relatorio.csv"), "Abre a planilha deste envio"),
                 ("Pasta", "pasta", lambda: self._abrir_do_relatorio(""), "Abre a pasta com as imagens deste envio")]
        for texto, ic, acao, dica in acoes:
            b = QPushButton(f"  {texto}")
            b.setIcon(icone(ic, C["texto2"], 16))
            b.setToolTip(dica)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(acao)
            topo.addWidget(b)
        topo.addStretch()
        excluir = QPushButton("  Excluir")
        excluir.setIcon(icone("lixeira", C["erro"], 16))
        excluir.setObjectName("perigo")
        excluir.setToolTip("Apaga este relatório (as fotos originais não são afetadas)")
        excluir.setCursor(Qt.PointingHandCursor)
        excluir.clicked.connect(self._excluir_relatorio)
        topo.addWidget(excluir)
        v.addLayout(topo)

        numeros = QHBoxLayout()
        numeros.setSpacing(12)
        destaque = cartao("destaque")
        destaque.setMinimumHeight(168)
        vd = QVBoxLayout(destaque)
        vd.setContentsMargins(20, 16, 20, 16)
        vd.setSpacing(2)
        colunas = QHBoxLayout()
        colunas.setSpacing(28)
        for titulo, atributo in (("NEMATOIDES", "lbl_destaque"), ("OVOS", "lbl_destaque_ovos")):
            col = QVBoxLayout()
            col.setSpacing(0)
            col.addWidget(rotulo(titulo, "destaqueRotulo"))
            numero = rotulo("-", "destaqueNumero")
            numero.setMinimumHeight(56)
            col.addWidget(numero)
            setattr(self, atributo, numero)
            colunas.addLayout(col)
        colunas.addStretch()
        vd.addLayout(colunas)
        self.lbl_destaque_rotulo = rotulo("no quadrante, sem repetições", "terciario")
        vd.addWidget(self.lbl_destaque_rotulo)
        numeros.addWidget(destaque, 3)
        grade = QGridLayout()
        grade.setSpacing(12)
        self.minis = {}
        for i, (chave, nome) in enumerate([
            ("encaixe", "fotos encaixadas no quadrante"),
            ("repetidos", "repetições removidas"),
            ("videos", "nematoides nos vídeos"),
            ("erros", "arquivos com erro"),
        ]):
            m = cartao("mini")
            m.setMinimumHeight(78)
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

        conferencia = cartao("conferencia")
        vcf = QVBoxLayout(conferencia)
        vcf.setContentsMargins(16, 12, 12, 12)
        vcf.setSpacing(8)
        topo_c = QHBoxLayout()
        topo_c.addWidget(rotulo("Conferência do técnico", "tituloCartao"))
        self.lbl_conf_status = rotulo("", "terciario")
        topo_c.addWidget(self.lbl_conf_status, 1)
        vcf.addLayout(topo_c)
        hc = QHBoxLayout()
        hc.setSpacing(10)
        vcf.addLayout(hc)
        lbl = rotulo("Nematoides conferidos", "campo")
        hc.addWidget(lbl)
        self.spin_conf = QSpinBox()
        self.spin_conf.setRange(0, 1_000_000)
        self.spin_conf.setAccessibleName("Contagem conferida pelo técnico")
        self.spin_conf.setFixedWidth(110)
        lbl.setBuddy(self.spin_conf)
        hc.addWidget(self.spin_conf)
        self.ed_conf_obs = QLineEdit()
        self.ed_conf_obs.setPlaceholderText("Observação (opcional)")
        self.ed_conf_obs.setAccessibleName("Observação da conferência")
        hc.addWidget(self.ed_conf_obs, 1)
        self.btn_conf = QPushButton("Salvar conferência")
        self.btn_conf.setCursor(Qt.PointingHandCursor)
        self.btn_conf.clicked.connect(self._salvar_conferencia)
        hc.addWidget(self.btn_conf)
        v.addWidget(conferencia)

        self.caixa_aviso = QFrame()
        self.caixa_aviso.setObjectName("avisoCaixa")
        ha = QHBoxLayout(self.caixa_aviso)
        ha.setContentsMargins(12, 8, 8, 8)
        self.lbl_aviso = rotulo("", "avisoTexto")
        self.lbl_aviso.setWordWrap(True)
        ha.addWidget(self.lbl_aviso, 1)
        self.btn_reenviar = QPushButton("Enviar a pasta de novo")
        self.btn_reenviar.setCursor(Qt.PointingHandCursor)
        self.btn_reenviar.clicked.connect(self._reenviar)
        ha.addWidget(self.btn_reenviar, 0, Qt.AlignVCenter)
        v.addWidget(self.caixa_aviso)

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
        if self.pasta != pasta or not self.ed_amostra.text().strip():
            self.ed_amostra.setText(pasta.name)
        self.pasta = pasta
        self.config.setValue("pasta", str(pasta))
        fotos, videos = listar_midias(pasta)
        self.lbl_nome_pasta.setText(pasta.name)
        largura = 290
        self.lbl_caminho.setText(self.lbl_caminho.fontMetrics().elidedText(str(pasta.parent), Qt.ElideMiddle, largura))
        self.lbl_caminho.setToolTip(str(pasta))
        limpar_layout(self.chips)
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
        antigo = self.miniaturas
        self.miniaturas = None
        if antigo is None:
            return
        try:
            antigo.pronta.disconnect()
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

    def _enviar(self):
        if not self.servidor_ok:
            QMessageBox.warning(self, "Servidor indisponível",
                                f"{self.lbl_servidor.text()}. {self.lbl_servidor_det.text()}\n\n"
                                "Use 'Configurar servidor' na barra lateral para conferir o endereço e a chave.")
            return
        self.itens_envio = []
        self._inicio_envio = time.monotonic()
        self._feitos, self._total = 0, 0
        self.envio = EnvioLote(self.pasta, self.ed_amostra.text(), self.ed_obs.text())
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
        self.lbl_tempo.setText("")
        self.timer_tempo.start(1000)
        self.envio.start()
        self._atualizar_botao()

    @staticmethod
    def _mmss(segundos):
        segundos = int(segundos)
        return f"{segundos // 60}:{segundos % 60:02d}"

    def _atualizar_tempo(self):
        decorrido = time.monotonic() - self._inicio_envio
        texto = f"{self._mmss(decorrido)} decorridos"
        if 0 < self._feitos < self._total:
            restante = decorrido / self._feitos * (self._total - self._feitos)
            if restante >= 1:
                texto += f"  ·  cerca de {self._mmss(restante)} restantes"
        self.lbl_tempo.setText(texto)

    def _cancelar(self):
        if self.envio:
            self.envio.cancelar()
            self.btn_parar.setEnabled(False)
            self.btn_parar.setText("Parando após o arquivo atual...")

    def _progresso(self, feitos, total, texto):
        self.barra.setRange(0, total)
        self.barra.setValue(feitos)
        self._feitos, self._total = feitos, total
        self._atualizar_tempo()
        if texto == "Concluído":
            self.etapas.definir(3)
        elif texto.startswith("Montando") or self._quadrante_iniciado:
            self._quadrante_iniciado = True
            self.etapas.definir(1, texto)
        else:
            self.etapas.definir(0, texto)

    def _item_enviado(self, e):
        self.itens_envio.append(e)
        imagem = self.envio.destino / e["imagem"] if e.get("imagem") else None
        nem, ovos = separar_contagem(e.get("contagem_por_classe"))
        self.lbl_direita.setText(e["arquivo"])
        self.lbl_direita_det.setText(
            f"{nem} nematoide{'' if nem == 1 else 's'} · {ovos} ovo{'' if ovos == 1 else 's'}" if e["status"] == "ok"
            else SITUACAO.get(e["status"], e["status"])
        )
        self.vis_envio.mostrar(imagem, e.get("mensagem") or "Sem imagem marcada.")

    def _envio_concluido(self, caminho):
        rel = json.loads(Path(caminho).read_text(encoding="utf-8"))
        self.busca.clear()
        self._carregar_relatorios(selecionar=rel["lote"])
        self._ir_para(1)
        duracao = self._mmss(time.monotonic() - self._inicio_envio)
        q = rel.get("quadrante") or {}
        if not rel.get("aviso"):
            nem, ovos = separar_contagem(q.get("contagem_por_classe"))
            resumo = (f"{nem} nematoides e {ovos} ovos no quadrante" if q
                      else f"{sum(1 for e in rel['itens'] if e['status'] == 'ok')} arquivo(s) analisado(s)")
            self.lbl_sucesso.setText(f"Análise concluída em {duracao}: {resumo}.")
            self.lbl_sucesso.setVisible(True)

    def _fim_envio(self):
        self.timer_tempo.stop()
        self.envio = None
        self.cartao_progresso.setVisible(False)
        self.btn_parar.setText("Parar")
        if self.pasta:
            self._definir_pasta(self.pasta)
        self._atualizar_botao()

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
        self.btn_planilha_geral.setEnabled(bool(self.relatorios))
        self._preencher_lista(selecionar)

    def _preencher_lista(self, selecionar=None):
        termo = self.busca.text().strip().lower()
        if selecionar is None and self.relatorio_atual:
            selecionar = self.relatorio_atual["lote"]
        self.visiveis = [
            r for r in self.relatorios
            if not termo or termo in " ".join([r.get("amostra", ""), r["pasta_origem"], r.get("observacoes", "")]).lower()
        ]
        self.lista.blockSignals(True)
        self.lista.clear()
        alvo = 0
        for i, r in enumerate(self.visiveis):
            item = QListWidgetItem()
            item.setSizeHint(QSize(0, 62))
            self.lista.addItem(item)
            self.lista.setItemWidget(item, ItemRelatorio(r))
            if r["lote"] == selecionar:
                alvo = i
        self.lista.blockSignals(False)
        sem_resultado = bool(self.relatorios) and not self.visiveis
        self.lista.setVisible(not sem_resultado)
        self.lbl_sem_resultado.setVisible(sem_resultado)
        self.lbl_sem_resultado.setText(f"Nenhum relatório com \"{self.busca.text().strip()}\".\n"
                                       "Busque por outra parte do nome da amostra ou da pasta.")
        self.pilha_relatorio.setCurrentIndex(1 if self.visiveis else 0)
        if sem_resultado:
            self.lbl_vazio_titulo.setText("Nenhum relatório corresponde à busca")
            self.lbl_vazio_texto.setText(f"{len(self.relatorios)} relatório(s) salvos, nenhum com esse termo.")
            self.btn_vazio.setText("Limpar busca")
        else:
            self.lbl_vazio_titulo.setText("Nenhum relatório ainda")
            self.lbl_vazio_texto.setText("Envie uma pasta de fotos para a IA analisar.")
            self.btn_vazio.setText("Fazer uma análise")
        if self.visiveis:
            self.lista.setCurrentRow(alvo)
            self._selecionou_relatorio(alvo)
        else:
            self.relatorio_atual = None

    def _selecionou_relatorio(self, linha):
        if not (0 <= linha < len(self.visiveis)):
            return
        anterior = self.relatorio_atual
        r = self.relatorio_atual = self.visiveis[linha]
        if anterior is not None and anterior["lote"] != r["lote"]:
            self.lbl_sucesso.setVisible(False)
        q = r.get("quadrante") or {}
        itens = r["itens"]
        fotos = [e for e in itens if e["tipo"] == "foto"]
        videos = [e for e in itens if e["tipo"] == "video"]
        erros = [e for e in itens if e["status"] != "ok"]

        self.lbl_rel_titulo.setText(r.get("amostra") or Path(r["pasta_origem"]).name)
        meta = [f"Pasta {Path(r['pasta_origem']).name}",
                datetime.fromisoformat(r["criado_em"]).strftime("%d/%m/%Y às %H:%M"),
                f"{len(fotos)} foto{'s' if len(fotos) != 1 else ''}"]
        if videos:
            meta.append(f"{len(videos)} vídeo{'s' if len(videos) != 1 else ''}")
        if r.get("confianca_minima") is not None:
            meta.append(f"confiança mínima {r['confianca_minima']:.2f}".replace(".", ","))
        self.lbl_rel_meta.setText("  ·  ".join(meta))
        self.lbl_rel_obs.setText(f"Observações: {r['observacoes']}" if r.get("observacoes") else "")
        self.lbl_rel_obs.setVisible(bool(r.get("observacoes")))

        nv = [separar_contagem(e.get("contagem_por_classe")) for e in videos if e["status"] == "ok"]
        nem_videos, ovos_videos = sum(a for a, _ in nv), sum(b for _, b in nv)
        if q:
            nem, ovos = separar_contagem(q.get("contagem_por_classe"))
            self.lbl_destaque_rotulo.setText("no quadrante, sem repetições entre fotos vizinhas")
        elif videos:
            nem, ovos = nem_videos, ovos_videos
            self.lbl_destaque_rotulo.setText("nos vídeos, cada indivíduo rastreado conta uma vez")
        else:
            nem = ovos = "-"
            self.lbl_destaque_rotulo.setText("sem quadrante montado")
        self.lbl_destaque.setText(str(nem))
        self.lbl_destaque_ovos.setText(str(ovos))

        self.minis["encaixe"].setText(f"{q['fotos_encaixadas']}/{q['fotos_total']}" if q else "-")
        self.minis["repetidos"].setText(str(q.get("repetidas_removidas", "-")) if q else "-")
        self.minis["videos"].setText(str(nem_videos) if videos else "-")
        self.minis["erros"].setText(str(len(erros)))
        self.minis["erros"].setStyleSheet(f"color: {C['erro']};" if erros else "")

        avisos = []
        if r.get("aviso"):
            avisos.append(r["aviso"])
        if q.get("fotos_fora_do_quadrante"):
            avisos.append("Sem sobreposição com as outras (aparecem separadas, embaixo do quadrante): "
                          + ", ".join(q["fotos_fora_do_quadrante"]))
        self.lbl_aviso.setText("\n".join(avisos))
        self.caixa_aviso.setVisible(bool(avisos))
        interrompido = any(e["status"] in ("rede", "configuracao") for e in itens) or \
            (r.get("aviso") or "").startswith("Envio cancelado")
        self.btn_reenviar.setVisible(interrompido)

        conf = r.get("conferencia")
        ia = separar_contagem(q.get("contagem_por_classe"))[0] if q else (nem_videos if videos else None)
        if conf:
            em = datetime.fromisoformat(conf["em"]).strftime("%d/%m às %H:%M")
            dif = f", diferença {conf['contagem'] - ia:+d} em relação à IA" if ia is not None else ""
            self.lbl_conf_status.setText(f"Conferida em {em}: {conf['contagem']} nematoides{dif}.")
            self.spin_conf.setValue(conf["contagem"])
            self.ed_conf_obs.setText(conf.get("observacao", ""))
            self.btn_conf.setText("Atualizar conferência")
        else:
            self.lbl_conf_status.setText("Ainda não conferida. Registre a contagem feita no microscópio.")
            self.spin_conf.setValue(ia or 0)
            self.ed_conf_obs.clear()
            self.btn_conf.setText("Salvar conferência")

        self.vis_quadrante.mostrar(r["_pasta"] / q["imagem_local"] if q.get("imagem_local") else None,
                                   "Este envio não tem quadrante montado.")
        self.tira.blockSignals(True)
        self.tira.clear()
        for e in itens:
            caminho = r["_pasta"] / e["imagem"] if e.get("imagem") else None
            pix = QPixmap(str(caminho)).scaled(224, 160, Qt.KeepAspectRatio, Qt.SmoothTransformation) \
                if caminho and caminho.exists() else icone("imagem", C["borda_forte"], 40).pixmap(40, 40)
            n, o = separar_contagem(e.get("contagem_por_classe"))
            contagem = f"{n} nem. · {o} ovos" if e["status"] == "ok" else "-"
            legenda = f"{e['arquivo'][:14]}{'…' if len(e['arquivo']) > 14 else ''} · {contagem}"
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

    def _documentos(self):
        return Path(QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation) or Path.home())

    @staticmethod
    def _nome_arquivo(texto):
        return "".join(c if c.isalnum() or c in " -_." else "_" for c in texto).strip()[:60] or "amostra"

    def _gerar_laudo(self):
        r = self.relatorio_atual
        if not r:
            return
        amostra = r.get("amostra") or Path(r["pasta_origem"]).name
        sugestao = self._documentos() / f"Laudo {self._nome_arquivo(amostra)} {r['criado_em'][:10]}.pdf"
        destino, _ = QFileDialog.getSaveFileName(self, "Salvar laudo", str(sugestao), "PDF (*.pdf)")
        if not destino:
            return
        try:
            gerar_laudo_pdf({k: v for k, v in r.items() if not k.startswith("_")}, r["_pasta"], Path(destino))
        except Exception as erro:
            QMessageBox.warning(self, "Laudo não gerado", f"Não foi possível gerar o laudo: {erro}")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(destino))

    def _exportar_planilha_geral(self):
        if not self.relatorios:
            return
        sugestao = self._documentos() / f"Relatórios nematoides {datetime.now():%Y-%m-%d}.csv"
        destino, _ = QFileDialog.getSaveFileName(self, "Exportar planilha geral", str(sugestao), "Planilha CSV (*.csv)")
        if not destino:
            return
        try:
            exportar_planilha_geral(self.relatorios, Path(destino))
        except OSError as erro:
            QMessageBox.warning(self, "Planilha não exportada",
                                f"Não foi possível salvar (o arquivo está aberto no Excel?): {erro}")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(destino))

    def _salvar_conferencia(self):
        r = self.relatorio_atual
        if not r:
            return
        try:
            salvar_conferencia(r["_pasta"], self.spin_conf.value(), self.ed_conf_obs.text())
        except OSError as erro:
            QMessageBox.warning(self, "Conferência não salva",
                                f"Não foi possível salvar (a planilha do relatório está aberta?): {erro}")
            return
        self._carregar_relatorios(selecionar=r["lote"])

    def _excluir_relatorio(self):
        r = self.relatorio_atual
        if not r:
            return
        amostra = r.get("amostra") or Path(r["pasta_origem"]).name
        caixa = QMessageBox(self)
        caixa.setIcon(QMessageBox.Warning)
        caixa.setWindowTitle("Excluir relatório")
        caixa.setText(f"Excluir o relatório da amostra \"{amostra}\"?")
        caixa.setInformativeText("O quadrante, as fotos marcadas, a planilha e a conferência deste envio serão "
                                 "apagados e não dá para desfazer. As fotos originais da pasta não são afetadas.")
        excluir = caixa.addButton("Excluir relatório", QMessageBox.DestructiveRole)
        caixa.addButton("Manter", QMessageBox.RejectRole)
        caixa.exec()
        if caixa.clickedButton() is not excluir:
            return
        try:
            excluir_relatorio(r["_pasta"])
        except (OSError, ValueError) as erro:
            QMessageBox.warning(self, "Relatório não excluído", str(erro))
            return
        self.relatorio_atual = None
        self._carregar_relatorios()

    def _reenviar(self):
        r = self.relatorio_atual
        if not r:
            return
        pasta = Path(r["pasta_origem"])
        if not pasta.is_dir():
            QMessageBox.information(self, "Pasta não encontrada",
                                    f"A pasta {pasta} não existe mais neste computador.")
            return
        self._definir_pasta(pasta)
        self.ed_amostra.setText(r.get("amostra") or pasta.name)
        self.ed_obs.setText(r.get("observacoes", ""))
        self._ir_para(0)

    def _abrir_do_relatorio(self, nome):
        if not self.relatorio_atual:
            return
        alvo = self.relatorio_atual["_pasta"] / nome if nome else self.relatorio_atual["_pasta"]
        if alvo.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(alvo)))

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
            os._exit(0)
        self._aposentar_carregador()
        for carregador in list(self._carregadores_antigos):
            carregador.wait(10000)
        sys.stdout, sys.stderr = sys.__stdout__, sys.__stderr__
        e.accept()


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    try:
        app.styleHints().setColorScheme(Qt.ColorScheme.Light)
    except AttributeError:
        pass
    fonte = QFont()
    fonte.setFamilies(["Segoe UI", "SF Pro Text", "Helvetica Neue", "Arial"])
    app.setFont(fonte)
    app.setStyleSheet(ESTILO)
    janela = JanelaLaboratorio()
    janela.show()
    if os.getenv("CONTADOR_SAIR_APOS_ABRIR"):
        # Usado no build: confere que o executável abre a janela e fecha sem erro.
        QTimer.singleShot(3000, janela.close)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
