@echo off
cd /d "%~dp0"
title TRIBUANALISIS SEM 14
if not exist ".venv\Scripts\python.exe" (
  echo Creando entorno virtual...
  py -m venv .venv
)
call ".venv\Scripts\activate.bat"
echo Instalando o verificando dependencias...
python -m pip install -r requirements.txt
if errorlevel 1 (
  echo.
  echo No se pudieron instalar las dependencias. Revisa tu conexion y vuelve a intentar.
  pause
  exit /b 1
)
echo.
echo Iniciando TRIBUANALISIS SEM 14...
python app.py
pause
