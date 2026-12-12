"""Formulário com todas as configurações de um modelo de edição, mais a prévia."""
import copy
import tempfile
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPixmap
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QDoubleSpinBox, QFileDialog, QFontComboBox, QGridLayout, QLabel,
                               QLineEdit, QPlainTextEdit, QPushButton, QScrollArea, QSizePolicy, QSpinBox, QTabWidget,
                               QWidget)

from .. import modelos, motor
from . import tema
from .comuns import botao, caixa, campo, cartao, coluna, em_fundo, encher, linha, marcar, rotulo


class BotaoCor(QPushButton):
    mudou = Signal()

    def __init__(self, cor="#FFFFFF", pode_vazio=False):
        super().__init__()
        self.setObjectName("cor")
        self.pode_vazio = pode_vazio
        self.setFixedHeight(32)
        self.setMinimumWidth(92)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clicked.connect(self._escolher)
        if pode_vazio:
            self.setToolTip("Clique para escolher. Botão direito: manter a cor do original.")
            self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            self.customContextMenuRequested.connect(lambda *_: (self.por(""), self.mudou.emit()))
        self.por(cor)

    def por(self, cor):
        self.cor = cor
        if cor:
            claro = QColor(cor).lightness() > 140
            self.setText(cor.upper())
            self.setStyleSheet(f"background: {cor}; color: {'#111' if claro else '#fff'}; border: 1px solid {tema.BORDA};")
        else:
            self.setText("manter")
            self.setStyleSheet("")

    def _escolher(self):
        c = QColorDialog.getColor(QColor(self.cor or "#FFFFFF"), self, "Escolher cor")
        if c.isValid():
            self.por(c.name().upper())
            self.mudou.emit()


class Numero(QDoubleSpinBox):
    """Número com vírgula; a roda do mouse não muda o valor sem querer."""

    def __init__(self, mini, maxi, passo=1.0, casas=0, sufixo="", especial=""):
        super().__init__()
        self.setDecimals(casas)
        self.setRange(mini, maxi)
        self.setSingleStep(passo)
        self.setSuffix(sufixo)
        self.setSpecialValueText(especial)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def wheelEvent(self, e):
        e.ignore()

    def valor(self):
        return round(self.value(), self.decimals()) if self.decimals() else int(self.value())


