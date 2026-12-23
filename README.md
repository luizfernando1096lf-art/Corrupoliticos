# Corrupoliticos — Transparência Parlamentar

[![CI](../../actions/workflows/ci.yml/badge.svg)](../../actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/luizfernando1096lf-art/Corrupoliticos?sort=semver)](https://github.com/luizfernando1096lf-art/Corrupoliticos/releases/latest)
[![Licença: MIT](https://img.shields.io/badge/licen%C3%A7a-MIT-yellow.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB.svg?logo=python&logoColor=white)](https://www.python.org/downloads/)
[![Plataforma: Windows](https://img.shields.io/badge/plataforma-Windows-0078D6.svg?logo=windows&logoColor=white)](#requisitos)

Aplicativo desktop para Windows que reúne, organiza e visualiza as despesas
parlamentares da **Câmara dos Deputados** e do **Senado Federal**, usando
exclusivamente as APIs e os arquivos oficiais de dados abertos.

O programa baixa os dados para um banco **MySQL**, permite filtrar por nome,
cargo, partido, estado e período, gera rankings e análises por tipo de gasto e
exporta os resultados para **CSV** e **Excel**.

> **Instalar no Windows (jeito mais fácil):** baixe o instalador mais recente
> em [Releases](https://github.com/luizfernando1096lf-art/Corrupoliticos/releases/latest).
> Não precisa de Python, MySQL nem administrador. O guia completo está em
> [INSTALACAO.md](INSTALACAO.md).

![Visão Geral](docs/ui_dashboard.png)

## Índice

- [Início rápido](#início-rápido)
- [Recursos](#recursos)
- [Requisitos](#requisitos)
- [Instalação](#instalação)
  - [Instalador para Windows (recomendado)](#instalador-para-windows-recomendado)
  - [Rodando direto do código-fonte](#rodando-direto-do-código-fonte)
  - [Instalação manual (desenvolvimento)](#instalação-manual-desenvolvimento)
- [MySQL portátil (sem instalação)](#mysql-portátil-sem-instalação)
- [Configuração do MySQL](#configuração-do-mysql)
- [Execução](#execução)
- [Sincronização dos dados](#sincronização-dos-dados)
- [Auditoria automática](#auditoria-automática)
  - [Regras e limiares](#regras-e-limiares)
  - [Aba Cruzamentos](#aba-cruzamentos)
  - [Enriquecimento por CNPJ](#enriquecimento-por-cnpj)
  - [Nome civil dos parlamentares](#nome-civil-dos-parlamentares)
  - [API pública e interface web](#api-pública-e-interface-web)
  - [Análise assistida por IA (opcional)](#análise-assistida-por-ia-opcional)
- [Fontes oficiais e regras de negócio](#fontes-oficiais-e-regras-de-negócio)
- [Telas](#telas)
- [Estrutura do projeto](#estrutura-do-projeto)
- [Testes](#testes)
- [Gerar o executável e o instalador](#gerar-o-executável-e-o-instalador)
- [Solução de problemas](#solução-de-problemas)
- [Contribuição](#contribuição)
- [Segurança](#segurança)
- [Licença](#licença)
- [Aviso](#aviso)

## Início rápido

1. Baixe ou clone o repositório e dê **duplo clique em `INICIAR.bat`**.
2. Na primeira vez ele cria o `.venv`, instala as dependências e baixa o
   MariaDB portátil (~95 MB) — alguns minutos, só na primeira vez.
3. O aplicativo abre. Vá em **Sincronização**, marque os anos e clique em
   **Sincronizar**. A janela de preparação fecha sozinha.
4. Feche a janela ao terminar. Para desligar o banco depois, use
   **`ENCERRAR.bat`**.

No GitHub, use **Code → Download ZIP** (ou `git clone`) e descompacte antes de
executar. O `.venv/`, o `.localdb/` e o `.env` são criados no seu computador e
ficam fora do controle de versão.

O passo a passo completo, incluindo backup e problemas comuns, está em
[COMO-USAR.md](COMO-USAR.md).

## Recursos

- **Visão Geral**: total gasto, média por parlamentar, maior gasto individual,
  número de notas fiscais, Top 10 com foto e gráfico de rosca por categoria.
- **Parlamentares**: busca combinada por nome, cargo, partido, UF e período,
  ordenação por total, notas ou média por nota, e exportação dos resultados.
- **Perfil do parlamentar**: histórico mensal, distribuição por categoria,
  maiores fornecedores e lista completa de despesas com valor de face, glosa e
  valor restituído.
- **Tipos de Gasto**: ranking de quem mais gastou em cada categoria e os
  fornecedores mais contratados, com período configurável.
- **Sincronização**: configuração do MySQL, teste de conexão, escolha de anos e
  fontes, progresso em tempo real, cancelamento e gravação idempotente (upsert).
- **Auditoria**: trinta e uma regras automáticas (documento repetido, duplicidade no
  mesmo dia, valores atípicos, concentração de fornecedor, recorrência mensal,
  documentação ausente, fornecedor sem CNPJ, glosa elevada e dezesseis cruzamentos
  de documento, data, valor, trecho de voo, passageiro, cadastro do fornecedor e
  sanções), prioridades
  por parlamentar, fornecedores compartilhados, aba **Cruzamentos**, rastreamento
  na web de cada nota, alertas proativos, exportação e análise assistida por IA
  opcional.
- **Valores da nota**: o aplicativo guarda o **valor de face**, o **valor
  glosado** e o **valor efetivamente restituído**. Totais, rankings e limites
  de valor usam o restituído; a glosa aparece no perfil, na exportação, nos
  indícios e na regra de glosa elevada.
- **Dados de voo**: para passagens aéreas, o perfil mostra **passageiro,
  trecho, voo, localizador e data de embarque** quando a casa publica esses
  dados. A Câmara os publica no CSV anual da cota; o Senado, no campo
  `DETALHAMENTO` da CEAPS. Se o comprovante não foi publicado, o painel avisa
  em vez de abrir uma página vazia.
- **Modo demonstração** (`--demo`): dados fictícios para conhecer a interface
  sem MySQL e sem internet, inclusive casos-controlados que disparam as trinta e uma
  regras de auditoria e a aba **Cruzamentos**. A interface deixa claro que são
  dados fictícios.

## Requisitos

- Windows 10/11 (o código também roda em Linux/macOS com Python e Qt).
- Python **3.11+** (testado com 3.13).
- MySQL **8.0+** ou MariaDB **10.5+** — **opcional**: o projeto pode baixar e
  executar um MariaDB portátil sem instalar nada (veja a próxima seção).
- Conexão com a internet durante a sincronização (e no primeiro uso do banco
  portátil).
- Cerca de 1,5 GB livres para o `.venv` e o banco portátil no primeiro uso.

## Instalação

Há três caminhos. O guia passo a passo, com requisitos, atualização,
desinstalação e onde ficam os dados, está em [INSTALACAO.md](INSTALACAO.md).

### Instalador para Windows (recomendado)

Para quem só quer usar o programa, baixe o instalador mais recente na página de
[Releases](https://github.com/luizfernando1096lf-art/Corrupoliticos/releases/latest)
(`Corrupoliticos-Setup-1.0.0.exe`) e dê duplo clique. O instalador:

- é **por usuário** (não pede administrador) e instala em
  `%LOCALAPPDATA%\Programs\Corrupoliticos`;
- não exige Python, MySQL nem MariaDB;
- cria atalhos no Menu Iniciar e, opcionalmente, na Área de Trabalho;
- abre o aplicativo com o banco local portátil (`--local`), que baixa o
  MariaDB (~95 MB) na primeira execução;
- inclui **Parar banco local**, que executa `Corrupoliticos.exe --localdb stop`
  (o mesmo subcomando disponível em `python run.py --localdb stop`).

O instalador não é assinado digitalmente; por isso o Windows SmartScreen pode
pedir **Mais informações → Executar assim mesmo**. Confira o SHA-256 com o
`SHA256SUMS.txt` da Release se quiser validar o download.

Para usar um MySQL/MariaDB próprio, abra o atalho
**Corrupoliticos (MySQL próprio)**. A desinstalação preserva o banco local em
`.localdb`; a seção de desinstalação do [INSTALACAO.md](INSTALACAO.md) explica
como apagar tudo.

### Rodando direto do código-fonte

Se você baixou o código (clone ou ZIP), o jeito mais simples é usar o
iniciador, que faz tudo sozinho (venv, dependências, `.env` e banco portátil).
É necessário ter **Python 3.11+** instalado:

```bat
INICIAR.bat
```

Para preparar o ambiente sem abrir a janela (útil para conferir problemas):

```bat
INICIAR.bat --preparar
```

### Instalação manual (desenvolvimento)

Se preferir controlar cada etapa:

```bat
cd C:\caminho\para\Corrupoliticos
python -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt
copy .env.example .env
```

Edite o `.env` com os dados do seu MySQL. Se preferir, pule esta etapa: na
primeira execução o aplicativo abre uma janela para configurar a conexão e
salva os dados em `%LOCALAPPDATA%\Corrupoliticos\config.env`. O
`requirements-dev.txt` inclui as dependências de execução, os testes e o
empacotamento (PyInstaller).

## MySQL portátil (sem instalação)

Se você não tem MySQL instalado, o projeto baixa um **MariaDB oficial
portátil** para a pasta `.localdb\` e o executa em `127.0.0.1:3307`. Nada é
instalado como serviço do Windows e nada é gravado fora do diretório do
projeto.

```bat
python run.py --local
```

Na primeira execução, o comando:

1. baixa o ZIP oficial do MariaDB (~95 MB);
2. extrai o servidor em `.localdb\server`;
3. inicializa os dados em `.localdb\data`;
4. sobe o servidor em `127.0.0.1:3307`;
5. cria o banco `corrupoliticos` e abre o aplicativo.

As execuções seguintes apenas reutilizam o servidor já instalado. O banco
portátil usa `root` sem senha e escuta somente em `127.0.0.1` — é destinado a
uso local, não exponha essa porta na rede. Quem usa o `INICIAR.bat` não precisa
rodar nada disso: o próprio iniciador sobe o banco.

Comandos de manutenção (equivalentes com `python -m src.localdb ...`):

```bat
localdb.bat setup       # baixa e inicializa o servidor
localdb.bat start       # sobe o servidor (inicializa se necessário)
localdb.bat status      # mostra estado, versão e bancos
localdb.bat stop        # desliga o servidor
localdb.bat reset       # apaga os dados locais e reinicializa
localdb.bat shell       # abre o cliente SQL no banco do projeto
localdb.bat write-env   # grava DB_PORT=3307 etc. no .env
ENCERRAR.bat            # desliga o banco com aviso na tela
```

- Os dados ficam em `.localdb\data`. Para backup, pare o servidor e copie a
  pasta `.localdb` inteira (cerca de 500 MB, incluindo o servidor).
- O ZIP baixado fica em `.localdb\download` e pode ser apagado depois da
  extração; o `setup` baixa novamente se precisar.
- Para usar outra porta: `set LOCALDB_PORT=3310` antes de executar os comandos.
- `--local` tem prioridade sobre o `.env` e sobre o `config.env` salvo pela
  interface.
- O primeiro download precisa de internet; depois o modo local funciona
  offline.
- Se você já possui MySQL instalado, ignore esta seção e use o modo normal.

## Configuração do MySQL

Com um usuário administrador, crie o banco e um usuário dedicado:

```sql
CREATE DATABASE IF NOT EXISTS corrupoliticos
  CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;

CREATE USER IF NOT EXISTS 'corrupoliticos'@'localhost'
  IDENTIFIED BY 'sua-senha-forte';

GRANT ALL PRIVILEGES ON corrupoliticos.* TO 'corrupoliticos'@'localhost';
FLUSH PRIVILEGES;
```

Variáveis aceitas no `.env`:

| Variável | Padrão | Descrição |
|---|---|---|
| `DB_HOST` | `127.0.0.1` | Host do MySQL |
| `DB_PORT` | `3306` | Porta |
| `DB_USER` | `root` | Usuário |
| `DB_PASSWORD` | *(vazio)* | Senha |
| `DB_NAME` | `corrupoliticos` | Nome do banco |
| `HTTP_TIMEOUT` | `45` | Tempo limite por requisição (s) |
| `RATE_LIMIT_INTERVAL` | `0.22` | Intervalo mínimo entre requisições (s) |
| `PHOTO_CACHE_DIR` | `%LOCALAPPDATA%\Corrupoliticos\photos` | Cache das fotos |
| `LOG_DIR` | `%LOCALAPPDATA%\Corrupoliticos\logs` | Logs da aplicação |
| `AI_API_KEY` / `OPENAI_API_KEY` | *(vazio)* | Chave do provedor de IA (opcional) |
| `AI_BASE_URL` | `https://api.openai.com/v1` | Endpoint compatível com OpenAI |
| `AI_MODEL` | `gpt-4o-mini` | Modelo usado na análise |
| `AI_TIMEOUT` | `60` | Tempo limite da chamada de IA (s) |
| `CORRUPOLITICOS_CONFIG` | — | Caminho alternativo do arquivo de configuração |

**Precedência:** `.env` da raiz é carregado primeiro; o arquivo
`%LOCALAPPDATA%\Corrupoliticos\config.env` (gravado pela tela de sincronização)
tem prioridade sobre ele. Variáveis já definidas no ambiente do Windows também
são respeitadas.

O aplicativo cria o banco (quando o usuário tem permissão) e aplica o
`schema.sql` automaticamente. Para criar as tabelas manualmente:

```bat
mysql -u root -p -e "CREATE DATABASE IF NOT EXISTS corrupoliticos CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
mysql -u root -p corrupoliticos < schema.sql
```

### Tabelas

- `parlamentares` — deputados e senadores, com `fonte` (`camara`/`senado`) e
  `id_externo` únicos.
- `categorias_gasto` — descrição original de cada casa e a categoria
  normalizada correspondente.
- `despesas` — notas fiscais com valor de face, glosa, valor restituído,
  fornecedor, documento e `hash_unico` (SHA-256) que garante upsert idempotente.
  A glosa fica fora do hash: revisão de glosa atualiza a mesma linha. As colunas
  `passageiro`, `trecho`, `localizador`, `voo`, `data_voo` e `detalhe_voo`
  guardam os dados do bilhete publicados pela fonte e também ficam fora do hash.
- `fornecedores` — cadastro complementar por CNPJ (razão social, município,
  UF, situação, data de abertura, CNAE, capital social, contatos), usado pelos
  cruzamentos de local, de empresa recém-aberta e de atividade econômica. É
  opcional e preenchido por enriquecimento.
- `fornecedores_socios` — quadro societário informado pela Receita (nome e
  qualificação), usado pela regra de **sócio de parlamentar em fornecedor** e
  pelo grafo de vínculos. Também é opcional.
- `sincronizacoes` — histórico/auditoria de cada execução.

## Execução

No instalador, o atalho principal já abre o aplicativo em modo local
(`--local`) e o atalho **Parar banco local** desliga o MariaDB portátil. A
partir do código-fonte, use o iniciador (prepara venv, dependências e banco):

```bat
INICIAR.bat              # modo local (recomendado)
INICIAR.bat demo         # dados fictícios, sem banco
ENCERRAR.bat             # desliga o banco local
```

Equivalentes manuais:

```bat
python run.py            # usa o MySQL do .env/config.env
python run.py --local    # sobe o MySQL portátil do projeto e abre
python run.py --demo     # interface com dados fictícios, sem banco
python run.py --localdb status   # status do banco portátil (stop, start, reset...)
```

Sem conexão válida, a janela de configuração do banco é exibida. Depois de
conectar, use **Sincronização** para baixar os dados.

## Sincronização dos dados

Na tela **Sincronização**:

1. Informe host, porta, usuário, senha e banco; use **Testar conexão**.
2. Marque os anos desejados (2023 a 2026, mais o ano corrente).
3. Escolha as fontes: Câmara, Senado ou ambas.
4. Inicie a sincronização e acompanhe o progresso; é possível cancelar.

Cada nota fiscal recebe um `hash_unico` estável. Rodar a sincronização novamente
**atualiza** registros existentes em vez de duplicá-los, então é seguro repetir
o processo para corrigir ou complementar dados.

Os conectores seguem as boas práticas de acesso às APIs públicas:

- paginação completa por `links[rel=next]` (Câmara);
- limite de requisições e espera entre chamadas;
- retry com backoff exponencial para timeouts, `429`, `5xx` e falhas de rede;
- respeito ao cabeçalho `Retry-After`;
- cancelamento cooperativo durante downloads e coletas;
- tolerância a downloads interrompidos no CSV anual do Senado.

A primeira sincronização completa pode levar bastante tempo, pois são
centenas de deputados multiplicados pelos anos escolhidos, além do CSV anual
de cada senador. Ao sincronizar a Câmara, o aplicativo também baixa uma vez por
ano o CSV de passagens para completar passageiro e trecho; bancos antigos podem
ser completados sem nova coleta com:

```bat
python tools/enriquecer_voos.py --fonte ambos
```

## Espaço em disco dos comprovantes

Antes de baixar os PDFs para cruzar com IA, dá para dimensionar o volume sem
gravar nada. A ferramenta amostra os links por tipo, mede o tamanho real via
HTTP e extrapola para todos os links únicos:

```bat
python -m src.localdb start
python tools/estimar_documentos.py --ano 2026 --amostra 300 --json estimativas/estimativa-2026.json
python -m src.localdb stop
```

Ela separa três situações:

- **PDF direto**: `application/pdf`, medido por `Content-Length` ou `Range`;
- **portal NFC-e**: a Câmara devolve uma página HTML que redireciona para o
  portal da SEFAZ do estado do fornecedor. O comportamento varia por estado:
  captcha (DF, SC), JavaScript (RS, RJ), página DANFE (PR, BA) ou XML (PE).
  Não há como baixar esses comprovantes de forma confiável em massa;
- **sem digitalização**: `HTTP 204`, quando a casa não publicou o comprovante.

Medição de 14/11/2026 (2026 ainda incompleto):

| Fonte | Links únicos | PDFs estimados | Tamanho bruto |
|---|---|---|---|
| Câmara (PDF) | 64.732 | 64.516 | 19,65 GB |
| Câmara (portal NFC-e) | 49.074 | 0 | não arquivável |
| Senado | 16.626 | 15.019 | 8,83 GB |
| **Total** | **130.432** | **79.535** | **28,48 GB** |

Faixa de confiança de 95%: **24,7 a 32,7 GB**. Para 2025 completo, a mesma
medição dá **33,8 GB** (106.598 PDFs). Somando os dois anos: **~62 GB brutos**.

Com texto extraído, embeddings e pico de OCR, reserve **~42 GB livres para
2026** ou **~92 GB para 2025+2026** (o pico durante o OCR chega a ~59 GB e
~133 GB, respectivamente, se as imagens não forem apagadas). Projetando 2026
fechado, o volume bruto fica em **~39 GB**. Os JSONs completos ficam em
`estimativas/`.

As notas de portal NFC-e continuam úteis para a auditoria mesmo sem o PDF:
valor, data, fornecedor e CNPJ já estão no banco. O PDF só é necessário para
conferir a descrição item a item.

## Auditoria automática

A tela **Auditoria** cruza as notas já sincronizadas e sinaliza padrões que
fogem do comportamento observado. O objetivo é **priorizar a fiscalização**,
não provar irregularidade: todo resultado é um **indício** que precisa ser
conferido na documentação oficial.

### Regras e limiares

| Regra | O que procura | Severidade |
|---|---|---|
| Documento fiscal repetido | Mesmo documento, CNPJ, data e valor em mais de uma nota | Alta quando envolve parlamentares diferentes; média nos demais casos |
| Duas notas iguais no mesmo dia | Mesmo parlamentar, CNPJ, data e valor, com números de documento distintos | Média |
| Valor fora do padrão | Nota acima da média da categoria + 4 desvios-padrão, com amostra mínima de 30 notas | Média (alta quando z ≥ 8) |
| Concentração em um fornecedor | Um fornecedor com 40% ou mais dos gastos do parlamentar, ao menos 8 notas e R$ 20 mil | Média |
| Recorrência mensal | Mesmo valor exato para o mesmo fornecedor em 6 ou mais meses distintos | Baixa |
| Alto valor sem documento | Nota de R$ 1 mil ou mais sem número do documento fiscal | Média |
| Fornecedor sem CNPJ/CPF | Nota de R$ 2 mil ou mais sem CNPJ/CPF do fornecedor | Baixa |
| Mesmo documento com valores diferentes | Mesmo documento, CNPJ e data com mais de um valor; alta quando atinge parlamentares diferentes | Média / Alta |
| Notas quase idênticas no mesmo dia | Mesmo parlamentar e CNPJ no mesmo dia, com valores distintos e diferença de até 5%, a partir de R$ 200 | Média |
| Várias notas no mesmo dia para o mesmo fornecedor | Três ou mais notas com documentos distintos no mesmo dia, somando R$ 1 mil ou mais | Média / Alta a partir de R$ 5 mil |
| Fornecedores em locais diferentes no mesmo dia | Mesmo parlamentar e data com fornecedores de ao menos duas UFs no cadastro, duas notas e R$ 1 mil | Média (alta com 3+ UFs) |
| Fornecedor aberto há pouco tempo | Nota de R$ 1 mil ou mais para CNPJ aberto há menos de 180 dias | Média (alta se até 90 dias e R$ 5 mil) |
| Glosa elevada na nota | Glosa de R$ 500 ou mais e 25% ou mais do valor de face; nota integralmente glosada entra a partir de R$ 200 | Média (alta se glosa de R$ 5 mil ou mais e 50% ou mais) |
| Mesmo documento em parlamentos diferentes | Mesmo documento, CNPJ, data e valor em notas de mais de um parlamentar; gera um indício para cada perfil | Alta |
| Passageiro recorrente fora do parlamentar | Mesmo passageiro (nome aproximado) em 5 ou mais notas do gabinete, somando R$ 5 mil | Média (alta se compartilhado entre parlamentares ou 10 notas / R$ 20 mil) |
| Fornecedor com situação cadastral irregular | CNPJ baixado, inapto, suspenso ou nulo no cadastro público | Média |

### Valor de face, glosa e restituído

Cada despesa guarda três valores:

- **Valor de face** — total do documento fiscal (`valor_documento`).
- **Glosa** — parte que a casa não aceitou na conferência e, portanto, não
  restituiu (`valor_glosa`). `NULL` significa **não informado**, e não zero.
- **Restituído** — o que efetivamente foi reembolsado ao parlamentar
  (`valor_liquido`, gravado em módulo).

A Câmara publica o campo `valorGlosa`; quando ele não vem na resposta, o
aplicativo deriva a glosa de `valor de face − valor líquido`. O CSV do Senado
traz apenas `VALOR_REEMBOLSADO`: nesse caso a glosa fica **não informada**
(NULL), e a regra de glosa elevada só alcança notas da Câmara. Na interface,
`—` significa **não informada** e `R$ 0,00` significa **informada sem glosa**;
as duas situações não são equivalentes e não são tratadas como zero.

**Glosa não é irregularidade.** Ela pode ser ajuste de valor, falta de
comprovante ou despesa não enquadrada na CEAP. O indício pede o motivo
registrado e o comprovante, sem concluir má-fé.

Cada indício vale **20 pontos** (alta), **10** (média) ou **4** (baixa). A soma
é limitada a 100 e gera os níveis **Crítico** (60+), **Alto** (30–59),
**Atenção** (10–29) e **Baixo** (menos de 10). O valor citado soma os valores
dos indícios e pode ter sobreposição entre regras. A aba
**Fornecedores compartilhados** lista CNPJs usados por 5 ou mais parlamentares
com pelo menos 10 notas — compartilhar fornecedor é comum e legal, mas ajuda a
cruzar vínculos e comparar preços.

### Aba Cruzamentos

As dezesseis regras que dependem de cruzar documento, data, valor, trecho de voo,
passageiro ou cadastro do fornecedor aparecem também na aba **Cruzamentos**, com
uma tabela própria e um painel de detalhes:

- **Mesmo documento reembolsado a mais de um parlamentar**: o mesmo documento,
  CNPJ, data e valor aparece em notas de parlamentares diferentes. Diferente de
  “documento fiscal repetido”, gera um indício para **cada** perfil envolvido,
  para que o cruzamento apareça no dossiê de todos. Documentos sem número útil
  (`S/N`, `SN`, `0`, `—`) ficam de fora, porque não identificam a nota.
- **Passageiro recorrente fora do nome do parlamentar**: o mesmo passageiro
  aparece em várias passagens pagas pelo gabinete. A comparação do nome é
  tolerante a nomes do meio, títulos (`Dr.`, `Junior`) e pequenas grafias. O
  aplicativo guarda o **nome civil completo** publicado pela casa (na Câmara,
  obtido no detalhe do deputado; no Senado, na própria listagem) e confere as
  iniciais do bilhete contra ele — por exemplo, `LUIZ E DE Q C DA F
  ALBUQUERQUE` corresponde a `LUIZ EDUARDO DE QUEIROZ CAMPOS DA FONTE
  ALBUQUERQUE`. Quando o cadastro ainda não tem o nome civil, nomes com duas ou
  mais iniciais soltas ficam fora do alerta. Ainda assim, só o nome é comparado.
  Pode ser assessor ou convidado em deslocamento autorizado - o alerta pede a
  autorização e o vínculo.
- **Fornecedor com situação cadastral irregular**: o CNPJ está baixado, inapto,
  suspenso ou nulo no cadastro público. A situação é a de **hoje**, não
  necessariamente a da data da nota; conferir a data e o motivo.
- **Mesmo documento com valores diferentes**: o mesmo número de documento, do
  mesmo CNPJ e na mesma data, aparece com valores distintos. Pode ser nota
  reapresentada com valor alterado, erro de digitação ou reembolso repetido.
- **Notas quase idênticas no mesmo dia**: mesmo parlamentar e fornecedor, mesma
  data, valores diferentes mas com diferença de até 5%.
- **Várias notas no mesmo dia para o mesmo fornecedor**: três ou mais notas com
  documentos distintos e soma relevante; exige conferir se os serviços são
  realmente separados.
- **Fornecedores em locais diferentes no mesmo dia**: usa a UF da **sede
  cadastrada** do fornecedor. A base oficial não informa hora nem local da
  prestação, então a UF é uma aproximação e não prova deslocamento.
- **Fornecedor aberto há pouco tempo**: cruza a data da nota com a data de
  abertura do CNPJ. Empresa nova é legal; o alerta pede conferência de
  idoneidade e capacidade operacional.
- **Concentração em grupo econômico**: soma matriz e filiais pela raiz do CNPJ
  (8 primeiros dígitos). Sem isso, a concentração se dilui entre CNPJs do mesmo
  grupo. Exige pelo menos dois CNPJs, oito notas e 40% dos gastos do
  parlamentar no recorte.
- **Documento reapresentado em outra data**: mesma nota (documento + CNPJ +
  valor) em datas diferentes, inclusive entre exercícios. É grave quando cruza
  anos ou parlamentares.
- **CNAE incompatível com a categoria**: compara a atividade principal do CNPJ
  (BrasilAPI) com o ramo esperado para a despesa. CNAEs genéricos de serviços
  (divisões 74 e 82) e fornecedores sem CNAE ficam de fora. O CNAE principal não
  prova irregularidade: a empresa pode atuar por atividade secundária.
- **Nota em UF diferente do trecho do voo**: cruza os aeroportos do bilhete
  (`BSB/GRU/BSB`) com as notas do mesmo parlamentar na data do embarque. Exclui
  as próprias passagens e a rubrica agregada de locomoção do Senado. A UF é a da
  sede do fornecedor, não o local da prestação.
- **Glosa recorrente no mesmo fornecedor**: compara a taxa de glosa do
  fornecedor com a da categoria. Exige três notas, duas com glosa, taxa de 25%
  ou mais, dez pontos acima da categoria e R$ 1.000 glosados. Só alcança a
  Câmara, que publica a glosa.
- **Sócio de parlamentar em fornecedor**: compara o nome completo dos sócios do
  CNPJ (BrasilAPI) com o nome dos parlamentares. Conta como parecido o nome
  normalizado igual (sem partículas como “de/da”) ou o nome menor inteiro
  contido, em sequência, no maior, com pelo menos dois tokens — comparar só o
  primeiro nome ou só o sobrenome geraria homônimos em série. O nome do próprio
  parlamentar da nota sempre vale; para os demais compradores do fornecedor, só
  nomes com três ou mais tokens, para um homônimo de duas palavras não inundar a
  lista. Homônimo é comum e a Receita não publica o CPF do sócio: o alerta pede
  conferência de CPF e de vínculo.
- **Sócio de fornecedor sancionado**: compara o nome completo dos sócios do CNPJ
  (QSA da BrasilAPI) com as pessoas físicas sancionadas no CEIS/CNEP, exigindo
  nome completo igual, sem partículas e com pelo menos dois tokens. O CPF do
  sócio **não** é comparado, porque o CPF da pessoa sancionada não é armazenado;
  por isso a severidade é sempre **média** e o indício recebe o selo **“Só o nome
  foi comparado”**. Sanção vigente no período das notas é citada antes da
  histórica; sanção posterior às notas não gera indício. Homônimo é comum — um
  sócio chamado como uma pessoa sancionada em outro estado pode não ser ela.
  O alerta pede conferência de CPF e de vínculo.
- **Fornecedor sancionado**: cruza o CNPJ da nota com as sanções importadas das
  planilhas públicas CEIS/CNEP. Sanção vigente no período das notas gera
  severidade **alta**; sanção que terminou antes das notas gera **média**
  (histórico); sanção posterior às notas não gera indício. Também aceita
  sanções consultadas pela API quando a chave está configurada.

Selecione uma linha para ver a evidência, a base legal genérica e a lista de
notas envolvidas. Os botões **Ver notas do cruzamento** e **Validar com IA**
abrem o perfil filtrado ou pedem um parecer estruturado sobre aquele indício
(com o mesmo consentimento da aba Análise assistida). Os pareceres ficam em
cache durante a sessão e são descartados quando o recorte é analisado de novo.

### Dossiê do parlamentar

O botão **Exportar dossiê (PDF)** monta um documento de conferência com:

- **Sumário executivo**: notas, valor restituído, valor de face, glosa e
  percentual glosado, total de indícios por severidade e as regras mais
  acionadas.
- **Fornecedores prioritários**: ranking explicável de 0 a 100. Cada ponto tem
  um motivo (sanção, situação cadastral, documento cruzado, sócio, glosa,
  sobrepreço, CNAE, concentração, fracionamento, vínculo, volume). A pontuação
  **ordena a conferência** e não é acusação; fornecedor sem CNPJ fica de fora
  porque não há como cruzar cadastro, sanção ou rede. Os cinco primeiros também
  aparecem no painel lateral do perfil, com o mesmo selo de prioridade e os
  fatores no tooltip.
- **Linha do tempo do recorte**: notas, restituído e glosa por mês.
- **Indícios e notas com indício**, com a regra acionada e o selo de confiança
  quando a identidade não foi confirmada.
- **Cobertura e limitações**: quantos CNPJs têm cadastro, quantas notas têm
  glosa informada, o aviso de que o Senado não publica glosa e de que a situação
  cadastral é um retrato do momento da consulta.
- **Checklist de conferência** e o rodapé de que indício automatizado não é
  prova.

### Rastreamento na web

Cada nota exibida no perfil do parlamentar e cada indício/cruzamento da aba
**Auditoria** têm o botão **Rastrear na web**. Ele não conclui nada; monta um
roteiro de verificação:

- **Consultas externas** prontas para abrir no navegador: Google (CNPJ +
  fornecedor, número do documento, contratos em sites `.gov.br`, sanções,
  doações), Portal da Transparência, Diário Oficial da União, Receita Federal,
  Google Notícias e JusBrasil.
- **Exposição do fornecedor** no recorte sincronizado: total recebido, número de
  notas e de parlamentares, período e principais categorias.
- **Conferência cadastral** do CNPJ via BrasilAPI (situação, data de abertura,
  CNAE, capital social, natureza jurídica, porte, endereço e quadro de sócios),
  comparando o cadastro com a nota: situação baixada, CNPJ aberto depois da
  nota, UF/município divergentes, CNAE incompatível com a categoria, razão
  social diferente e capital social baixo frente ao valor recebido.
- **Sanções públicas** do CNPJ: usa primeiro a base local importada do CEIS/CNEP
  (sem chave) e, se a chave `PORTAL_TRANSPARENCIA_API_KEY` estiver configurada,
  consulta também o Portal da Transparência ao vivo. O resultado alimenta as
  regras `fornecedor_sancionado` e `socio_sancionado`.
- **Rede de vínculos**: grafo interativo (HTML/vis.js) de parlamentares,
  fornecedores, sócios, endereços, telefones e e-mails, com detecção de
  sócio/endereço/telefone/e-mail compartilhados e capital social baixo frente
  ao volume recebido. Disponível no perfil e nos indícios.
- **Indícios desta nota** listados no rodapé do perfil e no rodapé da aba
  Auditoria.

A única chamada de rede envia o **CNPJ público** do fornecedor. Nenhum dado de
parlamentar, valor pago ou documento fiscal é transmitido. O resultado é um
roteiro de conferência, não uma prova de irregularidade.

### Alertas proativos

Página dedicada que registra sincronizações concluídas e **novos indícios/
cruzamentos** detectados após uma sync, com chave de deduplicação (não gera
duplicata). Permite marcar como lido e acompanhar o que mudou desde a última
análise. O contador de não lidos aparece no rodapé da barra lateral.

### Enriquecimento por CNPJ

As regras de local, de data de abertura, de atividade econômica, de sócio em
fornecedor e o grafo de vínculos dependem do cadastro público do CNPJ.
O comando abaixo consulta a BrasilAPI, grava o resultado nas tabelas
`fornecedores` e `fornecedores_socios` e pode ser repetido sem duplicar linhas:

```bat
python -m src.localdb start
python tools/enriquecer_fornecedores.py --todos
python tools/enriquecer_fornecedores.py --ano 2026 --valor-min 1000 --limite 300
python tools/enriquecer_fornecedores.py --refazer --limite 100
python tools/enriquecer_fornecedores.py --cnpj 11222333000181 --dry-run
python -m src.localdb stop
```

- `--todos` percorre **todos** os CNPJs pendentes e ignora `--limite`; sem ele,
  o padrão é 300 por execução. O comando pode ser interrompido e retomado: cada
  lote já gravado permanece e a próxima execução continua de onde parou.
- `--workers N` faz consultas simultâneas, cada uma com conexão própria. A
  BrasilAPI aplica limite de uso e responde **HTTP 429** em rajadas; na prática,
  uma thread com intervalo de 0,15 s a 0,3 s é mais estável. Depois de 8 erros
  429 seguidos, a execução para com o motivo registrado em vez de insistir.
- **Política de nova consulta:** CNPJ não encontrado (HTTP 404) fica 90 dias sem
  ser reconsultado; erros temporários (timeout, 429) voltam na próxima execução;
  `--refazer` ignora as duas regras.
- Só CNPJ de 14 dígitos entra na consulta. CPF de pessoa física **não** é
  consultado nem gravado. CNPJ com dígito verificador inválido (por exemplo,
  `00000000000010`) recebe um marcador e não consome consultas novamente.
- Sócios são gravados depois do lote de fornecedores, porque a tabela de sócios
  referencia o CNPJ do fornecedor.

A **Central de Sincronização** tem o cartão **Cadastro de fornecedores**, que
mostra a cobertura do recorte (CNPJs com cadastro sobre o total, já consultados,
com data de abertura e sem cadastro), inicia o enriquecimento em segundo plano e
permite cancelar sem perder o que já foi gravado.

### Nome civil dos parlamentares

A lista de deputados da Câmara publica só o nome de urna. O nome civil completo,
que os bilhetes aéreos costumam abreviar, é obtido no detalhe de cada deputado e
gravado em `parlamentares.nome_civil`. A sincronização faz isso automaticamente
para quem ainda não tem o campo; para completar uma base já existente sem
sincronizar tudo:

```bat
python -m src.localdb start
python tools/enriquecer_nomes_civis.py --dry-run
python tools/enriquecer_nomes_civis.py
python -m src.localdb stop
```

O comando consulta apenas os pendentes e pode ser repetido. O Senado já informa
o nome completo na listagem, então a fonte Senado só precisa de uma nova
sincronização se os senadores ainda estiverem sem o campo. O nome civil é usado
pela regra de passageiro recorrente e fica disponível para os demais cruzamentos.

A cobertura real não chega a 100%: muitos CNPJs das bases da Câmara e do Senado
retornam **404 genuíno** na BrasilAPI (confirmado também na MinhaReceita), por
serem empresas baixadas, documentos antigos ou números de preenchimento. Em
amostras reais, a cobertura fica na faixa de **30% a 60%** dos CNPJs do recorte,
o que já ativa as regras e o grafo para boa parte dos fornecedores relevantes. A
aba **Cruzamentos** e o cartão da sincronização mostram a cobertura do recorte.

Sem enriquecimento, o aplicativo analisa normalmente, mas as regras de UF, de
abertura, de CNAE e de sócio ficam limitadas aos CNPJs já consultados. A consulta
envia apenas o CNPJ público do fornecedor; nenhum dado de parlamentar ou nota é
transmitido.

### Sanções públicas (CEIS e CNEP)

O aplicativo importa as **planilhas oficiais** de sanções do Portal da
Transparência, sem chave de API:

```bat
python -m src.localdb start
python tools/importar_sancoes.py
python tools/importar_sancoes.py --dataset ceis
python tools/importar_sancoes.py --data 20261116 --json resumo.json
python tools/importar_sancoes.py --dataset cnep --arquivo cnep.zip --dry-run
```

- **CEIS** (Cadastro de Empresas Inidôneas e Suspensas) e **CNEP** (Cadastro
  Nacional de Empresas Punidas) são baixados como ZIP com CSV separado por `;` e
  codificação latin-1. A importação **substitui** os registros daquela fonte, de
  forma idempotente; `--dry-run` baixa e interpreta sem gravar.
- **Pessoas jurídicas** vão para `fornecedores_sancoes`, indexadas pelo CNPJ, e
  alimentam a regra `fornecedor_sancionado`.
- **Pessoas físicas** vão para `sancoes_pessoas`. O **CPF não é gravado**: o
  cruzamento com sócios usa apenas o nome completo, por isso a regra
  `socio_sancionado` é sempre de severidade média e traz o selo “Só o nome foi
  comparado”. O alerta não conclui nada; pede conferência de CPF, identidade e
  vínculo.
- **Vigência importa:** sanção vigente no período das notas é mais forte do que
  sanção já encerrada. Sanção que começa **depois** da última nota do recorte não
  gera indício, porque o pagamento é anterior à punição.
- **CEPIM** (entidades privadas sem fins lucrativos impedidas) respondeu HTTP 403
  nos padrões de URL testados. Fica disponível apenas por `--arquivo`, quando o
  usuário já tiver o CSV baixado manualmente.
- A **Central de Sincronização** tem o cartão **Sanções públicas**, com a
  cobertura por fonte (CEIS/CNEP, pessoas físicas e jurídicas, CNPJs marcados,
  data da última importação) e o botão **Importar CEIS/CNEP** em segundo plano.

Sanção pública é um **fato registrado por um órgão**, não prova de irregularidade
na nota. O alcance da sanção (impedimento de contratar, multa, declaração de
inidoneidade), o órgão sancionador e o período precisam ser conferidos no
processo original.

### Preços públicos de referência

A regra **Sobrepreço em relação à mediana da categoria/UF** compara a nota com
as demais notas do mesmo recorte. Para dar uma segunda ordem de grandeza, o
aplicativo mantém um cache local de **preços praticados em compras públicas**
obtidos na API de Dados Abertos do **Compras.gov.br** (sem chave de acesso).

- **O que é coletado:** mediana do preço unitário por item CATSER, com
  winsorização p10–p90, quartis, amostra e período. A unidade mais frequente é
  usada para não misturar diárias, quilômetros e contratos inteiros.
- **Amostra mínima:** 8 observações para a referência ser usada no indício.
  Amostras menores ficam visíveis na tela, mas não entram na evidência.
- **Período padrão:** 24 meses. A coleta é explícita e pode ser repetida; a
  auditoria **nunca acessa a rede**, apenas o cache gravado em
  `precos_referencia`.
- **Quantidade implícita:** `valor da nota ÷ mediana unitária`. É quanto a nota
  compraria pelo preço mediano de compras públicas semelhantes. **Não é a
  quantidade comprovada da nota**, porque a CEAP/CEAPS não publica quantidade
  nem código de catálogo.
- **Limite metodológico:** a unidade do item público pode não ser a mesma da
  nota (por exemplo, contrato mensal de locação versus diária de hotel).
  Preço acima da mediana **não prova sobrepreço**: pode ser serviço
  diferenciado, urgência, localização ou erro de lançamento.
- **Categorias sem referência:** combustíveis, rubrica agregada do Senado,
  manutenção de escritório, material de escritório, telefonia, auxílio-moradia
  e “Outros” ficam de fora, com o motivo exibido na tela e na API. Comparar
  essas rubricas com um único item distorceria o resultado.

Para atualizar, abra **Sincronização → Abrir preços públicos → Atualizar
referências**. A mesma tela permite calcular a quantidade implícita de um valor
e abrir a consulta original. A rota `GET /api/precos` devolve o catálogo, o
cache e a lista de categorias sem referência.

Os filtros da tela (período, fonte, categoria, partido, UF, fornecedor, valor
mínimo, severidade e regra) valem tanto para a análise quanto para a
exportação em CSV/Excel. A aba **Análise assistida** sempre traz uma narrativa
automática local; a **Metodologia** abre a explicação completa das regras.

### API pública e interface web

O mesmo banco e a mesma auditoria podem ser consultados por HTTP, sem
dependências novas (a API usa apenas a biblioteca padrão do Python). É útil
para jornalistas, pesquisadores e planilhas.

```bat
API.bat                         REM abre em http://127.0.0.1:8000/
.venv\Scripts\python.exe -m src.api.server --port 8000
.venv\Scripts\python.exe -m src.api.server --demo --port 8000
.venv\Scripts\python.exe -m src.api.server --port 8000 --api-key MINHA_CHAVE
```

Também funciona pelo atalho principal: `python run.py --api --port 8000`.
No modo `--demo`, a API usa os dados fictícios e não acessa o MySQL. Com
`--api-key` (ou `API_KEY` no `.env`), todas as rotas de dados exigem
`?key=...` ou o header `X-API-Key`; `/`, `/health`, `/api/docs` e
`/api/regras` continuam públicos.

A interface web em `http://127.0.0.1:8000/` tem visão geral, busca de
parlamentares e fornecedores, auditoria filtrável, preços públicos de
referência, alertas e conferências. A documentação legível por máquina fica em
`/api/docs`.

![Interface web da API](docs/ui_api_web.png)

| Rota | Conteúdo |
|---|---|
| `/api/estatisticas` | Resumo do período, anos, filtros e alertas não lidos |
| `/api/parlamentares` | Lista com `q`, `cargo`, `partido`, `uf`, `ano`, `mes`, `categoria`, `ordenacao`, `limite`, `offset` |
| `/api/parlamentares/{id}` | Ficha do parlamentar |
| `/api/parlamentares/{id}/despesas` | Notas com face, glosa e restituído |
| `/api/parlamentares/{id}/indicios` | Auditoria restrita ao parlamentar |
| `/api/fornecedores` | Agregado por CNPJ; com `cnpj=` traz cadastro e resumo |
| `/api/fornecedores/{cnpj}` | Cadastro BrasilAPI e resumo das notas |
| `/api/auditoria` | Indícios e cruzamentos com os mesmos filtros da tela |
| `/api/alertas` | Alertas proativos (`nao_lidos=1`) |
| `/api/conferencias` | Status das conferências (`status=em_analise`) |
| `/api/precos` | Preços públicos de referência (`categoria=`) e cache local |
| `/api/regras` | Catálogo das 31 regras, limiares e base legal |
| `/api/docs` | Lista de rotas e aviso legal |

A API é **somente leitura** (não existe rota de escrita), devolve JSON em
UTF-8 e aceita CORS. Auditorias de um ano inteiro podem levar dezenas de
segundos na primeira chamada; o resultado fica em cache em memória por cinco
minutos para as consultas seguintes. Os indícios continuam sendo sinais para
conferência documental, não prova de irregularidade.

### Destaque das notas suspeitas

Cada indício carrega o conjunto de **notas fiscais que o sustentam** (ou que
formam o grupo analisado, no caso de concentração e recorrência); a coluna
**Notas** mostra quantas são. Na aba **Indícios**:

- selecione um indício e clique em **Ver notas do indício** (ou dê duplo
  clique) para abrir o perfil do parlamentar já no período analisado;
- o perfil marca essas notas com fundo colorido pela severidade, adiciona a
  coluna **INDÍCIO** e mostra um resumo com a quantidade e o valor envolvido;
- a caixa **Somente notas com indício** isola apenas as notas sinalizadas, e a
  nota clicada na Auditoria já abre selecionada;
- ao passar o mouse na coluna **INDÍCIO**, aparecem as regras acionadas para
  aquela nota; a exportação do perfil inclui essas informações.

O destaque cruza o relatório da Auditoria com as notas exibidas no perfil: um
documento repetido entre dois parlamentares aparece marcado no perfil de ambos.
Se o perfil for aberto por outra tela, o aplicativo refaz rapidamente a
auditoria apenas daquele parlamentar para destacar os padrões internos.

A aba **Cruzamentos** usa o mesmo destaque: o botão **Ver notas do cruzamento**
abre o perfil já filtrado nas notas daquele cruzamento, inclusive quando o
indício reúne notas de mais de um parlamentar. A coluna **Notas** mostra quantas
notas sustentam o cruzamento.

### Análise assistida por IA (opcional)

Sem chave configurada, a auditoria funciona integralmente e sem enviar nada
para a internet. Para habilitar a IA, defina `AI_API_KEY` (ou
`OPENAI_API_KEY`) no `.env`, opcionalmente `AI_BASE_URL`, `AI_MODEL` e
`AI_TIMEOUT`, e reabra o aplicativo. A tela mostra o provedor/modelo
configurado e exige que você **marque um consentimento** antes de enviar um
resumo dos indícios. A resposta é texto de apoio gerado por IA, com os mesmos
limites da análise local.

Na aba **Cruzamentos**, o botão **Validar com IA** envia apenas o indício
selecionado (regra, valores, documento, UF/município e data de abertura do
fornecedor) e pede uma resposta estruturada com parecer, confiança, motivos,
documentos a conferir e ressalva. O mesmo consentimento vale para as duas abas;
o parecer fica em cache na sessão. Nenhuma conclusão de crime ou ilegalidade é
aceita: a IA só ajuda a organizar a conferência documental.

### Limites importantes

- **Indício não é prova.** As regras apontam padrões; não afirmam crime,
  ilegalidade ou má-fé.
- Não há ingestão das regras oficiais completas da CEAP/CEAPS nem de tabelas
  de preços de referência. A expressão **“fora do permitido”** só pode ser
  afirmada após confronto com a norma vigente e o documento fiscal.
- Campos ausentes ou divergentes na origem afetam o resultado. Antes de
  qualquer cobrança pública, confirme a nota no portal oficial, ouça o
  parlamentar e registre o que foi esclarecido ou descartado.

## Fontes oficiais e regras de negócio

| Dado | Fonte |
|---|---|
| Deputados em exercício | `https://dadosabertos.camara.leg.br/api/v2/deputados` |
| Despesas (CEAP) | `https://dadosabertos.camara.leg.br/api/v2/deputados/{id}/despesas?ano=AAAA` |
| Passagens da Câmara (CSV anual) | `https://www.camara.leg.br/cotas/Ano-AAAA.csv.zip` |
| Senadores em exercício | `https://legis.senado.leg.br/dadosabertos/senador/lista/atual.json` |
| Despesas (CEAPS) | `https://www.senado.gov.br/transparencia/LAI/verba/despesa_ceaps_AAAA.csv` |

Observações importantes:

- A Câmara devolve `valorLiquido` negativo em algumas notas; o valor é gravado
  em módulo (positivo), como reembolso efetivo.
- A Câmara informa `valorGlosa`. Se o campo faltar, a glosa é derivada da
  diferença entre `valorDocumento` e o valor líquido (em módulo). A glosa fica
  fora do `hash_unico`, então uma revisão do valor glosado atualiza a mesma nota.
- O Senado **não** oferece endpoint JSON/XML de despesas por senador. A fonte
  oficial é o CSV anual da CEAPS (latin-1, separador `;`, cabeçalho na segunda
  linha), baixado inteiro e convertido.
- O CSV da CEAPS só publica `VALOR_REEMBOLSADO`: não há como saber a glosa.
  Por isso `valor_glosa` fica `NULL` (não informado), nunca `0`.
- Bancos criados por versões anteriores recebem a coluna `valor_glosa`
  automaticamente, mas as notas já gravadas continuam com glosa `NULL` até uma
  nova sincronização (ou reprocessamento) da fonte.
- O CSV da CEAPS não publica a URL do comprovante, apenas o `COD_DOCUMENTO`. O
  aplicativo monta o endereço oficial no portal do Senado
  (`https://www6g.senado.leg.br/transparencia/sen/download/ceaps/documento/{COD_DOCUMENTO - 2000000}`)
  quando o código está na faixa usada pelo portal (a partir de 2.000.001, série
  iniciada em 2015). Em anos anteriores o Senado normalmente não disponibiliza o
  comprovante digitalizado e o link fica ausente. Quando o documento existe no
  CSV mas não foi digitalizado, o portal responde HTTP 204 (página vazia); o
  dado continua válido, mas a nota não está disponível para leitura. Se a sua
  base já tinha despesas do Senado antes desta versão, sincronize novamente a
  fonte **Senado** para preencher os links.
- **Dados de voo.** A API da Câmara não devolve passageiro nem trecho, e
  `urlDocumento` costuma vir nulo nas notas `PASSAGEM AÉREA - SIGEPA`. Por isso
  a sincronização baixa também o CSV anual da cota, que publica
  `txtPassageiro`, `txtTrecho` e, em alguns casos, `urlDocumento`. O casamento
  é feito pelo número do documento/bilhete normalizado (a API usa
  `9572213579280`; o CSV pode usar `Bilhete: 9572213579280`). O Senado publica
  tudo no campo `DETALHAMENTO` (`Companhia Aérea`, `Localizador`,
  `Passageiros`, `Voo`, trecho e data).
- **Casamento conservador.** Documentos genéricos (`SN`, `S/N`, `NS`) ou com
  menos de três caracteres não são usados como chave, porque aparecem em notas
  de parlamentares diferentes. Se um mesmo documento aparecer para mais de um
  parlamentar, o nome do CSV precisa bater com o cadastro; caso contrário a
  nota não é completada. A URL que veio da API nunca é sobrescrita pelo CSV:
  isso evita trocar o comprovante de uma nota pelo de outra.
- **Cobertura dos detalhes.** Nem toda nota tem detalhe publicado. Em 2026, por
  exemplo, a maior parte das passagens da Câmara é SIGEPA e não aparece no CSV
  anual. Nesses casos o perfil mostra a nota e avisa que o documento/detalhe não
  foi publicado; nada é inferido. Para completar uma base já sincronizada sem
  refazer a coleta, use `python tools/enriquecer_voos.py --fonte ambos`.
- A CEAPS agrega locomoção, hospedagem e alimentação em uma única rubrica. Essa
  categoria é preservada como **“Locomoção, Hospedagem e Alimentação”** para não
  inflar artificialmente “Combustíveis” ou “Alimentação” ao comparar as casas.
- Senadores citados em anos antigos que não estão mais em exercício são
  cadastrados como registros históricos (`ativo = 0`) para que as despesas não
  sejam perdidas.
- Os dados são os publicados pelas próprias casas; eventuais inconsistências
  de origem são preservadas.

## Telas

A janela principal e os diálogos de perfil e de rastreamento abrem maximizados — o
layout da auditoria é largo e precisa da tela inteira para não comprimir filtros,
tabelas e rótulos de botões.

| Parlamentares | Tipos de Gasto |
|---|---|
| ![Parlamentares](docs/ui_parlamentares.png) | ![Tipos de Gasto](docs/ui_categorias.png) |

| Sincronização | Perfil do parlamentar |
|---|---|
| ![Sincronização](docs/ui_sincronizacao.png) | ![Perfil](docs/ui_perfil.png) |

| Preços públicos (diálogo) | Preços públicos (web) |
|---|---|
| ![Preços públicos](docs/ui_precos_dialog.png) | ![Preços públicos na web](docs/ui_precos.png) |

## Estrutura do projeto

```
Corrupoliticos/
├─ .github/                # CI, Release, templates de issue/PR e Dependabot
├─ .editorconfig           # estilo básico de edição
├─ .env.example            # modelo de configuração
├─ .gitattributes          # normalização de fim de linha e binários
├─ .gitignore              # segredos, dados locais e artefatos
├─ CODE_OF_CONDUCT.md      # código de conduta da comunidade
├─ CONTRIBUTING.md         # guia de contribuição
├─ LICENSE                 # licença MIT
├─ SECURITY.md             # política de segurança
├─ INSTALACAO.md           # guia de instalação (instalador, fonte e build)
├─ INICIAR.bat             # iniciador de duplo clique (venv + banco + app)
├─ API.bat                 # sobe a API HTTP e a interface web
├─ ENCERRAR.bat            # desliga o banco local
├─ COMO-USAR.md            # guia rápido do usuário
├─ run.py                  # ponto de entrada
├─ schema.sql              # esquema MySQL canônico
├─ requirements.txt        # dependências de execução
├─ requirements-dev.txt    # testes e empacotamento
├─ build.bat               # gera o .exe portátil com PyInstaller
├─ build_instalador.bat    # gera o executável e o instalador (Inno Setup)
├─ localdb.bat             # atalho para o MySQL portátil
├─ installer/
│  ├─ Corrupoliticos.iss   # script do Inno Setup (instalação por usuário)
│  └─ parar-banco.bat      # atalho instalado para desligar o MariaDB local
├─ assets/                 # ícone e SVGs do tema
├─ web/                    # interface web da API (HTML/JS)
├─ .localdb/               # gerado (ignorado): MariaDB portátil e dados
├─ .venv/                  # gerado (ignorado): ambiente virtual do projeto
├─ src/
│  ├─ config.py            # configuração e caminhos
│  ├─ localdb.py           # download/start/stop do MariaDB portátil
│  ├─ demo.py              # repositório fictício (--demo)
│  ├─ api/
│  │  ├─ http.py           # cliente resiliente, rate limit e paginação
│  │  ├─ server.py         # API HTTP read-only e interface web
│  │  ├─ camara.py         # deputados, despesas da CEAP e CSV anual de voos
│  │  ├─ senado.py         # senadores e CSV da CEAPS (inclui DETALHAMENTO)
│  │  ├─ models.py         # DTOs e hash de deduplicação
│  │  └─ categorias.py     # taxonomia e normalização
│  ├─ database/
│  │  ├─ connection.py     # banco, pool e aplicação do schema
│  │  └─ repository.py     # upserts e consultas analíticas
│  ├─ services/
│  │  ├─ sync_service.py   # orquestração do ETL e progresso
│  │  ├─ voos.py           # parsing de passageiro/trecho/voo das duas casas
│  │  ├─ fornecedores.py   # enriquecimento de CNPJ (BrasilAPI)
│  │  ├─ nomes_civis.py    # nome civil completo dos deputados (detalhe da Câmara)
│  │  ├─ sancoes_publicas.py # importação de CEIS/CNEP (planilhas oficiais)
│  │  ├─ portal_transparencia.py # cliente de sanções (chave opcional)
│  │  ├─ precos.py         # preços públicos de referência
│  │  ├─ rastreio.py       # rastreamento de uma nota em fontes públicas
│  │  └─ alertas.py        # alertas proativos
│  ├─ audit/
│  │  ├─ regras.py         # metadados, pontuação, filtros e narrativa
│  │  ├─ engine.py         # detecção das regras em SQL
│  │  ├─ local.py          # detecção em memória (demo e testes)
│  │  ├─ scoring.py        # pontuação de risco e anomalias (numpy)
│  │  ├─ fornecedor_score.py # ranking explicável 0–100 de fornecedores
│  │  ├─ grafo.py          # grafo de vínculos (aba Cruzamentos)
│  │  ├─ cnae.py           # compatibilidade entre CNAE e categoria
│  │  └─ ia.py             # análise assistida e validação por indício
│  ├─ ui/
│  │  ├─ app.py            # inicialização Qt
│  │  ├─ theme.py          # cores, fontes e QSS
│  │  ├─ main_window.py    # navegação e barra lateral
│  │  ├─ pages/            # visão geral, parlamentares, categorias, auditoria, alertas e sincronização
│  │  ├─ widgets/          # tabela, cartões, gráficos, filtros, fotos
│  │  └─ dialogs/          # perfil, conferência, preços, rastreio, configuração e metodologia
│  └─ utils/               # texto, formatação, exportação e logging
├─ tests/                  # pytest (sem necessidade de MySQL) e smoke SQL
├─ tools/                  # bootstrap, build do instalador, QA, enriquecimento e estimativa
├─ estimativas/            # gerado: JSONs da medição de espaço em disco
└─ docs/                   # capturas de tela
```

## Testes

Os testes cobrem normalização de categorias com descrições reais, parsers das
duas casas, extração de passageiro/trecho/voo do CSV da Câmara e do
`DETALHAMENTO` do Senado, hash de deduplicação, paginação/retry do cliente HTTP,
exportação, os seletores de período (inclusive banco vazio), toda a auditoria
(trinta e uma regras, pontuação, filtros, narrativa, glosa, sanções, cruzamentos e detecção em
memória), o cliente de enriquecimento por CNPJ e a estratificação da estimativa
de espaço em disco. Não é necessário MySQL nem internet:

```bat
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

O repositório tem integração contínua no GitHub Actions
(`.github/workflows/ci.yml`): em cada push e pull request, o workflow roda
`compileall` e a suíte `pytest` em Python 3.11 e 3.13 no Windows, com o Qt em
modo offscreen e sem MySQL. O status aparece no badge **CI** no topo do README.

Para validar o motor SQL de auditoria contra um MariaDB real, com dados
sintéticos que disparam as trinta e uma regras:

```bat
python -m src.localdb start
python tools/smoke_auditoria.py
python tools/smoke_gui.py
python -m src.localdb stop
```

O `smoke_gui.py` abre a janela em modo offscreen e confere a navegação básica.
Para validar o destaque e o filtro de notas com indício sem depender do banco
(usa o modo demonstração):

```bat
python tools/smoke_destaque.py
```

## Gerar o executável e o instalador

O projeto gera dois artefatos, ambos fora do controle de versão:

- **executável portátil** (`build.bat` ou
  `python tools/build_instalador.py --apenas-exe`):
  `dist\Corrupoliticos\Corrupoliticos.exe`;
- **instalador do Windows** (`build_instalador.bat` ou
  `python tools/build_instalador.py`):
  `dist\instalador\Corrupoliticos-Setup-1.0.0.exe` e
  `dist\instalador\SHA256SUMS.txt`.

### Instalador com Inno Setup

O instalador é montado com o [Inno Setup 6](https://jrsoftware.org/isdl.php)
(script `installer\Corrupoliticos.iss`). Ele:

- instala por usuário em `%LOCALAPPDATA%\Programs\Corrupoliticos`, sem pedir
  administrador;
- embarca o executável empacotado pelo PyInstaller (não precisa de Python nem
  MySQL na máquina de destino);
- cria atalhos no Menu Iniciar para o modo local, para MySQL próprio, para
  **Parar banco local** e para desinstalar, além do atalho opcional na Área de
  Trabalho;
- abre o aplicativo com `--local` ao concluir, baixando o MariaDB portátil no
  primeiro uso;
- preserva `%LOCALAPPDATA%\Programs\Corrupoliticos\.localdb` na desinstalação.

Para gerar localmente, tenha o Inno Setup 6 instalado (`ISCC.exe` no PATH, em
`%LOCALAPPDATA%\Programs\Inno\` ou em Arquivos de Programas) e execute:

```bat
build_instalador.bat
```

O script cria/reutiliza o `.venv`, instala `requirements-dev.txt` e chama
`tools/build_instalador.py`, que empacota com PyInstaller e compila o
instalador com a versão de `src/config.py` (`APP_VERSION`). Para reaproveitar um
executável já gerado:

```bat
python tools/build_instalador.py --apenas-instalador
```

O workflow `.github/workflows/release.yml` repete esse processo no GitHub
Actions a cada tag `v*` (por exemplo, `v1.0.0`) e anexa o instalador e o
`SHA256SUMS.txt` à Release correspondente. A versão da tag precisa ser igual a
`APP_VERSION` em `src/config.py`.

### Executável portátil

Também é possível gerar apenas o pacote do PyInstaller:

```bat
build.bat
```

O script cria/reutiliza a `.venv`, instala as dependências de desenvolvimento,
gera o ícone (se necessário) e empacota com PyInstaller. Resultado:

```
dist\Corrupoliticos\Corrupoliticos.exe
```

O `schema.sql`, a pasta `assets` e a pasta `web` são embarcados. O executável é
gerado em modo **onedir** (pasta), que inicia mais rápido que `--onefile`. Para
distribuir sem instalador, compacte a pasta `dist\Corrupoliticos` inteira.

O modo portátil também funciona no executável:

```bat
dist\Corrupoliticos\Corrupoliticos.exe --local
dist\Corrupoliticos\Corrupoliticos.exe --demo
```

Com `--local`, o download e os dados ficam em `.localdb\` ao lado do `.exe`.
O executável também aceita `--localdb status|stop|...` para controlar o banco
local pela linha de comando.

Equivalente manual do PyInstaller:

```bat
python -m PyInstaller --noconfirm --clean --windowed ^
  --name Corrupoliticos ^
  --icon assets\icon.ico ^
  --add-data "schema.sql;." ^
  --add-data "assets;assets" ^
  --add-data "web;web" ^
  --collect-submodules mysql.connector ^
  --collect-all matplotlib ^
  --hidden-import matplotlib.backends.backend_qtagg ^
  run.py
```

## Solução de problemas

| Sintoma | Causa provável / solução |
|---|---|
| “Não foi possível conectar em 127.0.0.1:3306” | Serviço do MySQL parado, porta errada ou firewall. Inicie o serviço e confira host/porta. |
| “Usuário ou senha inválidos” | Revise `DB_USER`/`DB_PASSWORD` e as permissões do usuário. |
| “Falha de autenticação (plugin antigo)” | MySQL antigo com `mysql_native_password`; atualize o servidor ou ajuste o plugin do usuário. |
| O banco não é criado automaticamente | O usuário não tem `CREATE DATABASE`; crie o banco manualmente e aplique o `schema.sql`. |
| CEAPS do ano indisponível | O arquivo oficial pode ainda não ter sido publicado. Sincronize os demais anos e tente depois. |
| Download interrompido no CSV do Senado | O cliente tenta novamente e aceita arquivos praticamente completos; repita a sincronização se necessário. |
| Notas do Senado sem link do comprovante | Sincronize novamente a fonte **Senado** para preencher os links. Mesmo assim, alguns documentos não foram digitalizados pelo Senado (o portal responde vazio). |
| Passagem sem passageiro/trecho | A fonte não publicou o detalhe daquele bilhete. Rode `python tools/enriquecer_voos.py --fonte ambos` ou sincronize novamente; o painel “Detalhes do voo” avisa quando não há dado. |
| Passagem da Câmara sem link | As notas `PASSAGEM AÉREA - SIGEPA` normalmente vêm sem `urlDocumento` e não estão no CSV anual; o detalhe pode existir, mas o comprovante não é publicado. |
| Dados estranhos/duplicados | Rode a sincronização novamente: o `hash_unico` atualiza em vez de duplicar. |
| Porta 3307 ocupada no modo local | Feche o outro processo ou rode com `set LOCALDB_PORT=3310` antes dos comandos. |
| Falha no download do MariaDB portátil | Verifique a internet/proxy e execute `python -m src.localdb setup` novamente. |
| Banco local corrompido ou senha esquecida | `localdb.bat reset` apaga `.localdb\data` e reinicializa (perde os dados sincronizados). |
| Erros inesperados | Consulte os logs em `%LOCALAPPDATA%\Corrupoliticos\logs`. |

## Contribuição

Contribuições são bem-vindas: correções de bugs, novas regras de auditoria,
melhorias de interface, testes e documentação. Leia o
[CONTRIBUTING.md](CONTRIBUTING.md) antes de abrir um pull request e siga o
[Código de Conduta](CODE_OF_CONDUCT.md).

Os princípios abaixo valem para qualquer contribuição:

- **Indício não é prova.** A interface, a API e a documentação nunca afirmam
  crime, ilegalidade, má-fé ou fraude; o texto pede conferência.
- **Transparência metodológica.** Toda regra precisa de critério e limiar
  documentados, do que foi comparado e dos possíveis falsos positivos.
- **Valores corretos.** Totais, rankings e limites usam o valor restituído; a
  glosa desconhecida nunca é tratada como zero (o Senado não publica glosa).
- **Motor local espelha o SQL.** Mudanças em `src/audit/regras.py`,
  `engine.py` ou `local.py` precisam manter os dois motores equivalentes e vir
  acompanhadas de testes.
- **Dependências enxutas.** `numpy` é o limite atual de dependências pesadas; a
  API HTTP usa somente a biblioteca padrão.
- **Privacidade.** Nunca versione `.env`, chaves de API, `.localdb/` ou dados
  pessoais.

O fluxo sugerido é: fork → branch a partir da `main` → mudança focada com
testes → `python -m pytest -q` e `python -m compileall -q src tools tests run.py`
→ pull request preenchendo o template. O CI precisa ficar verde.

## Segurança

Não abra issue pública para vulnerabilidades. Use o relato privado de
vulnerabilidades do GitHub (**Security → Report a vulnerability**) e nunca
envie chaves de API, senhas, `.env` ou dumps do banco. O escopo, as versões
suportadas e as boas práticas estão em [SECURITY.md](SECURITY.md).
Falsos positivos de regras de auditoria não são vulnerabilidades: relate-os como
issue comum, com a regra, o ano e um exemplo anonimizado.

## Licença

Distribuído sob a licença [MIT](LICENSE). Você pode usar, modificar e
redistribuir o código, inclusive para fins comerciais, desde que preserve o
aviso de copyright e a licença.

Os **dados** exibidos continuam sendo públicos e de responsabilidade das casas
legislativas e dos órgãos que os publicam; a licença do código não altera
licenças ou termos de uso dessas fontes.

## Aviso

Os dados exibidos são públicos e de responsabilidade das casas legislativas.
O modo `--demo` usa dados **fictícios**, apenas para avaliação da interface.
Este projeto não possui vínculo oficial com a Câmara dos Deputados ou com o
Senado Federal.

A auditoria é uma ferramenta de **priorização**, não um veredito. Os indícios
são gerados por regras heurísticas e podem produzir falsos positivos; não
constituem prova nem acusação. A análise por IA é opcional, depende de chave
própria e produz apenas texto sugestivo. Antes de divulgar qualquer conclusão,
confirme a despesa nos portais oficiais, examine os comprovantes e exerça o
direito de resposta.
