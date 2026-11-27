@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist venv\Scripts\python.exe (
    echo Primeiro rode o Instalar.bat e escolha a opcao 2
    pause
    exit /b 1
)
echo Servidor Feksa na porta 8000. Deixe esta janela aberta.
echo A chave de acesso e o caminho do modelo podem ficar no arquivo .env (veja o README).
echo.
cd sistema
..\venv\Scripts\python.exe -m uvicorn servidor_feksa:app --host 0.0.0.0 --port 8000 --workers 1
pause
