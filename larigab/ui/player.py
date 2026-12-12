"""Player de vídeo embutido."""
from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import QDialog, QSlider, QWidget

from . import tema
from .comuns import abrir_no_sistema, botao, coluna, linha, mostrar_na_pasta, rotulo


class _Barra(QSlider):
    """Clicar na barra vai direto para o ponto."""

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.maximum():
            self.setValue(round(self.maximum() * e.position().x() / max(1, self.width())))
            self.sliderMoved.emit(self.value())
        super().mousePressEvent(e)


class Player(QWidget):
    posicao = Signal(float)

    def __init__(self, nucleo):
        super().__init__()
        self.n = nucleo
        self.video = QVideoWidget()
        self.video.setMinimumSize(200, 300)
        self.video.setStyleSheet("background: black;")
        self.som = QAudioOutput(self)
        self.som.setVolume(nucleo.config["volume"] / 100)
        self.p = QMediaPlayer(self)
        self.p.setAudioOutput(self.som)
        self.p.setVideoOutput(self.video)
        self.b = botao("", self.alternar, "tocar", dica="Reproduzir ou pausar (espaço)")
        self.barra = _Barra(Qt.Orientation.Horizontal)
        self.tempo = rotulo("0:00 / 0:00", "dica")
        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setFixedWidth(70)
        self.volume.setRange(0, 100)
        self.volume.setValue(nucleo.config["volume"])
        self.volume.setToolTip("Volume")
        self.msg = rotulo("", "erro", True)
        self.msg.hide()
        v = coluna(self.video, self.msg, linha(self.b, self.barra, self.tempo, self.volume))
        v.setStretch(0, 1)
        self.setLayout(v)
        self.barra.sliderMoved.connect(self.p.setPosition)
        self.volume.valueChanged.connect(lambda x: self.som.setVolume(x / 100))
        self.volume.sliderReleased.connect(self._guardar_volume)
        self.p.positionChanged.connect(self._andou)
        self.p.durationChanged.connect(lambda d: self.barra.setRange(0, d))
        self.p.playbackStateChanged.connect(self._estado)
        self.p.errorOccurred.connect(self._erro)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def _guardar_volume(self):
        self.n.config["volume"] = self.volume.value()

    def abrir(self, caminho, tocar=True):
        self.msg.hide()
        self.p.setSource(QUrl.fromLocalFile(str(caminho)))
        self.p.play() if tocar else self.p.pause()

    def soltar(self):
        """Libera o arquivo: no Windows, um vídeo aberto não pode ser movido nem excluído."""
        self.p.stop()
        self.p.setSource(QUrl())

    def alternar(self):
        tocando = self.p.playbackState() == QMediaPlayer.PlaybackState.PlayingState
        self.p.pause() if tocando else self.p.play()

    def segundo(self):
        return self.p.position() / 1000

    def ir(self, s):
        self.p.setPosition(round(s * 1000))

    def _andou(self, ms):
        if not self.barra.isSliderDown():
            self.barra.setValue(ms)
        self.tempo.setText(f"{tema.duracao(ms / 1000) if ms >= 500 else '0:00'} / {tema.duracao(self.p.duration() / 1000)}")
        self.posicao.emit(ms / 1000)

    def _estado(self, e):
        self.b.setIcon(tema.icone("pausar" if e == QMediaPlayer.PlaybackState.PlayingState else "tocar"))

    def _erro(self, _, texto):
        self.msg.setText(f"Este vídeo não abriu aqui ({texto}). Use “Abrir fora”.")
        self.msg.show()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Space:
            self.alternar()
        elif e.key() in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            self.ir(max(0, self.segundo() + (1 if e.key() == Qt.Key.Key_Right else -1)))
        else:
            super().keyPressEvent(e)


class JanelaPlayer(QDialog):
    """Assiste a uma lista de vídeos, com anterior e próximo."""

    def __init__(self, nucleo, videos, atual=0, pai=None):
        super().__init__(pai)
        self.videos, self.i = videos, atual
        self.setWindowTitle("Reproduzir")
        self.resize(520, 900)
        self.player = Player(nucleo)
        self.info = rotulo("", "dica")
        v = coluna(self.player, self.info,
                   linha(botao("Anterior", lambda: self.andar(-1)), botao("Próximo", lambda: self.andar(1)), None,
                         botao("Mostrar na pasta", lambda: mostrar_na_pasta(self.videos[self.i]["caminho"]), "pasta"),
                         botao("Abrir fora", lambda: abrir_no_sistema(self.videos[self.i]["caminho"]))), margem=14)
        v.setStretch(0, 1)
        self.setLayout(v)
        for b in self.findChildren(type(self.player.b)):
            b.setAutoDefault(False)
        self.andar(0)
        self.player.setFocus()

    def andar(self, d):
        self.i = (self.i + d) % len(self.videos)
        v = self.videos[self.i]
        self.setWindowTitle(v["nome"])
        self.info.setText(f"{self.i + 1} de {len(self.videos)}   ·   {v.get('pessoa') or v.get('produto') or ''}")
        if Path(v["caminho"]).is_file():
            self.player.abrir(v["caminho"])

    def done(self, r):
        self.player.soltar()
        super().done(r)
