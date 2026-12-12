"""Cores, estilo e formatações usadas por todas as telas."""
import datetime

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from ..caminhos import recursos

FUNDO, PAINEL, ELEVADO, BORDA = "#15171C", "#1D2027", "#272B34", "#333844"
TEXTO, SUAVE, APAGADO = "#ECEEF2", "#A3AAB8", "#6E7686"
DESTAQUE = "#FFC83D"                           # o raio da Oferta Relâmpago
OK, ERRO, ANDANDO = "#4CC38A", "#F2655C", "#6EA8FE"
PESSOAS = ["#F2789F", "#53B8D8", "#A98BF0", "#8CC265", "#F0A35E"]    # Larissa, Gabriel, extras

ESTADOS = {                                    # texto, cor
    "pendente": ("Pendente", SUAVE), "fila": ("Na fila", ANDANDO), "processando": ("Editando", DESTAQUE),
    "editado": ("Editado", OK), "erro": ("Com erro", ERRO), "concluido": ("Pronto", OK),
    "cancelado": ("Cancelado", APAGADO), "pronto": ("Pronto", ANDANDO), "aprovado": ("Aprovado", OK),
    "postado": ("Postado", "#A98BF0"),
}


def cor_pessoa(nome, pessoas):
    return PESSOAS[pessoas.index(nome) % len(PESSOAS)] if nome in pessoas else APAGADO


def duracao(s):
    if not s:
        return "–"
    s = round(s)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def tamanho(b):
    if not b:
        return "–"
    return f"{b / 1e9:.1f} GB".replace(".", ",") if b >= 1e9 else f"{b / 1e6:.0f} MB"


def quando(iso):
    try:
        d = datetime.datetime.fromisoformat(iso)
    except (TypeError, ValueError):
        return "–"
    dias = (datetime.date.today() - d.date()).days
    return f"hoje {d:%H:%M}" if dias == 0 else f"ontem {d:%H:%M}" if dias == 1 else f"{d:%d/%m/%Y %H:%M}"


def qtd(n, um, varios=None):
    """'1 vídeo', '1.173 vídeos'"""
    return f"{numero(n)} {um if n == 1 else varios or um + 's'}"


def numero(n):
    return f"{n or 0:,}".replace(",", ".")


# Ícones em traço (24x24), coloridos na hora
TRACOS = {
    "painel": '<rect x="3" y="3" width="7" height="9" rx="1.5"/><rect x="14" y="3" width="7" height="5" rx="1.5"/><rect x="14" y="12" width="7" height="9" rx="1.5"/><rect x="3" y="16" width="7" height="5" rx="1.5"/>',
    "originais": '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M7 5v14M17 5v14M3 9.7h4M3 14.3h4M17 9.7h4M17 14.3h4"/>',
    "editados": '<rect x="3" y="4" width="18" height="16" rx="2.5"/><path d="M10 8.7l5.5 3.3-5.5 3.3z"/>',
    "produtos": '<path d="M20.5 7.5L12 3 3.5 7.5v9L12 21l8.5-4.5z"/><path d="M3.5 7.5L12 12l8.5-4.5M12 12v9"/>',
    "modelos": '<path d="M4 6h9M17 6h3M4 12h3M11 12h9M4 18h11M19 18h1"/><circle cx="15" cy="6" r="2"/><circle cx="9" cy="12" r="2"/><circle cx="17" cy="18" r="2"/>',
    "fila": '<path d="M4 6h16M4 12h10M4 18h7"/><path d="M16.5 13.5v7l5-3.5z"/>',
    "distribuicao": '<circle cx="8.5" cy="8" r="3.5"/><path d="M2.5 20c0-3.5 2.6-6 6-6s6 2.5 6 6"/><path d="M15.5 4.8a3.5 3.5 0 010 6.4M17 14.3c2.6.6 4.5 2.8 4.5 5.7"/>',
    "ferramentas": '<circle cx="6" cy="6.5" r="2.8"/><circle cx="6" cy="17.5" r="2.8"/><path d="M8.4 8L20 16.5M8.4 16L20 7.5"/>',
    "historico": '<path d="M3.5 12a8.5 8.5 0 108.5-8.5A9 9 0 005.5 6.3L3.5 8.5"/><path d="M3.5 4v4.5H8M12 7.5V12l3.2 2"/>',
    "config": '<circle cx="12" cy="12" r="3.2"/><path d="M12 2.8v3M12 18.2v3M2.8 12h3M18.2 12h3M5.5 5.5l2.1 2.1M16.4 16.4l2.1 2.1M5.5 18.5l2.1-2.1M16.4 7.6l2.1-2.1"/>',
    "tocar": '<path d="M7 4.5l12 7.5-12 7.5z"/>', "pausar": '<path d="M8 5v14M16 5v14"/>',
    "raio": '<path d="M13 2.5L5 13.5h6l-1 8 8-11h-6z"/>', "mais": '<path d="M12 5v14M5 12h14"/>',
    "fechar": '<path d="M6 6l12 12M18 6L6 18"/>', "busca": '<circle cx="11" cy="11" r="6.5"/><path d="M16 16l4.5 4.5"/>',
    "pasta": '<path d="M3 18V6.5A1.5 1.5 0 014.5 5H9l2 2.5h8.5A1.5 1.5 0 0121 9v9a1.5 1.5 0 01-1.5 1.5h-15A1.5 1.5 0 013 18z"/>',
    "lixeira": '<path d="M4 7h16M9.5 7V4.5h5V7M6 7l1 13h10l1-13M10 11v5.5M14 11v5.5"/>',
    "repetir": '<path d="M20 11.5A8 8 0 105.6 17"/><path d="M20 5v6.5h-6.5"/>',
    "lapis": '<path d="M4 20l1-4.5L16.5 4l3.5 3.5L8.5 19z"/>', "importar": '<path d="M12 3.5v11M7.5 10.5l4.5 4.5 4.5-4.5M4 20h16"/>',
}


