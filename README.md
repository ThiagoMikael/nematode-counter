# Contagem Automatizada de Nematoides (YOLOv11)

Detecção e contagem de nematoides fitoparasitas e ovos em fotos e vídeos de microscópio.

## Como o sistema funciona

```text
Computador do laboratório                  Servidor Feksa (GPU)
interface_laboratorio.py  ── foto/vídeo ──▶  servidor_feksa.py (/analisar)
                                              └─ YOLOv11 (src/contagem.py + best.pt)
          ◀── contagem em JSON + imagem marcada ──┘
```

1. No laboratório, a pessoa escolhe a pasta com as fotos (e vídeos) do microscópio e clica em Enviar.
2. O servidor roda a IA em cada foto e devolve a contagem e a foto marcada. No fim, monta o quadrante completo: costura as fotos pelas bordas sobrepostas e conta cada nematoide uma vez só, mesmo quando ele aparece em duas fotos vizinhas.
3. A aba Relatórios mostra o quadrante montado, a contagem por classe, cada foto marcada e a planilha do envio.

Como a costura funciona: o servidor acha pontos em comum entre as fotos (SIFT), calcula quanto a platina deslizou de uma para outra e posiciona todas de uma vez. Detecções de fotos diferentes no mesmo lugar contam uma vez; um nematoide cortado pela borda de uma foto se junta à parte que aparece na vizinha (só se for da mesma classe). Foto que não tem sobreposição com nenhuma outra aparece separada, abaixo do quadrante, e listada no relatório.

Em vídeo, cada nematoide é rastreado entre os quadros (ByteTrack) e conta uma vez só, mesmo se mexendo. O resultado também traz o máximo visto num único quadro, para comparar. Vídeos entram no relatório, mas não no quadrante.

As fotos da pasta escolhida não são alteradas: cópias vão para a fila do cliente e, depois de analisadas, para `sistema/midias_enviadas/`. Cada relatório fica em `sistema/resultados_recebidos/relatorios/<data>_<pasta>/` (quadrante, fotos marcadas, `relatorio.csv` e `relatorio.json`).

As regras de pastas, retenção (fim do dia no laboratório, 48 h no servidor) e espaço em disco estão em [sistema/README.md](sistema/README.md).

## 1. Instalação (Windows)

Precisa do Python 3.11, 3.12 ou 3.13 ([python.org](https://www.python.org/downloads/), marcando "Add python.exe to PATH").

```powershell
git clone https://github.com/ThiagoMikael/nematode-counter.git
```

Dê dois cliques em `Instalar.bat` e escolha:

- `1` no computador do laboratório: instala só a interface (leve, sem IA).
- `2` no servidor Feksa ou no PC que vai treinar: instala a IA, com PyTorch CUDA se tiver placa NVIDIA.

## 2. Servidor Feksa

1. Coloque o `best.pt` em `runs\detect\treino_nematoides\weights\best.pt`.
2. Crie um arquivo `.env` na pasta do projeto com a chave de acesso (combine uma com o grupo, nunca suba no GitHub):

   ```text
   FEKSA_API_KEY=uma-chave-longa-e-secreta
   ```

   A chave é obrigatória: sem ela o servidor não sobe, porque com a porta aberta na rede qualquer máquina poderia enviar arquivos. Só para testes locais existe `FEKSA_SEM_CHAVE=1`.

   Opcionais no mesmo arquivo: `FEKSA_MODELO` (outro caminho do .pt), `FEKSA_CONF` (confiança padrão, 0.35), `FEKSA_PASSO_QUADROS_VIDEO` (1 = todos os quadros), `FEKSA_MIN_QUADROS` (quadros mínimos para um nematoide rastreado contar, 3), `FEKSA_LIMITE_UPLOAD_MB` (maior arquivo aceito, 4096) e `FEKSA_MIN_LIVRE_GB` (espaço livre mínimo no servidor para aceitar mídias, 10).
3. Dê dois cliques em `Iniciar_Servidor.bat` e deixe a janela aberta.
4. Teste no navegador: `http://IP_DO_SERVIDOR:8000/saude` precisa mostrar `"modelo_carregado": true`.

Libere a porta 8000 no firewall só para os computadores do laboratório.

## 3. Computador do laboratório

Jeito mais fácil, sem instalar Python: use o executável. Baixe o `ContadorNematoides-windows` na aba Actions do GitHub (último build verde de "Executável do laboratório") ou gere num PC Windows com `Gerar_Executavel.bat`. Descompacte em qualquer pasta e abra `ContadorNematoides.exe`. Os relatórios ficam na pasta `dados` ao lado do .exe (ou em Documentos\Contador de Nematoides, se a pasta for protegida).

Com Python instalado (opção 1 do `Instalar.bat`):

1. Dê dois cliques em `Iniciar.bat`.
2. Na primeira vez, clique em "Configurar servidor" (embaixo, na barra lateral) e preencha o endereço do servidor (ex: `http://192.168.1.50:8000`) e a mesma chave do `.env` do servidor. A bolinha fica verde quando o servidor e a IA estão prontos.
3. Em "Nova análise", arraste a pasta das fotos para a área tracejada (ou clique nela para escolher). As miniaturas aparecem à direita para conferir se é a pasta certa.
4. Clique em "Analisar pasta". O andamento mostra as etapas (envio, montagem do quadrante, relatório) e cada foto marcada aparece enquanto chega.
5. No fim, a janela abre "Relatórios": o número de nematoides no quadrante em destaque, por classe, e o seletor Quadrante / Fotos e vídeos / Tabela. "Planilha" abre o CSV no Excel.

A confiança mínima das detecções é a mesma para todos os envios e fica no servidor (`FEKSA_CONF`), para os relatórios serem comparáveis entre si.

Se o servidor cair no meio, o envio para, o relatório diz em qual foto parou e é só enviar a pasta de novo. "Registro" mostra o que aconteceu em cada envio.

O monitoramento automático da pasta `midias_para_enviar` (sem janela) continua disponível com `python sistema/cliente_laboratorio.py`.

## 4. Treinar o modelo (RTX 5080 / 5090)

Com o ambiente ativado (`.\venv\Scripts\activate`):

```powershell
python src/train.py
```

Ele pede a API Key do Roboflow (peça no grupo). Para não digitar toda vez, coloque `ROBOFLOW_API_KEY=sua_chave` no `.env`. Ao terminar, suba `runs\detect\treino_nematoides\weights\best.pt` no Drive e copie para o servidor.

## Contagem local, sem servidor

Para analisar uma pasta de fotos no próprio PC (precisa da instalação `2`):

```powershell
python src/predict.py --pasta C:\fotos\11092026 --conf 0.35
```

## Testes

```powershell
cd sistema
python -m unittest test_sistema -v
```

Para incluir o teste com a IA de verdade, defina `FEKSA_MODELO_TESTE` com o caminho de um `.pt`.

## Estrutura

- `sistema/interface_laboratorio.py`: interface do computador do laboratório
- `sistema/envio_lote.py`: envio de uma pasta e geração do relatório (usado pela interface)
- `sistema/cliente_laboratorio.py`: envio pelo terminal (a interface usa as mesmas funções)
- `sistema/servidor_feksa.py`: API do servidor que roda a IA
- `sistema/gerenciador_armazenamento.py`: retenção e espaço em disco
- `src/contagem.py`: contagem com YOLOv11 (fotos e vídeos)
- `src/quadrante.py`: costura das fotos sobrepostas e contagem sem repetição
- `src/train.py`: treino com o dataset do Roboflow
- `src/predict.py`: contagem local de uma pasta
