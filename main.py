"""Ponto de entrada do Lari & Gab Editor: python main.py"""
import sys


def main():
    try:
        from PySide6.QtCore import QLibraryInfo, QLocale, QLockFile, QTranslator
        from PySide6.QtWidgets import QApplication, QMessageBox
    except ImportError:
        sys.exit("Falta instalar as dependências. Rode: pip install -r requirements.txt")
    from larigab import NOME_APP, caminhos
    from larigab.nucleo import Nucleo, ligar_logs
    from larigab.ui import tema
    from larigab.ui.dialogos import DialogoBoasVindas
    from larigab.ui.janela import Janela

    if sys.platform == "win32":                     # ícone próprio na barra de tarefas
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("larigab.editor")
    app = QApplication(sys.argv)
    app.setApplicationName(NOME_APP)
    app.setStyle("Fusion")
    app.setStyleSheet(tema.estilo())
    app.setWindowIcon(tema.icone_app())
    app.setQuitOnLastWindowClosed(True)
    QLocale.setDefault(QLocale("pt_BR"))
    tr = QTranslator(app)
    if tr.load("qtbase_pt_BR", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(tr)

    trava = QLockFile(str(caminhos.pasta_dados() / "aberto.lock"))
    if not trava.tryLock(200):                      # duas janelas disputariam a mesma fila
        QMessageBox.information(None, NOME_APP, "O aplicativo já está aberto.")
        return 0
    log = ligar_logs()

    def erro_inesperado(tipo, valor, tb):
        log.critical("Erro inesperado", exc_info=(tipo, valor, tb))
        sys.__excepthook__(tipo, valor, tb)
        QMessageBox.critical(None, NOME_APP, f"Algo deu errado: {valor}\n\nOs detalhes estão em {caminhos.subpasta('logs')}")
    sys.excepthook = erro_inesperado

    nucleo = Nucleo()
    if not nucleo.config.configurado and not DialogoBoasVindas(nucleo).exec():
        nucleo.encerrar()
        return 0
    janela = Janela(nucleo)
    janela.show()
    nucleo.biblioteca.iniciar_vigia()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
