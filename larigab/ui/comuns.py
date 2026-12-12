"""Peças reutilizadas pelas telas."""
import logging
import os
import subprocess
from collections import deque
from pathlib import Path

from PySide6.QtCore import (QAbstractTableModel, QItemSelection, QItemSelectionModel, QModelIndex, QObject, QRect, QRectF, QRunnable, QSize, Qt, QThreadPool,
                            QTimer, QUrl, Signal)
from PySide6.QtGui import QColor, QDesktopServices, QFontMetrics, QPainter, QPainterPath, QPixmap, QPixmapCache
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QComboBox, QFrame, QHBoxLayout, QHeaderView, QLabel,
                               QLineEdit, QMessageBox, QProgressBar, QPushButton, QSizePolicy, QStyle, QStyledItemDelegate,
                               QTableView, QVBoxLayout, QWidget)

from . import tema

ID = Qt.ItemDataRole.UserRole
LINHA = Qt.ItemDataRole.UserRole + 1


# ------------------------------------------------------------------ segundo plano
class _Sinais(QObject):
    pronto = Signal(object)
    falhou = Signal(str)
    passo = Signal(int, int, str)


class _Tarefa(QRunnable):
    def __init__(self, f):
        super().__init__()
        self.f, self.s = f, _Sinais()
        self.setAutoDelete(False)

    def run(self):
        try:
            r = self.f(self.s.passo.emit)
        except Exception as e:
            logging.getLogger("larigab").exception("Falha em segundo plano")
            self.s.falhou.emit(str(e) or type(e).__name__)
        else:
            self.s.pronto.emit(r)


_vivas = deque(maxlen=64)       # segura as referências até os sinais serem entregues


def em_fundo(funcao, pronto=None, falhou=None, passo=None):
    """Executa funcao(passo) fora da interface. pronto, falhou e passo precisam ser métodos de um QWidget,
    para o Qt entregá-los na thread da interface."""
    t = _Tarefa(funcao)
    _vivas.append(t)
    for sinal, alvo in ((t.s.pronto, pronto), (t.s.falhou, falhou), (t.s.passo, passo)):
        if alvo:
            sinal.connect(alvo, Qt.ConnectionType.QueuedConnection)
    QThreadPool.globalInstance().start(t)


# ------------------------------------------------------------------ peças simples
def rotulo(texto="", nome="", quebra=False):
    r = QLabel(texto)
    r.setTextFormat(Qt.TextFormat.PlainText)
    if nome:
        r.setObjectName(nome)
    r.setWordWrap(quebra)
    return r


def botao(texto, acao=None, icone="", nome="", dica=""):
    b = QPushButton(f" {texto}" if icone and texto else texto)
    if nome:
        b.setObjectName(nome)
    if icone:
        b.setIcon(tema.icone(icone, "#1A1608" if nome == "principal" else tema.ERRO if nome == "perigo" else tema.TEXTO))
    if acao:
        b.clicked.connect(lambda *_: acao())
    if dica:
        b.setToolTip(dica)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


def linha(*itens, espaco=8, margem=0):
    """Layout horizontal; None vira espaço elástico."""
    h = QHBoxLayout()
    h.setSpacing(espaco)
    h.setContentsMargins(margem, margem, margem, margem)
    for i in itens:
        if i is None:
            h.addStretch(1)
        elif isinstance(i, QWidget):
            h.addWidget(i)
        else:
            h.addLayout(i)
    return h


def coluna(*itens, espaco=8, margem=0):
    v = QVBoxLayout()
    v.setSpacing(espaco)
    v.setContentsMargins(margem, margem, margem, margem)
    for i in itens:
        if i is None:
            v.addStretch(1)
        elif isinstance(i, QWidget):
            v.addWidget(i)
        else:
            v.addLayout(i)
    return v


def cartao(*itens, margem=16, espaco=10):
    f = QFrame()
    f.setObjectName("cartao")
    f.setLayout(coluna(*itens, margem=margem, espaco=espaco))
    return f


def campo(texto, widget):
    return coluna(rotulo(texto, "campo"), widget, espaco=4)


def caixa(opcoes, atual=None, acao=None, largura=0):
    """Combo com [(valor, texto)]."""
    c = QComboBox()
    c.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    c.setMinimumContentsLength(8)
    encher(c, opcoes, atual)
    if largura:
        c.setMinimumWidth(largura)
    if acao:
        c.currentIndexChanged.connect(lambda *_: acao())
    c.wheelEvent = lambda e: e.ignore()             # rolar a página não pode trocar a opção
    return c


def encher(combo, opcoes, atual=None):
    combo.blockSignals(True)
    combo.clear()
    for v, t in opcoes:
        combo.addItem(t, v)
    marcar(combo, atual)
    combo.blockSignals(False)


