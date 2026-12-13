"""Janela principal: menu lateral, avisos e ligação entre as telas e o núcleo."""
import ctypes
import os
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QButtonGroup, QFrame, QHBoxLayout, QMainWindow, QPushButton, QStackedWidget, QSystemTrayIcon,
                               QWidget)

from .. import NOME_APP, __version__, consultas, ffmpeg
from . import tema
from .comuns import Aviso, abrir_no_sistema, barra_progresso, botao, coluna, confirmar, linha, marcar, rotulo
from .paginas import (PaginaConfig, PaginaDistribuicao, PaginaFerramentas, PaginaFila, PaginaHistorico, PaginaModelos,
                      PaginaPainel, PaginaProdutos)
from .player import JanelaPlayer
from .videos import PaginaEditados, PaginaOriginais

TELAS = [("painel", "Painel", PaginaPainel), ("originais", "Originais", PaginaOriginais), ("editados", "Editados", PaginaEditados),
         ("fila", "Fila de edição", PaginaFila), ("produtos", "Produtos", PaginaProdutos),
         ("distribuicao", "Distribuição", PaginaDistribuicao), ("modelos", "Modelos", PaginaModelos),
         ("ferramentas", "Ferramentas", PaginaFerramentas), ("historico", "Histórico", PaginaHistorico),
         ("config", "Configurações", PaginaConfig)]