def _svg(nome, cor):
    preencher = cor if nome in ("raio", "tocar") else "none"
    return QByteArray(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="{preencher}" stroke="{cor}" '
                      f'stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">{TRACOS[nome]}</svg>'.encode())


def pixmap(nome, cor=TEXTO, lado=20, escala=2):
    pm = QPixmap(lado * escala, lado * escala)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    QSvgRenderer(_svg(nome, cor)).render(p)
    p.end()
    pm.setDevicePixelRatio(escala)
    return pm


def icone(nome, cor=TEXTO, cor_ativo=None):
    i = QIcon(pixmap(nome, cor))
    i.addPixmap(pixmap(nome, APAGADO), QIcon.Mode.Disabled)
    if cor_ativo:
        i.addPixmap(pixmap(nome, cor_ativo), QIcon.Mode.Normal, QIcon.State.On)
    return i


def icone_app():
    pm = QPixmap(256, 256)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(DESTAQUE))
    p.drawRoundedRect(8, 8, 240, 240, 56, 56)
    p.drawPixmap(48, 48, 160, 160, pixmap("raio", "#1A1608", 160, 1))
    p.end()
    return QIcon(pm)


def estilo():
    rec = recursos().as_posix()
    return f"""
* {{ font-family: "Segoe UI"; font-size: 13px; color: {TEXTO}; outline: none; }}
QMainWindow, QDialog, QMessageBox, #pagina {{ background: {FUNDO}; }}
QToolTip {{ background: {ELEVADO}; border: 1px solid {BORDA}; padding: 5px 7px; }}
QLabel {{ background: transparent; }}
#titulo {{ font-size: 23px; font-weight: 600; }}
#subtitulo, #dica {{ color: {SUAVE}; }}
#secao {{ font-size: 15px; font-weight: 600; }}
#campo {{ color: {SUAVE}; font-size: 12px; }}
#erro {{ color: {ERRO}; }}
#valor {{ font-size: 28px; font-weight: 600; }}
#lateral {{ background: {PAINEL}; border-right: 1px solid {BORDA}; }}
#lateral QPushButton {{ text-align: left; padding: 9px 12px; border: none; border-radius: 8px; background: transparent;
  color: {SUAVE}; font-size: 13px; }}
#lateral QPushButton:hover {{ background: {ELEVADO}; color: {TEXTO}; }}
#lateral QPushButton:checked {{ background: {ELEVADO}; color: {TEXTO}; font-weight: 600; }}
#lateral QPushButton:focus {{ border: 1px solid {APAGADO}; padding: 8px 11px; }}
#cartao {{ background: {PAINEL}; border: 1px solid {BORDA}; border-radius: 12px; }}
#clicavel {{ background: {PAINEL}; border: 1px solid {BORDA}; border-radius: 12px; }}
#clicavel:hover {{ border-color: {APAGADO}; background: {ELEVADO}; }}
#faixa {{ background: #332B14; border: 1px solid #5C4B1C; border-radius: 10px; }}
QPushButton, QToolButton {{ background: {ELEVADO}; border: 1px solid {BORDA}; border-radius: 8px; padding: 7px 13px; }}
QPushButton:hover, QToolButton:hover {{ background: #313641; border-color: {APAGADO}; }}
QPushButton:pressed {{ background: {PAINEL}; }}
QPushButton:focus, QToolButton:focus {{ border-color: {DESTAQUE}; }}
QPushButton:disabled {{ color: {APAGADO}; background: {PAINEL}; }}
QPushButton#principal {{ background: {DESTAQUE}; border-color: {DESTAQUE}; color: #1A1608; font-weight: 600; }}
QPushButton#principal:hover {{ background: #FFD562; }}
QPushButton#principal:disabled {{ background: {ELEVADO}; border-color: {BORDA}; color: {APAGADO}; }}
QPushButton#perigo {{ color: {ERRO}; }}
QPushButton#cor {{ padding: 0; }}
QToolButton::menu-indicator {{ image: none; }}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QPlainTextEdit, QFontComboBox {{ background: {FUNDO};
  border: 1px solid {BORDA}; border-radius: 8px; padding: 6px 9px; selection-background-color: {DESTAQUE};
  selection-color: #1A1608; }}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QPlainTextEdit:focus {{ border-color: {DESTAQUE}; }}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled {{ color: {APAGADO}; background: {PAINEL}; }}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox::down-arrow {{ image: url("{rec}/baixo.svg"); width: 11px; height: 11px; }}
QComboBox QAbstractItemView {{ background: {ELEVADO}; border: 1px solid {BORDA}; selection-background-color: {BORDA};
  selection-color: {TEXTO}; padding: 4px; }}
QSpinBox::up-button, QDoubleSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::down-button {{ width: 18px;
  border: none; background: transparent; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image: url("{rec}/cima.svg"); width: 9px; height: 9px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image: url("{rec}/baixo.svg"); width: 9px; height: 9px; }}
QCheckBox::indicator, QListWidget::indicator {{ width: 15px; height: 15px; border: 1px solid {APAGADO}; border-radius: 4px;
  background: {FUNDO}; }}
QCheckBox::indicator:hover {{ border-color: {TEXTO}; }}
QCheckBox::indicator:checked, QListWidget::indicator:checked {{ background: {DESTAQUE}; border-color: {DESTAQUE};
  image: url("{rec}/marcado.svg"); }}
QCheckBox::indicator:disabled {{ border-color: {BORDA}; background: {PAINEL}; }}
QCheckBox:disabled {{ color: {APAGADO}; }}
QCheckBox:focus {{ color: {DESTAQUE}; }}
QCheckBox, QRadioButton {{ spacing: 8px; background: transparent; }}
QTableView {{ background: {PAINEL}; border: 1px solid {BORDA}; border-radius: 12px; gridline-color: transparent;
  selection-background-color: #3A3F4C; selection-color: {TEXTO}; alternate-background-color: {PAINEL}; }}
QTableView::item {{ padding: 4px 8px; border-bottom: 1px solid {ELEVADO}; }}
QTableView::item:selected {{ background: #3A3F4C; }}
QHeaderView {{ background: transparent; }}
QHeaderView::section {{ background: {PAINEL}; color: {SUAVE}; border: none; border-bottom: 1px solid {BORDA};
  padding: 9px 8px; font-size: 12px; text-align: left; }}
QTableCornerButton::section {{ background: {PAINEL}; border: none; }}
QListWidget, QListView {{ background: {PAINEL}; border: 1px solid {BORDA}; border-radius: 12px; padding: 5px; }}
QListWidget::item {{ padding: 8px 9px; border-radius: 7px; }}
QListWidget::item:selected {{ background: #3A3F4C; color: {TEXTO}; }}
QListWidget::item:hover:!selected {{ background: {ELEVADO}; }}
QMenu {{ background: {ELEVADO}; border: 1px solid {BORDA}; border-radius: 8px; padding: 5px; }}
QMenu::item {{ padding: 7px 22px 7px 12px; border-radius: 5px; }}
QMenu::item:selected {{ background: {BORDA}; }}
QMenu::item:disabled {{ color: {APAGADO}; }}
QMenu::separator {{ height: 1px; background: {BORDA}; margin: 5px 8px; }}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 11px; margin: 2px; }}
QScrollBar:horizontal {{ background: transparent; height: 11px; margin: 2px; }}
QScrollBar::handle {{ background: {BORDA}; border-radius: 3px; min-height: 34px; min-width: 34px; }}
QScrollBar::handle:hover {{ background: {APAGADO}; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none; border: none;
  height: 0; width: 0; }}
QProgressBar {{ background: {ELEVADO}; border: none; border-radius: 4px; max-height: 8px; min-height: 8px; }}
QProgressBar::chunk {{ background: {DESTAQUE}; border-radius: 4px; }}
QTabWidget::pane {{ border: none; }}
QTabBar {{ background: transparent; }}
QTabBar::tab {{ background: transparent; color: {SUAVE}; padding: 8px 13px; border-bottom: 2px solid transparent; }}
QTabBar::tab:selected {{ color: {TEXTO}; border-bottom-color: {DESTAQUE}; }}
QTabBar::tab:hover {{ color: {TEXTO}; }}
QSlider::groove:horizontal {{ height: 4px; background: {BORDA}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {DESTAQUE}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {TEXTO}; width: 14px; height: 14px; margin: -5px 0; border-radius: 7px; }}
QSplitter::handle {{ background: transparent; }}
"""