def marcar(combo, valor):
    for i in range(combo.count()):
        if combo.itemData(i) == valor:
            combo.setCurrentIndex(i)
            return True
    if combo.count():
        combo.setCurrentIndex(0)
    return False


def busca(dica, acao):
    e = QLineEdit()
    e.setPlaceholderText(dica)
    e.setClearButtonEnabled(True)
    e.addAction(tema.icone("busca", tema.APAGADO), QLineEdit.ActionPosition.LeadingPosition)
    t = QTimer(e, singleShot=True, interval=250)
    t.timeout.connect(acao)
    e.textChanged.connect(lambda *_: t.start())
    e.setMinimumWidth(220)
    return e


# ------------------------------------------------------------------ mensagens
def erro(pai, texto):
    m = QMessageBox(QMessageBox.Icon.Warning, "Não foi possível concluir", texto, QMessageBox.StandardButton.Ok, pai)
    m.setTextFormat(Qt.TextFormat.PlainText)
    m.exec()


def confirmar(pai, titulo, texto, sim, perigo=False):
    m = QMessageBox(QMessageBox.Icon.Question, titulo, texto, QMessageBox.StandardButton.NoButton, pai)
    m.setTextFormat(Qt.TextFormat.PlainText)
    b = m.addButton(sim, QMessageBox.ButtonRole.AcceptRole)
    b.setObjectName("perigo" if perigo else "principal")
    v = m.addButton("Voltar", QMessageBox.ButtonRole.RejectRole)
    m.setDefaultButton(v if perigo else b)
    m.exec()
    return m.clickedButton() is b


def tentar(pai, f, *a, **k):
    """Roda uma ação do usuário mostrando o erro de forma legível. Devolve (ok, resultado)."""
    QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
    try:
        r = f(*a, **k)
    except (OSError, ValueError, RuntimeError) as e:
        QApplication.restoreOverrideCursor()
        erro(pai, str(e))
        return False, None
    except BaseException:
        QApplication.restoreOverrideCursor()
        raise
    QApplication.restoreOverrideCursor()
    return True, r


def mostrar_erros(pai, erros):
    if erros:
        extra = f"\n… e mais {len(erros) - 12}" if len(erros) > 12 else ""
        erro(pai, "\n".join(dict.fromkeys(erros[:12])) + extra)


def abrir_no_sistema(caminho):
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(caminho)))


def mostrar_na_pasta(caminho):
    if os.name == "nt" and Path(caminho).exists():
        subprocess.Popen(f'explorer /select,"{os.path.normpath(caminho)}"')
    else:
        abrir_no_sistema(Path(caminho).parent)


class Aviso(QFrame):
    """Notificação dentro da janela."""

    def __init__(self, pai):
        super().__init__(pai)
        self.setObjectName("aviso")
        self.txt = rotulo(quebra=True)
        self.setLayout(linha(self.txt, margem=13))
        self.tempo = QTimer(self, singleShot=True)
        self.tempo.timeout.connect(self.hide)
        self.hide()

    def mostrar(self, texto, tipo="ok"):
        cor = {"ok": tema.OK, "erro": tema.ERRO}.get(tipo, tema.ANDANDO)
        self.setStyleSheet(f"#aviso {{ background: {tema.ELEVADO}; border: 1px solid {tema.BORDA}; "
                           f"border-left: 4px solid {cor}; border-radius: 8px; }}")
        self.txt.setText(texto)
        largura = min(420, QFontMetrics(self.font()).horizontalAdvance(texto) + 60)
        self.txt.setFixedWidth(largura - 32)
        self.setFixedSize(largura, self.txt.heightForWidth(largura - 32) + 30)
        self.posicionar()
        self.show()
        self.raise_()
        self.tempo.start(8000 if tipo == "erro" else 4500)

    def posicionar(self):
        p = self.parentWidget().rect()
        self.move(p.right() - self.width() - 22, p.bottom() - self.height() - 22)


class Vazio(QWidget):
    """Tela vazia que explica o próximo passo."""

    def __init__(self, icone, titulo, texto, acao=None):
        super().__init__()
        i = QLabel()
        i.setPixmap(tema.pixmap(icone, tema.APAGADO, 44))
        self.t, self.d = rotulo(titulo, "secao"), rotulo(texto, "subtitulo", True)
        self.d.setMaximumWidth(440)
        self.d.setMinimumWidth(320)
        v = coluna(None, espaco=9)
        for w in (i, self.t, self.d, *([acao] if acao else [])):
            v.addWidget(w, 0, Qt.AlignmentFlag.AlignHCenter)
        self.d.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        v.addStretch(1)
        self.setLayout(v)

    def dizer(self, titulo, texto):
        self.t.setText(titulo)
        self.d.setText(texto)


