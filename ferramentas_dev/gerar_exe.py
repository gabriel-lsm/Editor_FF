"""Opcional: gera um .exe portátil em dist/ (não é instalador).

    python -m pip install pyinstaller
    python ferramentas_dev/gerar_exe.py [pasta de saída]
"""
import os
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
NOME = "Lari e Gab Editor"


def main():
    try:
        import PyInstaller.__main__ as pi
    except ImportError:
        sys.exit("Falta o PyInstaller. Rode: python -m pip install pyinstaller")
    saida = Path(sys.argv[1]) if len(sys.argv) > 1 else RAIZ / "dist"
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    sys.path.insert(0, str(RAIZ))
    from PySide6.QtWidgets import QApplication
    app = QApplication([])
    from larigab.ui.tema import icone_app
    tmp = Path(tempfile.mkdtemp(prefix="larigab_exe_"))       # fora do OneDrive
    icone_app().pixmap(256, 256).save(str(tmp / "icone.ico"), "ICO")
    del app
    fora = ["PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.Qt3DCore",
            "PySide6.QtCharts", "PySide6.QtPdf", "PySide6.QtDesigner", "tkinter", "numpy", "PIL", "matplotlib", "pandas"]
    pi.run([str(RAIZ / "main.py"), "--name", NOME, "--noconfirm", "--windowed", "--onedir", "--icon", str(tmp / "icone.ico"),
            "--add-data", f"{RAIZ / 'larigab' / 'recursos'}{os.pathsep}larigab/recursos", "--distpath", str(saida),
            "--workpath", str(tmp / "build"), "--specpath", str(tmp), *[x for m in fora for x in ("--exclude-module", m)]])
    print(f"\nPronto: {saida / NOME / (NOME + '.exe')}")


if __name__ == "__main__":
    main()
