\# Contagem Automatizada de Nematoides (YOLOv11)



Projeto para detecção e contagem de nematoides fitoparasitas e ovos em imagens de microscópio.



\## 1. Instalação no Windows



Abra o PowerShell em uma pasta sem acentos ou espaços (ex: `C:\\projetos`) e execute:



```powershell

git clone \[https://github.com/SEU\_USUARIO/nematode-counter.git](https://github.com/SEU\_USUARIO/nematode-counter.git)

cd nematode-counter

Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass

python -m venv venv

.\\venv\\Scripts\\activate

