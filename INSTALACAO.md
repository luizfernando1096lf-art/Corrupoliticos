# Guia de instalação — Corrupoliticos

Este guia cobre o **instalador para Windows** (recomendado para quem só quer
usar o programa), o modo portátil e a execução direto do código-fonte. Para
entender as regras de auditoria e a metodologia, veja o [README](README.md); para
o passo a passo de uso, veja o [COMO-USAR.md](COMO-USAR.md).

## Qual opção escolher?

| Opção | Para quem | Precisa de Python? | Precisa de administrador? |
|---|---|---|---|
| **Instalador para Windows** | Usuário final, uso do dia a dia | Não | Não |
| **Código-fonte (`INICIAR.bat`)** | Quem quer rodar direto do repositório | Sim, 3.11+ | Não |
| **Build próprio** | Desenvolvedores e contribuidores | Sim, 3.11+ | Não* |

\* O instalador gerado é por usuário; para gerar o build é preciso o Inno Setup
6 instalado na máquina.

## Opção 1 — Instalador para Windows (recomendado)

### Requisitos

- Windows 10 ou 11, 64 bits.
- Conexão com a internet no primeiro uso (para baixar o MariaDB portátil e,
  depois, para sincronizar os dados públicos).
- Espaço livre: cerca de 300 MB para o programa e **pelo menos 1 GB** para o
  banco local e os comprovantes que você optar por baixar.

Não é necessário instalar Python, MySQL ou MariaDB.

### Baixar e instalar

