"""Junta as peças: banco, configurações, biblioteca, produção e fila."""
import logging
import logging.handlers

from . import caminhos, ffmpeg, modelos
from .banco import Banco
from .biblioteca import Biblioteca
from .config import Config
from .fila import Fila
from .producao import Producao


def ligar_logs():
    raiz = logging.getLogger("larigab")
    if not raiz.handlers:
        h = logging.handlers.RotatingFileHandler(caminhos.subpasta("logs") / "larigab.log", maxBytes=2_000_000,
                                                 backupCount=3, encoding="utf-8")
        h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        raiz.addHandler(h)
        raiz.setLevel(logging.INFO)
    return raiz


class Nucleo:
    def __init__(self):
        self.log = ligar_logs()
        self.banco = Banco(caminhos.pasta_dados() / "larigab.db")
        self.config = Config(self.banco)
        modelos.instalar_fabrica(self.banco)
        ffmpeg.configurar(self.config["ffmpeg"])
        self.biblioteca = Biblioteca(self.banco, self.config)
        self.producao = Producao(self.banco, self.config, self.biblioteca)
        self.fila = Fila(self.banco, self.config, self.biblioteca)

    def copiar_banco(self):
        if self.config.configurado:
            try:
                self.banco.copiar_para(self.config.copia_banco)
            except Exception as e:              # a cópia é um extra: nunca pode impedir o uso
                self.log.warning("Cópia de segurança falhou: %s", e)

    def encerrar(self):
        self.fila.encerrar()
        self.biblioteca.parar()
        self.copiar_banco()
        self.banco.fechar()
