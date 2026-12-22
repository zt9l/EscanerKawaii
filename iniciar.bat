@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === Escaner Kawaii ===
py -3 -c "import sys" >nul 2>nul
if errorlevel 1 goto sinpython
py -3 -c "import PySide6.QtMultimedia" >nul 2>nul
if not errorlevel 1 goto herramientas
echo Instalando PySide6 (solo la primera vez, tarda unos minutos)...
py -3 -m pip install -r requirements.txt
if errorlevel 1 goto fallo
py -3 -c "import PySide6.QtMultimedia"
if errorlevel 1 goto fallo
:herramientas
py -3 -c "import motor,sys; sys.exit(0 if motor.buscar_adb() else 1)"
if errorlevel 1 winget install -e --id Google.PlatformTools
py -3 -c "import motor,sys; sys.exit(0 if motor.buscar_clam('clamscan') else 1)"
if errorlevel 1 winget install -e --id Cisco.ClamAV
echo Abriendo el escaner...
py -3 escaner_kawaii.py
if errorlevel 1 goto fallo
exit /b
:sinpython
echo Falta Python. Instalando...
winget install -e --id Python.Python.3.12 --force
echo.
echo Cierra esta ventana y abre iniciar.bat otra vez.
pause
exit /b
:fallo
echo.
echo Algo fallo. Manda una captura de esta ventana completa.
pause