class Editor(QWidget):
    """ler() devolve a configuração; escrever() preenche. abas limita o que aparece."""
    mudou = Signal()
    TODAS = ("Montagem", "Áudio", "Texto", "Imagem", "Exportação", "Variações")

    def __init__(self, nucleo, abas=TODAS):
        super().__init__()
        self.n, self.c, self.w, self._lendo = nucleo, modelos.novo(), {}, False
        self.cartoes = []
        self.abas = QTabWidget()
        self.abas.setDocumentMode(True)
        self.abas.tabBar().setDrawBase(False)
        for nome in abas:
            pagina = QWidget()
            pagina.setLayout({"Montagem": self._montagem, "Áudio": self._audio, "Texto": self._texto,
                              "Imagem": self._imagem, "Exportação": self._exportacao, "Variações": self._variacoes}[nome]())
            pagina.layout().setContentsMargins(2, 14, 10, 10)
            rol = QScrollArea()
            rol.setWidgetResizable(True)
            rol.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            rol.setWidget(pagina)
            self.abas.addTab(rol, nome)
        self.setLayout(coluna(self.abas))
        self.escrever(self.c)

    # ---------------------------------------------------------------- fábrica de campos
    def _ligar(self, chave, w):
        self.w[chave] = w
        sinal = {QCheckBox: "toggled", QLineEdit: "textChanged", QPlainTextEdit: "textChanged", BotaoCor: "mudou",
                 QFontComboBox: "currentFontChanged"}.get(type(w))
        if isinstance(w, (QSpinBox, QDoubleSpinBox)):
            sinal = "valueChanged"
        getattr(w, sinal or "currentIndexChanged").connect(self._mexeu)
        return w

    def num(self, chave, *a, **k):
        return self._ligar(chave, Numero(*a, **k))

    def marca(self, chave, texto):
        return self._ligar(chave, QCheckBox(texto))

    def opc(self, chave, opcoes):
        return self._ligar(chave, caixa(opcoes))

    def txt(self, chave, dica=""):
        e = QLineEdit()
        e.setPlaceholderText(dica)
        return self._ligar(chave, e)

    def _mexeu(self, *_):
        if not self._lendo:
            self._ativar()
            self.mudou.emit()

    @staticmethod
    def _grade(*linhas):
        """Cada item é (rótulo, widget)."""
        g = QGridLayout()
        g.setHorizontalSpacing(12)
        g.setVerticalSpacing(11)
        colunas = max(len(x) for x in linhas)
        for y, itens in enumerate(linhas):
            for x, (t, w) in enumerate(itens):
                g.addLayout(campo(t, w), y, x, 1, colunas if len(itens) == 1 else 1)
        for x in range(colunas):
            g.setColumnStretch(x, 1)
        return g

    # ---------------------------------------------------------------- abas
    def _montagem(self):
        self.dica_montagem = rotulo("", "dica", True)
        return coluna(self._grade(
            [("Duração final", self.num("duracao", 0, 180, 0.5, 2, " s", "Igual ao áudio")),
             ("Vídeos-base por original", self.num("bases", 0, 200, especial="O máximo possível"))],
            [("Dividir por", self.opc("dividir_por", [("quantidade", "Quantidade de trechos"), ("duracao", "Duração do trecho")])),
             ("Ordem dos trechos", self.opc("ordem", [("intercalada", "Intercalada (padrão)"), ("sequencial", "Sequencial"),
                                                       ("invertida", "Invertida"), ("aleatoria", "Aleatória")]))],
            [("Quantidade de trechos", self.num("pedacos", 1, 60)),
             ("Duração de cada trecho", self.num("dur_pedaco", 0.3, 30, 0.1, 2, " s"))]),
            self.dica_montagem, None, espaco=14)

    def _audio(self):
        self.partes = QLineEdit()
        self.partes.setPlaceholderText("Vazio = áudio inteiro")
        self.partes.textChanged.connect(self._mexeu_partes)
        self.partes_aviso = rotulo("", "erro", True)
        return coluna(self._grade(
            [("Som do vídeo", self.opc("audio_modo", [("substituir", "Só a narração"), ("misturar", "Narração + som original"),
                                                      ("original", "Só o som original"), ("mudo", "Sem som")]))],
            [("Áudio", self.opc("audio", []))],
            [("Partes do áudio usadas (segundos)", self.partes)],
            [("Volume da narração", self.num("volume_audio", 0, 300, 5, sufixo=" %")),
             ("Volume do som original", self.num("volume_original", 0, 300, 5, sufixo=" %"))]),
            self.partes_aviso,
            rotulo("Exemplo: 0-6.90; 7.05-15.12 usa dois pedaços e pula a pausa entre eles. Vale só para este áudio.", "dica", True),
            None, espaco=12)

    def _texto(self):
        self.w_blocos = []
        for n, t in ((0, "Linha principal"), (1, "Linha de baixo")):
            b = {"texto": QPlainTextEdit(), "tamanho": Numero(12, 200, sufixo=" px"), "cor": BotaoCor(), "fundo": BotaoCor(),
                 "fundo_ativo": QCheckBox("Fundo colorido"), "contorno": Numero(0, 20, sufixo=" px", especial="Sem contorno"),
                 "cor_contorno": BotaoCor()}
            b["texto"].setFixedHeight(54)
            for k, w in b.items():
                self._ligar(f"_b{n}_{k}", w)
            self.w_blocos.append(b)
        g = [cartao(rotulo(t, "secao"), b["texto"], self._grade(
            [("Tamanho", b["tamanho"]), ("Cor da letra", b["cor"]), ("Cor do fundo", b["fundo"])],
            [("Contorno", b["contorno"]), ("Cor do contorno", b["cor_contorno"]), (" ", b["fundo_ativo"])]), margem=13)
            for t, b in zip(("Linha principal", "Linha de baixo"), self.w_blocos)]
        self.grupo_texto = QWidget()
        fonte = QFontComboBox()
        fonte.setEditable(False)
        fonte.wheelEvent = lambda e: e.ignore()
        self._ligar("fonte", fonte)
        self.grupo_texto.setLayout(coluna(*g, self._grade([("Fonte", fonte), (" ", self.marca("negrito", "Negrito"))]), espaco=12))
        self.grupo_imagem = QWidget()
        self.grupo_imagem.setLayout(linha(campo("Imagem PNG", self.opc("imagem", [])),
                                          botao("Escolher…", self._escolher_imagem, "pasta")))
        self.grupo_imagem.layout().setAlignment(Qt.AlignmentFlag.AlignBottom)
        return coluna(self._grade(
            [("O que colocar por cima do vídeo", self.opc("sobreposicao", [("texto", "Texto editável"), ("imagem", "Imagem pronta (PNG)"),
                                                                           ("nenhuma", "Nada")]))],
            [("Altura (0 = topo, 1920 = base)", self.num("texto_y", 0, 1900, 10, sufixo=" px")),
             ("Posição horizontal (50 = centro)", self.num("texto_x", 0, 100, 1, sufixo=" %"))]),
            self.grupo_imagem, self.grupo_texto, None, espaco=12)

    def _imagem(self):
        self.grupo_filtro = QWidget()
        self.grupo_filtro.setLayout(coluna(self._grade(
            [("Brilho", self.num("brilho", -0.5, 0.5, 0.01, 2)), ("Contraste", self.num("contraste", 0.5, 2, 0.01, 2))],
            [("Saturação", self.num("saturacao", 0, 3, 0.05, 2)), ("Vibração", self.num("vibracao", -2, 2, 0.05, 2))],
            [("Gama (meios-tons)", self.num("gama", 0.5, 2, 0.01, 2)), (" ", self.marca("tom_tiktok", "Tom da câmera do TikTok"))])))
        return coluna(self.marca("filtro", "Aplicar filtro de cor"), self.grupo_filtro,
                      self._grade([("Nitidez", self.num("nitidez", 0, 1, 0.05, 2, especial="Desligada")),
                                   (" ", self.marca("limpar_ruido", "Tirar o granulado"))]), None, espaco=14)

    def _exportacao(self):
        self.resolucao = caixa([((1080, 1920), "1080 × 1920 · vertical 9:16"), ((720, 1280), "720 × 1280 · vertical 9:16"),
                                ((1440, 2560), "1440 × 2560 · vertical 9:16"), ((1080, 1080), "1080 × 1080 · quadrado"),
                                ((1080, 1350), "1080 × 1350 · retrato 4:5"), ((1920, 1080), "1920 × 1080 · horizontal")])
        self.resolucao.currentIndexChanged.connect(self._mexeu)
        return coluna(self._grade(
            [("Resolução", self.resolucao),
             ("Quando o vídeo não é desse formato", self.opc("encaixe", [("cortar", "Cortar as sobras"), ("desfocar", "Fundo desfocado"),
                                                                        ("barras", "Barras pretas")]))],
            [("Quadros por segundo", self.opc("fps", [(24, "24"), (25, "25"), (30, "30"), (60, "60")])),
             ("Formato", self.opc("formato", [("mp4", "MP4 (recomendado)"), ("mov", "MOV"), ("mkv", "MKV")]))],
            [("Qualidade (menor = melhor)", self.num("crf", 12, 35)),
             ("Velocidade da edição", self.opc("preset", [("veryfast", "Mais rápida"), ("fast", "Rápida"),
                                                          ("medium", "Equilibrada (padrão)"), ("slow", "Lenta, melhor qualidade")]))],
            [("Bitrate máximo", self.num("maxrate", 0, 80, 1, 1, " Mbps", "Sem teto")),
             ("Tamanho máximo do arquivo", self.num("limite_mb", 0, 2000, 1, 1, " MB", "Sem limite"))],
            [("Áudio", self.opc("audio_kbps", [(128, "128 kbps"), (192, "192 kbps"), (256, "256 kbps"), (320, "320 kbps")])),
             ("Final do nome do arquivo", self.txt("sufixo", "ultimas-unidades"))]), None, espaco=14)

    def _variacoes(self):
        self.area_var = coluna(espaco=12)
        return coluna(self._grade([("Versões de cada vídeo-base", self.num("versoes", 1, 10)), (" ", QLabel())]),
                      rotulo("A versão 1 é a original da edição. As outras são variações dela e ficam sempre com a mesma pessoa.", "dica", True),
                      rotulo("O que pode mudar entre as versões", "secao"),
                      linha(self.marca("variar_ordem", "Ordem dos trechos"), self.marca("variar_trechos", "Trechos novos"), None, espaco=18),
                      linha(self.marca("variar_texto", "Texto"), self.marca("variar_cor", "Cores"),
                            self.marca("variar_visual", "Ajustes visuais"), None, espaco=18),
                      self.area_var, None, espaco=12)

    def _cartoes_variacoes(self):
        quantas = self.w["versoes"].valor() - 1 if "versoes" in self.w else 0
        while len(self.c["variacoes"]) < quantas:
            self.c["variacoes"].append(dict(modelos.VARIACAO, nome=f"Variação {len(self.c['variacoes']) + 1}"))
        while len(self.cartoes) > quantas:
            fora = self.cartoes.pop()
            self.area_var.removeWidget(fora["_cartao"])
            fora["_cartao"].deleteLater()
        while len(self.cartoes) < quantas:
            n = len(self.cartoes)
            w = {"nome": QLineEdit(), "texto1": QLineEdit(), "texto2": QLineEdit(), "fundo1": BotaoCor("", True),
                 "cor1": BotaoCor("", True), "fundo2": BotaoCor("", True), "cor2": BotaoCor("", True),
                 "brilho": Numero(-0.3, 0.3, 0.01, 2), "saturacao": Numero(-1, 1, 0.05, 2), "zoom": Numero(0, 30, 1, sufixo=" %"),
                 "espelhar": QCheckBox("Espelhar a imagem"), "audio": caixa([])}
            for k in ("texto1", "texto2"):
                w[k].setPlaceholderText("Vazio = mesmo texto do original")
            encher(w["audio"], [("", "Mesmo áudio")] + [(p.name, p.name) for p in self.n.config.arquivos_de_audio()])
            w["_cartao"] = cartao(rotulo(f"Variação {n + 1}  ·  versão {n + 2}", "secao"), self._grade(
                [("Linha principal", w["texto1"]), ("Linha de baixo", w["texto2"])],
                [("Fundo da linha principal", w["fundo1"]), ("Fundo da linha de baixo", w["fundo2"])],
                [("Letra da linha principal", w["cor1"]), ("Letra da linha de baixo", w["cor2"])],
                [("Brilho a mais", w["brilho"]), ("Saturação a mais", w["saturacao"])],
                [("Zoom", w["zoom"]), ("Áudio", w["audio"])],
                [("Nome da variação", w["nome"]), (" ", w["espelhar"])]), margem=13)
            for k, v in self.c["variacoes"][n].items():
                self._por(w[k], v)
            for k, x in w.items():
                if k != "_cartao":
                    s = "toggled" if isinstance(x, QCheckBox) else "textChanged" if isinstance(x, QLineEdit) else \
                        "mudou" if isinstance(x, BotaoCor) else "valueChanged" if isinstance(x, Numero) else "currentIndexChanged"
                    getattr(x, s).connect(self._mexeu)
            self.cartoes.append(w)
            self.area_var.addWidget(w["_cartao"])

    # ---------------------------------------------------------------- ler e escrever
    @staticmethod
    def _por(w, v):
        if isinstance(w, QCheckBox):
            w.setChecked(bool(v))
        elif isinstance(w, QFontComboBox):
            w.setCurrentFont(QFont(v))
        elif isinstance(w, QLineEdit):
            w.setText(str(v))
        elif isinstance(w, QPlainTextEdit):
            w.setPlainText(str(v))
        elif isinstance(w, BotaoCor):
            w.por(v)
        elif isinstance(w, Numero):
            w.setValue(v)
        elif not marcar(w, v) and v not in ("", None):      # valor que não está na lista: mantém
            w.addItem(f"{v} (não encontrado)", v)
            marcar(w, v)

    @staticmethod
    def _ver(w):
        if isinstance(w, QCheckBox):
            return w.isChecked()
        if isinstance(w, QFontComboBox):
            return w.currentFont().family()
        if isinstance(w, QLineEdit):
            return w.text()
        if isinstance(w, QPlainTextEdit):
            return w.toPlainText()
        if isinstance(w, BotaoCor):
            return w.cor
        if isinstance(w, Numero):
            return w.valor()
        return w.currentData()

    def escrever(self, config):
        self._lendo = True
        extra = copy.deepcopy((config or {}).get("_versao", {}))
        self.c = modelos.completar(config)
        self.extra = extra
        if "audio" in self.w:
            padrao = self.n.producao.caminho_audio("") if self.n.config.configurado else None
            encher(self.w["audio"], [("", f"Áudio padrão ({padrao.name if padrao else 'não definido'})")] +
                   [(p.name, p.name) for p in self.n.config.arquivos_de_audio()])
        if "imagem" in self.w:
            pasta = self.n.config.sobreposicoes if self.n.config.configurado else Path("-")
            nomes = sorted({modelos.PADRAO["imagem"], *(p.name for p in pasta.glob("*.png"))})
            encher(self.w["imagem"], [(x, x) for x in nomes])
        for k, w in self.w.items():
            if k.startswith("_b"):
                self._por(w, self.c["blocos"][int(k[2])][k[4:]])
            else:
                self._por(w, self.c[k])
        if hasattr(self, "resolucao"):
            r = (self.c["largura"], self.c["altura"])
            if not marcar(self.resolucao, r):
                self.resolucao.addItem(f"{r[0]} × {r[1]}", r)
                marcar(self.resolucao, r)
        if "versoes" in self.w:
            while self.cartoes:
                x = self.cartoes.pop()
                self.area_var.removeWidget(x["_cartao"])
                x["_cartao"].deleteLater()
        self._ativar()
        self._lendo = False

    def ler(self):
        for k, w in self.w.items():
            if k.startswith("_b"):
                self.c["blocos"][int(k[2])][k[4:]] = self._ver(w)
            else:
                self.c[k] = self._ver(w)
        if hasattr(self, "resolucao"):
            self.c["largura"], self.c["altura"] = self.resolucao.currentData()
        for v, w in zip(self.c["variacoes"], self.cartoes):
            v.update({k: self._ver(x) for k, x in w.items() if k != "_cartao"})
        c = copy.deepcopy(self.c)
        c["partes"] = {k: v for k, v in c["partes"].items() if v.strip()}
        if self.extra:
            c["_versao"] = copy.deepcopy(self.extra)
        return c

    # ---------------------------------------------------------------- dependências entre campos
    def _nome_audio(self):
        p = self.n.producao.caminho_audio(self.w["audio"].currentData() or "") if self.n.config.configurado else None
        return p.name if p else ""

    def _mexeu_partes(self, t):
        try:
            modelos.partes_audio(t)
            self.partes_aviso.setText("")
        except ValueError as e:
            self.partes_aviso.setText(str(e))
        self.partes_aviso.setVisible(bool(self.partes_aviso.text()))
        if not self._lendo and self._nome_audio():
            self.c["partes"][self._nome_audio()] = t
            self.mudou.emit()

    def _ativar(self):
        w = self.w
        if "audio_modo" in w:
            narr = w["audio_modo"].currentData() in ("substituir", "misturar")
            for x in (w["audio"], w["volume_audio"], self.partes):
                x.setEnabled(narr)
            w["volume_original"].setEnabled(w["audio_modo"].currentData() == "misturar")
            antes, self._lendo = self._lendo, True
            t = self.c["partes"].get(self._nome_audio(), "")
            if self.partes.text() != t:
                self.partes.setText(t)
            self._mexeu_partes(t)
            self._lendo = antes
        if "dividir_por" in w:
            qtd = w["dividir_por"].currentData() == "quantidade"
            w["pedacos"].setEnabled(qtd)
            w["dur_pedaco"].setEnabled(not qtd)
            d = w["duracao"].valor() or 14.97
            n = w["pedacos"].valor() if qtd else max(1, round(d / max(0.3, w["dur_pedaco"].valor())))
            self.dica_montagem.setText(
                f"Com {'esta duração' if w['duracao'].valor() else 'uma narração de 15 s'}: {n} trechos de "
                f"{d / n:.2f} s. Dois vídeos-base do mesmo original nunca usam o mesmo trecho.".replace(".", ",", 1))
        if "sobreposicao" in w:
            self.grupo_texto.setVisible(w["sobreposicao"].currentData() == "texto")
            self.grupo_imagem.setVisible(w["sobreposicao"].currentData() == "imagem")
        if "filtro" in w:
            self.grupo_filtro.setEnabled(w["filtro"].isChecked())
        if "versoes" in w:
            self._cartoes_variacoes()

    def _escolher_imagem(self):
        a, _ = QFileDialog.getOpenFileName(self, "Imagem de sobreposição", str(self.n.config.sobreposicoes), "Imagem PNG (*.png)")
        if a:
            self._por(self.w["imagem"], Path(a).name if Path(a).parent == self.n.config.sobreposicoes else a)


