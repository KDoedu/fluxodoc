@echo off
setlocal
title FluxoDoc - nao feche esta janela enquanto usar o app
cd /d "%~dp0"

if not exist app.py (
  echo Extraia o arquivo ZIP inteiro numa pasta antes de abrir.
  echo Clique com o botao direito no ZIP e escolha "Extrair tudo".
  pause
  exit /b 1
)

set "PY="
py -3 -c "import sys; sys.exit(0 if sys.version_info>=(3,10) else 1)" >nul 2>&1 && set "PY=py -3"
if not defined PY python -c "import sys; sys.exit(0 if sys.version_info>=(3,10) else 1)" >nul 2>&1 && set "PY=python"
if not defined PY (
  echo Falta instalar o Python 3.10 ou mais novo.
  echo Baixe em https://www.python.org/downloads/ e marque "Add python.exe to PATH".
  echo Depois abra este arquivo de novo.
  start "" https://www.python.org/downloads/
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo Primeira vez: preparando o FluxoDoc. Leva alguns minutos e precisa de internet.
  %PY% -m venv .venv
  if errorlevel 1 goto erro
)
if not exist ".venv\pronto.txt" (
  ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt
  if errorlevel 1 goto erro
  echo ok> ".venv\pronto.txt"
)

if exist controle_pro.db goto abrir
if "%~1"=="exemplo" goto exemplo
echo.
echo   1 - Testar com dados de exemplo  (usuario: demo   senha: demo123)
echo   2 - Comecar com o sistema vazio
echo.
choice /c 12 /n /m "Digite 1 ou 2: "
if errorlevel 2 goto abrir
:exemplo
copy /y banco_exemplo.db controle_pro.db >nul

:abrir
if "%~2"=="naoabrir" exit /b 0
echo.
echo Abrindo o FluxoDoc no navegador...
".venv\Scripts\python.exe" -m streamlit run app.py
pause
exit /b

:erro
echo.
echo Nao consegui preparar o FluxoDoc. Confira a internet e abra de novo.
pause
exit /b 1