class Janela(QMainWindow):
    def __init__(self, nucleo):
        super().__init__()
        self.n, self.progressos, self.paginas, self.botoes = nucleo, {}, {}, {}
        self.setWindowTitle(NOME_APP)
        self.setWindowIcon(tema.icone_app())
        self.setMinimumSize(1120, 700)
        self.resize(1400, 860)

        lateral = QFrame()
        lateral.setObjectName("lateral")
        lateral.setFixedWidth(206)
        logo = QPushButton("  " + NOME_APP.replace("&", "&&"))
        logo.setIcon(tema.icone_app())
        logo.setStyleSheet(f"font-weight: 600; color: {tema.TEXTO}; padding: 4px 6px;")
        logo.clicked.connect(lambda: self.ir("painel"))
        menu = coluna(logo, espaco=3, margem=12)
        menu.addSpacing(12)
        self.pilha = QStackedWidget()
        self.grupo = QButtonGroup(self)
        for k, nome, classe in TELAS:
            b = QPushButton("  " + nome)
            b.setCheckable(True)
            b.setIcon(tema.icone(k, tema.SUAVE, tema.DESTAQUE))
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda *_, k=k: self.ir(k))
            self.grupo.addButton(b)
            menu.addWidget(b)
            self.botoes[k] = b
            self.paginas[k] = classe(self)
            self.pilha.addWidget(self.paginas[k])
        menu.addStretch(1)
        self.lendo = rotulo("", "dica", True)
        self.barra, self.txt_fila = barra_progresso(), rotulo("", "dica")
        self.mini_fila = QWidget()
        self.mini_fila.setLayout(coluna(self.txt_fila, self.barra, espaco=6))
        menu.addWidget(self.lendo)
        menu.addWidget(self.mini_fila)
        menu.addWidget(rotulo(f"versão {__version__}", "dica"))
        lateral.setLayout(menu)

        # faixa de retomada / dependências
        self.faixa = QFrame()
        self.faixa.setObjectName("faixa")
        self.faixa_txt = rotulo("", "", True)
        self.faixa_b = botao("", nome="principal")
        self.faixa_b.clicked.connect(self._acao_faixa)
        f = linha(self.faixa_txt, self.faixa_b, margem=10)
        f.setStretch(0, 1)
        self.faixa.setLayout(f)
        caixa_faixa = linha(self.faixa)
        caixa_faixa.setContentsMargins(26, 14, 26, 0)
        centro = QWidget()
        centro.setObjectName("pagina")
        direita = coluna(caixa_faixa, self.pilha, espaco=0)
        direita.setStretch(1, 1)
        h = QHBoxLayout(centro)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        h.addWidget(lateral)
        h.addLayout(direita, 1)
        self.setCentralWidget(centro)
        self.aviso = Aviso(self)
        self.bandeja = QSystemTrayIcon(tema.icone_app(), self)
        self.bandeja.setToolTip(NOME_APP)
        self.bandeja.activated.connect(lambda *_: (self.showNormal(), self.activateWindow()))
        self.bandeja.show()

        self.refrescar = QTimer(self, singleShot=True, interval=350)
        self.refrescar.timeout.connect(self._refrescar)
        b, fi = nucleo.biblioteca, nucleo.fila
        b.mudou.connect(self._mudou)
        b.avanco.connect(self._lendo)
        b.aviso.connect(self._aviso)
        fi.mudou.connect(self._mudou)
        fi.progresso.connect(self._progresso)
        fi.terminou.connect(self._terminou)
        fi.vazia.connect(self._vazia)
        fi.aviso.connect(self._aviso)
        self.copia = QTimer(self, interval=3600 * 1000)
        self.copia.timeout.connect(nucleo.copiar_banco)
        self.copia.start()
        self.ir("painel")
        self._fila()

    # ---------------------------------------------------------------- navegação
    def ir(self, k):
        atual = self.pilha.currentWidget()
        if atual is not self.paginas[k]:
            atual.ao_sair()
        self.botoes[k].setChecked(True)
        self.paginas[k].atualizar()
        self.pilha.setCurrentWidget(self.paginas[k])

    def ver_originais(self, situacao="", produto=0):
        p = self.paginas["originais"]
        p.f_busca.clear()
        p._produtos()
        for c, v in ((p.f_sit, situacao), (p.f_produto, produto)):
            c.blockSignals(True)
            marcar(c, v)
            c.blockSignals(False)
        self.ir("originais")

    def ver_editados(self, pessoa="", produto=0, original=0, hoje=False):
        p = self.paginas["editados"]
        p.f_busca.clear()
        p.atualizar()
        for c, v in ((p.f_pessoa, pessoa), (p.f_produto, produto), (p.f_versao, ""), (p.f_status, ""), (p.f_data, 0 if hoje else None)):
            c.blockSignals(True)
            marcar(c, v)
            c.blockSignals(False)
        p.so_do_original(original)
        self.ir("editados")

    def abrir_ferramentas(self, tabela, id_):
        self.ir("ferramentas")
        self.paginas["ferramentas"].abrir(tabela, id_)

    def reproduzir(self, videos, atual=0):
        JanelaPlayer(self.n, videos, atual, self).exec()

    def abrir_pasta(self, p):
        Path(p).mkdir(parents=True, exist_ok=True)
        abrir_no_sistema(p)

    # ---------------------------------------------------------------- eventos do núcleo
    def avisar(self, texto, tipo="ok"):
        self.aviso.mostrar(texto, tipo)

    def _aviso(self, tipo, texto):
        self.avisar(texto, tipo)
        if tipo == "erro" and not self.isActiveWindow():
            self._windows(texto, True)

    def _windows(self, texto, problema=False):
        if self.n.config["avisos_windows"]:
            i = QSystemTrayIcon.MessageIcon
            self.bandeja.showMessage(NOME_APP, texto, i.Warning if problema else i.Information, 8000)

    def _mudou(self):
        if not self.refrescar.isActive():
            self.refrescar.start()

    def _refrescar(self):
        self._fila()
        self.pilha.currentWidget().atualizar()

    def _lendo(self, feitos, total):
        self.lendo.setText(f"Lendo vídeos: {feitos} de {total}" if feitos < total else "")

    def _progresso(self, id_, x):
        if x < 1:
            self.progressos[id_] = x
        if self.pilha.currentWidget() is self.paginas["fila"]:
            self.paginas["fila"].progresso(id_, x)

    def _terminou(self, id_, ok, msg):
        self.progressos.pop(id_, None)
        if not ok:
            self.avisar("Um vídeo deu erro. Veja o motivo na Fila.", "erro")

    def _vazia(self, prontos, erros):
        self.progressos.clear()
        t = tema.qtd(prontos, "vídeo pronto", "vídeos prontos") + (f", {erros} com erro" if erros else "")
        self.avisar("Fila terminada: " + t, "erro" if erros else "ok")
        self._windows("Fila terminada: " + t, bool(erros))

    def _fila(self):
        c = consultas.contagem_fila(self.n.banco)
        rodando = {r["id"] for r in self.n.banco.todos("SELECT id FROM tarefas WHERE status='processando'")}
        self.progressos = {k: v for k, v in self.progressos.items() if k in rodando}
        falta = c.get("pendente", 0) + c.get("processando", 0)
        feitos = c.get("concluido", 0)
        self.mini_fila.setVisible(bool(falta))
        self.barra.setValue(round(1000 * feitos / (feitos + falta)) if falta else 0)
        pausada = self.n.fila.pausada
        self.txt_fila.setText(f"{'Pausada' if pausada else 'Editando'} · faltam {falta}")
        trabalhando = bool(falta) and not pausada
        if os.name == "nt":                         # o computador não dorme no meio da edição
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000001 if trabalhando else 0x80000000)
        if not (ffmpeg.achar("ffmpeg") and ffmpeg.achar("ffprobe")):
            self._faixa("O FFmpeg não foi encontrado e sem ele não dá para editar. Instale com: winget install Gyan.FFmpeg. "
                        "Depois abra o aplicativo de novo.", "Configurar", "config")
        elif falta and pausada:
            self._faixa(f"A fila está pausada com {tema.qtd(falta, 'vídeo')} esperando.", "Continuar edição", "continuar")
        else:
            self.faixa.hide()

    def _faixa(self, texto, rotulo_botao, acao):
        self.faixa_txt.setText(texto)
        self.faixa_b.setText(rotulo_botao)
        self.acao_faixa = acao
        self.faixa.show()

    def _acao_faixa(self):
        self.n.fila.iniciar() if self.acao_faixa == "continuar" else self.ir("config")

    # ---------------------------------------------------------------- janela
    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.aviso.posicionar()

    def closeEvent(self, e):
        self.pilha.currentWidget().ao_sair()
        if self.n.fila.trabalhando and not confirmar(
                self, "Fechar o aplicativo", "Há vídeos sendo editados.\n\nSe fechar agora, a fila fica guardada e você continua de onde "
                "parou na próxima vez.", "Fechar mesmo assim"):
            e.ignore()
            return
        self.bandeja.hide()
        self.hide()
        self.n.encerrar()
        e.accept()