class Previa(QWidget):
    """Mostra um quadro já com filtro, encaixe e texto, gerado pelo mesmo caminho do vídeo final."""

    def __init__(self, nucleo, ler_config):
        super().__init__()
        self.n, self.ler = nucleo, ler_config
        self.fonte, self.versao, self.ocupado, self.de_novo = "", 1, False, False
        self.img = QLabel()
        self.img.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.img.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.img.setMinimumSize(200, 300)
        self.txt = rotulo("", "dica", True)
        self.txt.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.setLayout(coluna(self.img, self.txt))
        self.layout().setStretch(0, 1)
        self.pm = QPixmap()
        self.tempo = QTimer(self, singleShot=True, interval=450)
        self.tempo.timeout.connect(self._gerar)

    def pedir(self):
        self.tempo.start()

    def _gerar(self):
        if self.ocupado:
            self.de_novo = True
            return
        if not self.fonte or not Path(self.fonte).is_file():
            self.img.clear()
            self.txt.setText("Adicione um vídeo original para ver a prévia.")
            return
        config = self.ler()
        c = config if config.get("_versao") else modelos.da_versao(config, self.versao)
        imagem = self.n.producao.caminho_imagem(c["imagem"]) if c["sobreposicao"] == "imagem" else ""
        fonte = self.fonte
        self.ocupado = True

        def fazer(_):
            with tempfile.TemporaryDirectory(prefix="larigab_previa_") as t:
                return motor.quadro_de_previa(c, fonte, 1.0, t, imagem).read_bytes()
        em_fundo(fazer, self._pronto, self._falhou)

    def _pronto(self, dados):
        self.pm.loadFromData(dados)
        self.txt.setText("")
        self._desenhar()
        self._fim()

    def _falhou(self, msg):
        self.txt.setText("Não consegui gerar a prévia: " + msg.splitlines()[-1][:200])
        self._fim()

    def _fim(self):
        self.ocupado = False
        if self.de_novo:
            self.de_novo = False
            self._gerar()

    def _desenhar(self):
        if not self.pm.isNull():
            e = self.devicePixelRatioF()
            p = self.pm.scaled(self.img.size() * e, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            p.setDevicePixelRatio(e)
            self.img.setPixmap(p)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._desenhar()
