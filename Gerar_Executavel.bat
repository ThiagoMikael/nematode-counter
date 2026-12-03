@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === Gerar o executavel do laboratorio ===
echo Cria dist\ContadorNematoides.zip, que roda em qualquer Windows sem instalar Python.
echo.

where python >nul 2>nul
if errorlevel 1 (
    echo Python nao encontrado. Instale o Python 3.12 em https://www.python.org/downloads/
    pause
    exit /b 1
)

if not exist venv_build (
    python -m venv venv_build || goto :erro
)
call venv_build\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements-laboratorio.txt pyinstaller || goto :erro

pyinstaller --noconfirm --clean empacotamento\ContadorNematoides.spec || goto :erro

copy /y empacotamento\LEIA-ME.txt dist\ContadorNematoides\ >nul
if exist dist\ContadorNematoides.zip del dist\ContadorNematoides.zip
powershell -NoProfile -Command "Compress-Archive -Path dist\ContadorNematoides -DestinationPath dist\ContadorNematoides.zip" || goto :erro

echo.
echo Pronto: dist\ContadorNematoides.zip
echo Leve esse zip para o computador, descompacte e abra ContadorNematoides.exe
pause
exit /b 0

:erro
echo.
echo Falhou. Copie a mensagem acima e mande no grupo.
pause
exit /b 1