# ------------------------------------------------------------------ tabela com miniaturas
class Coluna:
    """tipo: texto, mini, estado, pessoa, barra, data, tamanho, duracao, numero"""

    def __init__(self, titulo, chave, largura=110, tipo="texto", estica=False):
        self.titulo, self.chave, self.largura, self.tipo, self.estica = titulo, chave, largura, tipo, estica

    def texto(self, r):
        v = self.chave(r) if callable(self.chave) else r.get(self.chave)
        if self.tipo == "data":
            return tema.quando(v)
        if self.tipo == "tamanho":
            return tema.tamanho(v)
        if self.tipo == "duracao":
            return tema.duracao(v)
        if self.tipo == "estado":
            return tema.ESTADOS.get(v, (v or "", ""))[0]
        return "–" if v in (None, "") else str(v)

    def bruto(self, r):
        return self.chave(r) if callable(self.chave) else r.get(self.chave)


class Modelo(QAbstractTableModel):
    def __init__(self, colunas, parent=None):
        super().__init__(parent)
        self.colunas, self.linhas = colunas, []

    def rowCount(self, p=QModelIndex()):
        return 0 if p.isValid() else len(self.linhas)

    def columnCount(self, p=QModelIndex()):
        return 0 if p.isValid() else len(self.colunas)

    def headerData(self, s, o, papel=Qt.ItemDataRole.DisplayRole):
        if o == Qt.Orientation.Horizontal and papel == Qt.ItemDataRole.DisplayRole:
            return self.colunas[s].titulo

    def data(self, i, papel=Qt.ItemDataRole.DisplayRole):
        if not i.isValid() or i.row() >= len(self.linhas):
            return None
        r, c = self.linhas[i.row()], self.colunas[i.column()]
        if papel == Qt.ItemDataRole.DisplayRole and c.tipo not in ("mini", "barra"):
            return c.texto(r)
        if papel == Qt.ItemDataRole.ToolTipRole:
            return r.get("erro") or (c.texto(r) if c.tipo == "texto" else None)
        if papel == ID:
            return r["id"]
        if papel == LINHA:
            return r

    def trocar(self, linhas):
        """Atualiza no lugar quando os vídeos são os mesmos: mantém seleção e rolagem."""
        if [r["id"] for r in linhas] == [r["id"] for r in self.linhas]:
            self.linhas = linhas
            if linhas:
                self.dataChanged.emit(self.index(0, 0), self.index(len(linhas) - 1, len(self.colunas) - 1))
            return False
        self.beginResetModel()
        self.linhas = linhas
        self.endResetModel()
        return True


