@echo off
rem Abre o Lari & Gab Editor sem janela preta.
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
  echo Python nao encontrado. Instale com: winget install Python.Python.3.12
  pause
  exit /b 1
)
python -c "import PySide6" >nul 2>nul
if errorlevel 1 (
  echo Faltam as dependencias. Rode nesta pasta: python -m pip install -r requirements.txt
  pause
  exit /b 1
)
for /f "delims=" %%P in ('python -c "import sys, pathlib; print(pathlib.Path(sys.executable).with_name('pythonw.exe'))"') do set "PYW=%%P"
start "" "%PYW%" main.py
