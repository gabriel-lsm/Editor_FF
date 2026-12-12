"""Desenha o texto sobreposto num PNG transparente (com emoji colorido, que o drawtext do FFmpeg não faz)."""
from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QPainter, QPainterPath, QPen, QTextLayout, QTextOption


def _linhas(texto, fonte, largura):
    """Quebra em linhas que cabem na largura (respeita Enter)."""
    saida = []
    for paragrafo in texto.split("\n"):
        lay = QTextLayout(paragrafo, fonte)
        op = QTextOption()
        op.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        lay.setTextOption(op)
        lay.beginLayout()
        while True:
            ln = lay.createLine()
            if not ln.isValid():
                break
            ln.setLineWidth(largura)
            saida.append(paragrafo[ln.textStart():ln.textStart() + ln.textLength()].strip())
        lay.endLayout()
    return [x for x in saida if x]


def desenhar(config, destino=None):
    """Devolve a QImage (ou None se não há texto). O tamanho acompanha a largura do vídeo."""
    esc = config["largura"] / 1080
    maximo = config["largura"] * 0.88
    linhas = []                     # (texto, fonte, métrica, bloco, largura)
    for bloco in config["blocos"]:
        if not bloco["texto"].strip():
            continue
        f = QFont(config["fonte"])
        f.setPixelSize(max(8, round(bloco["tamanho"] * esc)))
        f.setWeight(QFont.Weight.Bold if config["negrito"] else QFont.Weight.Medium)
        m = QFontMetricsF(f)
        for t in _linhas(bloco["texto"].strip(), f, maximo - bloco["tamanho"] * esc):
            linhas.append((t, f, m, bloco, m.horizontalAdvance(t)))
    if not linhas:
        return None
    caixas, y, larg = [], 0.0, 0.0
    for t, f, m, b, w in linhas:
        padx, pady = b["tamanho"] * esc * 0.42, b["tamanho"] * esc * 0.14
        cw, ch = w + 2 * padx, m.height() + 2 * pady
        caixas.append([y, cw, ch, padx, pady])
        y += ch - 1
        larg = max(larg, cw)
    borda = max(b["contorno"] for *_, b, _ in linhas) * esc + 2
    W, H = int(larg + 2 * borda + 2) // 2 * 2 + 2, int(y + 2 * borda + 2) // 2 * 2 + 2
    img = QImage(W, H, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
    for (t, f, m, b, w), (cy, cw, ch, _, _) in zip(linhas, caixas):
        if b["fundo_ativo"]:
            caminho = QPainterPath()
            r = b["tamanho"] * esc * 0.26
            caminho.addRoundedRect(QRectF((W - cw) / 2, borda + cy, cw, ch), r, r)
            p.fillPath(caminho, QColor(b["fundo"]))
    for (t, f, m, b, w), (cy, cw, ch, px, py) in zip(linhas, caixas):
        x, base = (W - w) / 2, borda + cy + py + m.ascent()
        if b["contorno"]:
            contorno = QPainterPath()
            contorno.addText(x, base, f, t)
            p.strokePath(contorno, QPen(QColor(b["cor_contorno"]), b["contorno"] * 2 * esc, Qt.PenStyle.SolidLine,
                                        Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.setFont(f)
        p.setPen(QColor(b["cor"]))
        p.drawText(round(x), round(base), t)
    p.end()
    if destino and not img.save(str(Path(destino)), "PNG"):
        raise OSError(f"Não consegui gravar a imagem do texto em {destino}")
    return img
