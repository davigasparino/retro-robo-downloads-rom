@echo off
rem Abre a interface do robo. Na primeira vez, cria o ambiente e instala as dependencias.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Preparando o ambiente pela primeira vez...
    python -m venv .venv || (echo Python nao encontrado. Instale o Python 3.10+ e marque "Add to PATH". & pause & exit /b 1)
)
".venv\Scripts\python.exe" -m pip install -q -r requirements.txt || (echo Falha ao instalar as dependencias. & pause & exit /b 1)
".venv\Scripts\python.exe" interface.py
pause