def miniatura(caminho, w, h, escala=1.0):
    """Miniatura preenchendo w x h com cantos arredondados (com cache)."""
    chave = f"{caminho}|{w}x{h}|{escala}"
    pm = QPixmap()
    if caminho and QPixmapCache.find(chave, pm):
        return pm
    pm = QPixmap(round(w * escala), round(h * escala))
    pm.setDevicePixelRatio(escala)
    pm.fill(Qt.GlobalColor.transparent)
    img = QPixmap(caminho) if caminho else QPixmap()
    p = QPainter(pm)
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
    forma = QPainterPath()
    forma.addRoundedRect(QRectF(0, 0, w, h), 5, 5)
    p.setClipPath(forma)
    p.fillRect(0, 0, w, h, QColor(tema.ELEVADO))
    if not img.isNull():
        k = max(w / img.width(), h / img.height())
        iw, ih = img.width() * k, img.height() * k
        p.drawPixmap(QRectF((w - iw) / 2, (h - ih) / 2, iw, ih), img, QRectF(img.rect()))
    else:
        p.drawPixmap((w - 18) // 2, (h - 18) // 2, 18, 18, tema.pixmap("editados", tema.APAGADO, 18))
    p.end()
    if not img.isNull():
        QPixmapCache.insert(chave, pm)
    return pm


class Pintor(QStyledItemDelegate):
    def __init__(self, tabela, pessoas):
        super().__init__(tabela)
        self.pessoas = pessoas

    def paint(self, p, op, i):
        c = i.model().colunas[i.column()]
        if c.tipo not in ("mini", "estado", "pessoa", "barra"):
            return super().paint(p, op, i)
        self.initStyleOption(op, i)
        op.text = ""
        op.widget.style().drawControl(QStyle.ControlElement.CE_ItemViewItem, op, p, op.widget)
        r = i.data(LINHA)
        if not r:
            return
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        area = op.rect
        if c.tipo == "mini":
            h = area.height() - 10
            w = round(h * 9 / 16)
            p.drawPixmap(area.x() + (area.width() - w) // 2, area.y() + 5,
                         miniatura(r.get("miniatura") or "", w, h, p.device().devicePixelRatioF()))
        elif c.tipo == "barra":
            fundo = QRectF(area.x() + 8, area.center().y() - 3, area.width() - 58, 7)
            v = max(0.0, min(1.0, r.get("progresso") or 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(tema.ELEVADO))
            p.drawRoundedRect(fundo, 3.5, 3.5)
            if v:
                p.setBrush(QColor(tema.OK if v >= 1 else tema.DESTAQUE))
                p.drawRoundedRect(QRectF(fundo.x(), fundo.y(), max(7, fundo.width() * v), 7), 3.5, 3.5)
            p.setPen(QColor(tema.SUAVE))
            p.drawText(QRect(area.right() - 46, area.y(), 42, area.height()), Qt.AlignmentFlag.AlignCenter, f"{v:.0%}")
        else:
            v = c.bruto(r) or ""
            txt, cor = (v or "Sem pessoa", tema.cor_pessoa(v, self.pessoas())) if c.tipo == "pessoa" \
                else tema.ESTADOS.get(v, (v, tema.SUAVE))
            y = area.center().y() + 1
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(cor))
            p.drawEllipse(QRectF(area.x() + 8, y - 4, 8, 8))
            p.setPen(QColor(tema.TEXTO if v else tema.APAGADO))
            p.drawText(area.adjusted(23, 0, -2, 0), Qt.AlignmentFlag.AlignVCenter,
                       p.fontMetrics().elidedText(txt, Qt.TextElideMode.ElideRight, area.width() - 25))
        p.restore()

    def sizeHint(self, op, i):
        return QSize(20, 20)


class Tabela(QTableView):
    apagar = Signal()
    ativado = Signal(dict)

    def __init__(self, colunas, pessoas=lambda: [], altura=40, varias=True):
        super().__init__()
        self.m = Modelo(colunas, self)
        self.setModel(self.m)
        self.setItemDelegate(Pintor(self, pessoas))
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection if varias
                              else QAbstractItemView.SelectionMode.SingleSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setShowGrid(False)
        self.setWordWrap(False)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setTabKeyNavigation(False)
        self.verticalHeader().hide()
        self.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.verticalHeader().setDefaultSectionSize(altura)
        h = self.horizontalHeader()
        h.setHighlightSections(False)
        h.setMinimumSectionSize(40)
        h.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        for n, c in enumerate(colunas):
            if c.estica:
                h.setSectionResizeMode(n, QHeaderView.ResizeMode.Stretch)
            else:
                self.setColumnWidth(n, c.largura)
        self.doubleClicked.connect(lambda i: self.ativado.emit(i.data(LINHA)))
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)

    def trocar(self, linhas):
        marcados, y = set(self.ids()), self.verticalScrollBar().value()
        if self.m.trocar(linhas) and marcados:
            self.marcar(marcados)
            self.verticalScrollBar().setValue(y)

    def marcar(self, ids):
        s = self.selectionModel()
        ultimo = self.m.columnCount() - 1
        sel = QItemSelection()
        for n, r in enumerate(self.m.linhas):
            if r["id"] in ids:
                sel.select(self.m.index(n, 0), self.m.index(n, ultimo))
        s.select(sel, QItemSelectionModel.SelectionFlag.ClearAndSelect)

    def escolhidos(self):
        return [self.m.linhas[i.row()] for i in sorted(self.selectionModel().selectedRows(), key=lambda i: i.row())
                if i.row() < len(self.m.linhas)]

    def ids(self):
        return [r["id"] for r in self.escolhidos()]

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Delete:
            self.apagar.emit()
        elif e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.escolhidos():
            self.ativado.emit(self.escolhidos()[0])
        else:
            super().keyPressEvent(e)


def barra_progresso():
    b = QProgressBar()
    b.setRange(0, 1000)
    b.setTextVisible(False)
    return b


class Pagina(QWidget):
    """Base das telas: título, ações à direita e conteúdo. atualizar() é chamada quando algo muda."""

    def __init__(self, janela, titulo, subtitulo=""):
        super().__init__()
        self.setObjectName("pagina")
        self.janela, self.n = janela, janela.n
        self.acoes = linha()
        self.sub = rotulo(subtitulo, "subtitulo")
        self.sub.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.corpo = coluna(linha(coluna(rotulo(titulo, "titulo"), self.sub, espaco=2), self.acoes, espaco=20), espaco=14)
        self.corpo.itemAt(0).layout().setStretch(0, 1)
        self.corpo.setContentsMargins(26, 20, 26, 20)
        self.setLayout(self.corpo)

    def pessoas(self):
        return self.n.config["pessoas"]

    def atualizar(self):
        pass

    def ao_sair(self):
        pass
