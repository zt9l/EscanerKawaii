@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === Creando EscanerKawaii.exe ===
py -3 -m pip install -r requirements.txt pyinstaller
if errorlevel 1 goto fallo
py -3 -m PyInstaller --noconfirm --clean EscanerKawaii.spec
if errorlevel 1 goto fallo
echo.
echo Listo: dist\EscanerKawaii.exe
pause
exit /b
:fallo
echo.
echo Algo fallo. Manda una captura de esta ventana completa.
pause