1. Acesse a página de
   [Releases](https://github.com/luizfernando1096lf-art/Corrupoliticos/releases/latest)
   e baixe o arquivo **`Corrupoliticos-Setup-1.0.0.exe`**.
2. Se quiser conferir a integridade do download, baixe também o
   `SHA256SUMS.txt` e compare no PowerShell:

   ```powershell
   Get-FileHash .\Corrupoliticos-Setup-1.0.0.exe -Algorithm SHA256
   ```

   O valor exibido deve ser igual ao da primeira coluna do `SHA256SUMS.txt`.
3. Dê duplo clique no instalador. O assistente instala o programa na pasta do
   seu usuário, **sem pedir senha de administrador**:

   ```text
   %LOCALAPPDATA%\Programs\Corrupoliticos
   ```

4. Na tela de tarefas, deixe marcado **“Criar atalho na Área de Trabalho”** se
   quiser um ícone no desktop. O instalador cria no Menu Iniciar:
   - **Corrupoliticos** — abre com o banco local portátil (recomendado);
   - **Corrupoliticos (MySQL próprio)** — abre para usar um MySQL/MariaDB já
     configurado;
   - **Parar banco local** — desliga o MariaDB portátil;
   - **Desinstalar Corrupoliticos**.

5. Ao concluir, deixe marcado **“Executar Corrupoliticos”** (ou abra pelo atalho).

> **Aviso do Windows SmartScreen:** o instalador é distribuído sem assinatura
> digital paga. Por isso o Windows pode exibir “O Windows protegeu o seu PC”.
> Clique em **Mais informações → Executar assim mesmo**. Se preferir, confira o
> SHA-256 antes de executar e/ou compile o instalador você mesmo a partir do
> código-fonte (veja a Opção 3).

### Primeira abertura

Na primeira vez, o atalho **Corrupoliticos** executa o modo local (`--local`):

1. o programa baixa um MariaDB portátil oficial (~95 MB);
2. extrai o servidor em `%LOCALAPPDATA%\Programs\Corrupoliticos\.localdb\server`;
3. cria os dados em `.localdb\data` e sobe o banco em `127.0.0.1:3307`;
4. cria o banco `corrupoliticos` e abre a janela maximizada.

Isso pode levar alguns minutos apenas na primeira abertura. Depois, o banco
local é reutilizado e a abertura fica rápida.

Com o aplicativo aberto:

1. Vá em **Sincronização** (na primeira vez o programa já abre nessa tela).
2. Marque **apenas o ano atual** para o primeiro teste e clique em
   **Sincronizar**.
3. Ao terminar, explore as abas **Visão Geral**, **Parlamentares**,
   **Tipos de Gasto**, **Auditoria** e **Alertas**. Use **Atualizar** se elas já
   estavam abertas.
4. O painel **Espaço para baixar os comprovantes** é opcional e só deve ser
   usado se você tiver disco suficiente (os PDFs podem somar vários GB).

### Onde ficam os dados

| Conteúdo | Local |
|---|---|
| Programa, bibliotecas e executável | `%LOCALAPPDATA%\Programs\Corrupoliticos` |
| Banco local portátil e MariaDB baixado | `%LOCALAPPDATA%\Programs\Corrupoliticos\.localdb` |
| Logs | `%LOCALAPPDATA%\Corrupoliticos\logs` |
| Cache de fotos dos parlamentares | `%LOCALAPPDATA%\Corrupoliticos\photos` |
| Configuração de um MySQL próprio | `%LOCALAPPDATA%\Corrupoliticos\config.env` |

O banco local escuta apenas em `127.0.0.1:3307`, usa o usuário `root` sem senha
e **não** é instalado como serviço do Windows. Não exponha essa porta na rede.
O banco continua ligado depois que você fecha a janela para que a próxima
abertura seja imediata; use o atalho **Parar banco local** no Menu Iniciar para
desligá-lo.

### Atualizar

Baixe o instalador mais recente na página de Releases e execute-o sobre a
versão anterior. Os dados em `.localdb` não são apagados. Feche o aplicativo
antes de atualizar; se o instalador pedir para fechar o programa, aceite.

### Desinstalar

Use **Configurações → Aplicativos → Aplicativos instalados** ou o atalho
**Desinstalar Corrupoliticos** no Menu Iniciar. A desinstalação remove o
programa e os atalhos, mas **preserva** `.localdb` e os arquivos de
`%LOCALAPPDATA%\Corrupoliticos` para evitar perda dos dados sincronizados.

Para remover tudo (inclusive banco, logs e cache):

1. Feche o aplicativo e execute **Parar banco local**.
2. Apague, se quiser, as pastas:

   ```text
   %LOCALAPPDATA%\Programs\Corrupoliticos
   %LOCALAPPDATA%\Corrupoliticos
   ```

### Usar um MySQL/MariaDB próprio

Use o atalho **Corrupoliticos (MySQL próprio)**. Na primeira execução sem
configuração, o aplicativo abre a janela de conexão; informe host, porta,
usuário, senha e banco e clique em testar/salvar. Os dados ficam em
`%LOCALAPPDATA%\Corrupoliticos\config.env`. O caminho avançado é o mesmo do
modo normal descrito no [README](README.md#configuração-do-mysql).

## Opção 2 — Rodar direto do código-fonte (`INICIAR.bat`)

Se você baixou o código (clone ou **Code → Download ZIP**), precisa apenas do
**Python 3.11+** instalado, com a opção *Add python.exe to PATH* marcada.

1. Extraia o ZIP (se for o caso) e dê duplo clique em **`INICIAR.bat`**.
2. Na primeira vez ele cria o `.venv`, instala as dependências e baixa o
   MariaDB portátil (~95 MB) dentro da pasta do projeto.
3. O aplicativo abre sozinho. Use **`ENCERRAR.bat`** para desligar o banco
   local e **`API.bat`** para subir a API HTTP em `http://127.0.0.1:8000/`.

Os arquivos `.venv`, `.localdb` e `.env` ficam na pasta do projeto e não são
versionados. Para ver cada etapa sem abrir a janela:

```bat
INICIAR.bat --preparar
```

Para testar a interface sem baixar banco nem dados reais:

```bat
INICIAR.bat demo
```

Detalhes de backup, portas e problemas comuns estão no
[COMO-USAR.md](COMO-USAR.md) e no [README](README.md#solução-de-problemas).

## Opção 3 — Gerar o instalador ou o executável

Para gerar o instalador você mesmo, instale o Python 3.11+ e o
[Inno Setup 6](https://jrsoftware.org/isdl.php). Depois, na raiz do projeto:

```bat
build_instalador.bat
```

O script prepara o `.venv`, instala `requirements-dev.txt` e executa
`tools/build_instalador.py`, que:

1. empacota o aplicativo com PyInstaller em `dist\Corrupoliticos\`;
2. compila `installer\Corrupoliticos.iss` com o Inno Setup;
3. grava `dist\instalador\Corrupoliticos-Setup-1.0.0.exe` e o
   `SHA256SUMS.txt`.

Opções úteis:

```bat
python tools/build_instalador.py --apenas-exe
python tools/build_instalador.py --apenas-instalador
build.bat
```

- `--apenas-exe` gera somente a pasta portátil `dist\Corrupoliticos\`.
- `--apenas-instalador` reutiliza o executável já gerado e recompila só o
  instalador.
- `build.bat` gera apenas o executável portátil (sem precisar do Inno Setup).
- O GitHub Actions também gera o instalador a cada tag `v*` pelo workflow
  `.github/workflows/release.yml`; o resultado é anexado à Release com o
  `SHA256SUMS.txt`.

O executável portátil também aceita `--local`, `--demo` e `--api`:

```bat
dist\Corrupoliticos\Corrupoliticos.exe --local
dist\Corrupoliticos\Corrupoliticos.exe --demo
```

## Controle do banco local pela linha de comando

O executável empacotado e o `run.py` aceitam os mesmos subcomandos do
`src.localdb`:

```bat
python run.py --localdb status
python run.py --localdb stop
dist\Corrupoliticos\Corrupoliticos.exe --localdb stop
```

No código-fonte, os atalhos `localdb.bat start|stop|status|reset|shell` também
funcionam.

## Solução de problemas comuns

| Problema | O que fazer |
|---|---|
| SmartScreen bloqueia o instalador | Clique em **Mais informações → Executar assim mesmo** ou compile o instalador você mesmo. |
| Primeira abertura demora | É o download do MariaDB portátil (~95 MB) e a inicialização do banco; aguarde alguns minutos. |
| Porta 3307 ocupada | Feche o outro programa/instância do Corrupoliticos ou use o modo código-fonte com `set LOCALDB_PORT=3310`. |
| Download do MariaDB falhou | Verifique a internet/proxy e abra o aplicativo novamente; o download é retomado do zero. |
| Sincronização lenta | Normal na primeira vez (centenas de deputados e anos). Comece por um único ano. |
| Erros inesperados | Consulte `%LOCALAPPDATA%\Corrupoliticos\logs`. |
| Atualização com o app aberto | Feche o aplicativo (e, se necessário, use **Parar banco local**) e execute o instalador novamente. |
| Quero apagar tudo | Desinstale, execute **Parar banco local** e apague as duas pastas indicadas na seção de desinstalação. |
