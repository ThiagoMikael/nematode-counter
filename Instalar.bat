@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === Contador de Nematoides - Instalacao ===
echo.
echo  1 = Computador do laboratorio (so a interface; a IA roda no servidor)
echo  2 = Servidor Feksa (IA com GPU) ou PC que vai treinar o modelo
echo.
choice /c 12 /n /m "Qual e este computador? [1/2] "
set TIPO=%errorlevel%

where python >nul 2>nul
if errorlevel 1 (
    echo Python nao encontrado. Instale o Python 3.12 em https://www.python.org/downloads/
    echo e marque a opcao "Add python.exe to PATH" na instalacao.
    pause
    exit /b 1
)

if not exist venv (
    echo Criando ambiente virtual...
    python -m venv venv || goto :erro
)
call venv\Scripts\activate.bat
python -m pip install --upgrade pip

if "%TIPO%"=="1" goto :laboratorio

where nvidia-smi >nul 2>nul
if errorlevel 1 (
    echo Sem placa NVIDIA: instalando PyTorch para CPU...
    pip install torch torchvision || goto :erro
) else (
    echo Placa NVIDIA detectada: instalando PyTorch com CUDA 12.8...
    pip install torch torchvision --index-url https://download.pytorch.org/whl/cu128 || goto :erro
)
pip install -r requirements.txt || goto :erro
echo.
echo Pronto! Coloque o best.pt em runs\detect\treino_nematoides\weights\
echo e abra o Iniciar_Servidor.bat
pause
exit /b 0

:laboratorio
pip install -r requirements-laboratorio.txt || goto :erro
echo.
echo Pronto! Agora e so abrir o Iniciar.bat
pause
exit /b 0

:erro
echo.
echo A instalacao falhou. Copie a mensagem acima e mande no grupo.
pause
exit /b 1
