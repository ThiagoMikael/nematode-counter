# Sistema de envio e análise de mídias do Laboratório

Aplicação Python para enviar fotos e vídeos do computador do laboratório a um servidor Feksa. O servidor recebe a mídia, executa a análise e devolve o resultado em JSON. O cliente guarda uma cópia local do resultado e registra o histórico em CSV.

> **Status da integração com a IA:** conectada. `servidor_feksa.py` carrega o YOLOv11 do `nematode-counter` (`src/contagem.py` + `best.pt`), conta fotos e rastreia nematoides em vídeo (ByteTrack). A resposta traz `contagem_por_classe` e o nome da `imagem_marcada`, que o cliente baixa por `/imagem/<nome>`. Fotos enviadas com o mesmo `lote` (campo opcional do `/analisar`) podem ser costuradas pelo `POST /quadrante/<lote>`, que devolve o quadrante completo e a contagem sem repetir nematoides das bordas sobrepostas. O laboratório usa a janela `interface_laboratorio.py`, que escolhe a pasta, envia e mostra os relatórios (ou o `cliente_laboratorio.py` no terminal, que monitora `midias_para_enviar`). Instalação resumida no [README principal](../README.md).

## Conteúdo

- [Como funciona](#como-funciona)
- [Estrutura de pastas](#estrutura-de-pastas)
- [Requisitos](#requisitos)
- [Instalação e execução](#instalação-e-execução)
- [Configuração](#configuração)
- [Formatos aceitos](#formatos-aceitos)
- [Resultados](#resultados)
- [Solução de problemas](#solução-de-problemas)

## Como funciona

1. A pessoa coloca fotos e vídeos nas subpastas de entrada.
2. O cliente monitora essas pastas e espera o arquivo terminar de ser copiado.
3. O cliente envia a mídia para o endpoint `/analisar` do servidor.
4. O servidor identifica se é foto ou vídeo, salva o arquivo e chama a função de análise correspondente.
5. O servidor devolve um JSON com os dados da análise.
6. O cliente grava o JSON e uma linha no histórico CSV.
7. Se o servidor confirmar a conclusão real da análise e o registro local for concluído, o cliente move a mídia para `midias_enviadas`. Falhas inesperadas ou análises não confirmadas vão para `midias_com_erro`.

O que acontece com cada tipo de falha:

| Situação | O que o cliente faz |
|---|---|
| Servidor fora do ar, reiniciando ou ocupado (sem conexão, timeout, 502, 503, 504, 507) | A mídia fica na fila. A espera entre tentativas dobra a cada falha (4 s, 8 s, ... até 60 s). |
| Chave de acesso errada (401/403) | A mídia fica na fila e o log pede para conferir `FEKSA_API_KEY`. |
| A IA falhou nesta mídia (500, por exemplo foto corrompida) | Tenta de novo até 3 vezes (`TENTATIVAS_MAXIMAS`) e depois move para `midias_com_erro`. |
| Mídia recusada (400, 413 grande demais, 415, 422) | Vai direto para `midias_com_erro`. |
| Resposta sem confirmação de análise concluída | Vai para `midias_com_erro`; nada é apagado. |
| Planilha do histórico aberta no Excel | A mídia segue normalmente; a linha espera em `historico_pendente.jsonl` e entra na planilha na próxima gravação. Nada é reenviado. |

O servidor nunca analisa o mesmo arquivo duas vezes: ele identifica cada mídia pelo conteúdo (SHA-256). Se ela chegar de novo (reenvio depois de um timeout, por exemplo), a resposta já calculada é devolvida; se a primeira análise ainda estiver rodando, o reenvio espera por ela.

Nenhum erro isolado derruba o monitoramento: ele é registrado e o cliente continua. O registro fica em `resultados_recebidos/cliente.log`.

### Retenção e espaço em disco

- **No computador do laboratório:** mídias analisadas com sucesso ficam em `midias_enviadas` até o fim do dia. Na virada do dia, o cliente remove as mídias processadas em dias anteriores.
- O cliente verifica o espaço livre no disco. Se ficar abaixo de **100 GB**, pede confirmação antes de remover mídias já analisadas, começando pelas mais antigas e removendo apenas o necessário para tentar voltar ao limite.
- A confirmação interativa aguarda até **30 segundos** por resposta. Se o tempo esgotar ou se o processo estiver rodando sem terminal interativo (sem TTY), a remoção é recusada com segurança (`n`) para não travar o monitoramento. Caso a remoção não ocorra, um novo alerta só será exibido após **1 hora** (`INTERVALO_ALERTA_ESPACO_SEG`). Se desejar autorizar a limpeza automaticamente sem pergunta, defina `FEKSA_AUTO_LIMPAR_ESPACO=1`.
- **No servidor:** mídias recebidas e seus JSONs ficam armazenados por até **48 horas**. A limpeza roda na inicialização e, enquanto o servidor estiver ativo, uma vez por hora (executada em thread separada para não bloquear a API).
- Mídias que ainda não foram analisadas ou que tiveram falha não são removidas por essas regras.
- `resultados_recebidos/controle_retencao_midias.json` registra quando cada mídia arquivada no laboratório foi processada.
- Mídias que já estavam em `midias_enviadas` antes dessa política não são apagadas automaticamente, pois não há como confirmar se a análise anterior foi concluída corretamente.

O cliente precisa permanecer aberto para executar a limpeza local no fim do dia. Se o computador estiver desligado nesse horário, os arquivos vencidos serão removidos na próxima inicialização do cliente.

O cliente só considera uma análise concluída quando o JSON da API contém `status: "sucesso"` e `resultado_ia.analise_concluida: true`. Enquanto o servidor usar as respostas de exemplo, ele retorna `false`; assim, o original não será tratado como analisado nem apagado automaticamente. Na integração do modelo real, essa propriedade deve ser `true` apenas depois que a inferência terminar, inclusive quando a conclusão válida for “nenhuma detecção”.

## Estrutura de pastas

As pastas do cliente são criadas automaticamente ao iniciar `cliente_laboratorio.py`.

```text
Programação/
├── cliente_laboratorio.py
├── servidor_feksa.py
├── gerenciador_armazenamento.py
├── test_sistema.py
├── README.md
├── midias_para_enviar/
│   ├── fotos/                 # Coloque fotos aqui
│   └── videos/                # Coloque vídeos aqui
├── midias_enviadas/
│   ├── fotos/                 # Mídias processadas com sucesso
│   └── videos/
├── midias_com_erro/
│   ├── fotos/                 # Mídias com falhas inesperadas ou análises não confirmadas
│   └── videos/
├── resultados_recebidos/      # JSONs, histórico CSV e controle de retenção
└── armazenamento_feksa/       # Criada no servidor
    ├── fotos_recebidas/
    ├── videos_recebidos/
    └── resultados/
```

Mídias que ainda estiverem diretamente em `midias_para_enviar`, `midias_enviadas` ou `midias_com_erro` serão organizadas automaticamente em `fotos` ou `videos` na inicialização. Se já existir um arquivo com o mesmo nome, outro nome será escolhido para não sobrescrevê-lo.

## Requisitos

- Python 3.10 ou superior.
- Acesso de rede entre o computador do laboratório e o servidor.
- Para o cliente: pacote `requests`.
- Para o servidor: `fastapi`, `uvicorn` e `python-multipart`.
- Para análise de vídeo: `opencv-python`.
- Para a inferência real: dependências exigidas pelo modelo de IA utilizado.

## Instalação e execução

Os comandos abaixo usam PowerShell no Windows. Execute-os no computador correspondente e na pasta do projeto.

### 1. Preparar o servidor

Instale as dependências do servidor:

```powershell
python -m pip install -r ..\requirements.txt   # depois de instalar o torch (veja o README principal)
```

Configure a chave de API no terminal do servidor:

```powershell
$env:FEKSA_API_KEY = "substitua-por-uma-chave-segura"
```

Inicie o servidor:

```powershell
python -m uvicorn servidor_feksa:app --host 0.0.0.0 --port 8000 --workers 1
```

O servidor precisa permanecer em execução enquanto o cliente estiver enviando mídias. O endereço `0.0.0.0` permite conexões pela rede; configure o firewall para permitir acesso somente aos computadores necessários.

### 2. Preparar o cliente do laboratório

Instale a dependência do cliente:

```powershell
python -m pip install -r ..\requirements-laboratorio.txt
```

Configure o endereço de rede do servidor. Substitua `192.168.1.50` pelo IP ou nome de rede correto:

```powershell
$env:FEKSA_SERVER_URL = "http://192.168.1.50:8000/analisar"
```

Se o servidor estiver usando uma chave, configure a mesma chave no cliente:

```powershell
$env:FEKSA_API_KEY = "substitua-por-uma-chave-segura"
```

Inicie o cliente:

```powershell
python interface_laboratorio.py   # janela (ou: python cliente_laboratorio.py, no terminal)
```

Deixe o programa aberto. Ele verifica as pastas de entrada a cada dois segundos. Os valores configurados com `$env:` valem para aquele terminal; se abrir outro terminal, configure-os novamente.

## Configuração

O cliente lê estas variáveis de ambiente:

| Variável | Finalidade | Exemplo |
|---|---|---|
| `FEKSA_SERVER_URL` | URL completa do endpoint de análise | `http://192.168.1.50:8000/analisar` |
| `FEKSA_API_KEY` | Chave compartilhada entre cliente e servidor | Definida pelo responsável pelo servidor |
| `FEKSA_AUTO_LIMPAR_ESPACO` | Autoriza automaticamente a remoção de mídias já analisadas quando faltar espaço livre (< 100 GB), sem pedir confirmação no terminal | `1` ou `true` |

Se `FEKSA_SERVER_URL` não for configurada, o código usa o valor padrão definido em `cliente_laboratorio.py`. Configure o endereço real antes de iniciar o cliente em outro computador.

Para verificar se o servidor está respondendo, abra no navegador:

```text
http://IP_DO_SERVIDOR:8000/saude
```

O endpoint `/saude` informa se o servidor está online e se o modelo foi carregado. O endpoint `/analisar` recebe as mídias e é chamado automaticamente pelo cliente.

## Formatos aceitos

- **Fotos:** `.jpg`, `.jpeg`, `.png`, `.bmp`, `.tif`, `.tiff`, `.webp`
- **Vídeos:** `.mp4`, `.avi`, `.mov`, `.mkv`, `.wmv`

Arquivos com outras extensões não são processados pelo cliente.

## Resultados

No computador do laboratório:

- `resultados_recebidos/<nome>_resultado.json`: resposta completa recebida do servidor.
- `resultados_recebidos/historico_analises.csv`: histórico consolidado, separado por ponto e vírgula. A coluna `situacao` diz se a análise foi confirmada (`analisada`) ou não (`nao_confirmada`). Um histórico no formato antigo (sem essa coluna) é guardado como `historico_analises_ate_<data>.csv` e um novo é iniciado.
- `resultados_recebidos/cliente.log`: registro de tudo o que o cliente fez (envios, erros, limpezas).
- `midias_enviadas/fotos` e `midias_enviadas/videos`: arquivos cujo envio, confirmação de análise (`analise_concluida: true`) e registro local foram concluídos.
- `midias_com_erro/fotos` e `midias_com_erro/videos`: arquivos que encontraram uma falha inesperada durante o processamento local ou cuja análise não foi confirmada pelo servidor (`analise_concluida` diferente de `true`).

No servidor:

- `armazenamento_feksa/fotos_recebidas`: fotos enviadas.
- `armazenamento_feksa/videos_recebidos`: vídeos enviados.
- `armazenamento_feksa/resultados`: JSONs produzidos pelo servidor.

Os arquivos enviados ao servidor são mantidos no armazenamento do servidor; o cliente também mantém uma cópia na pasta `midias_enviadas`.

## Solução de problemas

### O cliente não consegue conectar ao servidor

1. Confirme que o servidor está em execução.
2. Confira o IP, a porta e o caminho `/analisar` em `FEKSA_SERVER_URL`.
3. Teste `http://IP_DO_SERVIDOR:8000/saude` no navegador do computador do laboratório.
4. Verifique a rede e as regras do firewall.

### O servidor informa chave inválida

Configure o mesmo valor em `FEKSA_API_KEY` nos dois computadores. O servidor não sobe sem chave; só para testes locais é possível desligá-la com `FEKSA_SEM_CHAVE=1`.

### O servidor está online, mas sem IA

Abra `http://IP_DO_SERVIDOR:8000/saude` e leia `erro_modelo`. Normalmente é o `best.pt` fora de `runs/detect/treino_nematoides/weights/` (ou do caminho em `FEKSA_MODELO`). Enquanto o modelo não carrega, `/analisar` responde 503 e as mídias ficam na fila do laboratório.

### A mídia continua na pasta de entrada

Falhas de comunicação ou respostas HTTP de erro mantêm a mídia na entrada para permitir nova tentativa. Confira a saída do terminal do cliente e do servidor para ver a mensagem de erro.

## Segurança

Não publique a chave de API em repositórios ou compartilhe-a em mensagens. A configuração mostrada usa HTTP; para tráfego fora de uma rede local confiável, proteja a comunicação com HTTPS e controle o acesso ao servidor.
