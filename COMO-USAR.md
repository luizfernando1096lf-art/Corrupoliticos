# Como usar o Corrupoliticos

Guia curto para quem só quer abrir o programa e começar a usar. Para instalar
pelo instalador, usar MySQL próprio ou gerar o `.exe`, veja o
[INSTALACAO.md](INSTALACAO.md). Para detalhes técnicos e arquitetura, veja o
[README](README.md).

## Instalador para Windows (mais fácil)

Se você baixou o instalador pela página de Releases do GitHub, não precisa de
Python, MySQL nem administrador:

1. Dê duplo clique em `Corrupoliticos-Setup-1.0.0.exe` e siga o assistente.
2. Abra o atalho **Corrupoliticos** criado no Menu Iniciar (ou na Área de
   Trabalho).
3. Na primeira abertura, o programa baixa o MariaDB portátil (~95 MB), cria o
   banco local e abre a janela. Depois é só ir em **Sincronização**.

O atalho **Parar banco local** (no Menu Iniciar) desliga o MariaDB portátil.
Para usar um MySQL/MariaDB já configurado, use **Corrupoliticos (MySQL
próprio)**. Desinstalação, atualização, onde ficam os dados e solução de
problemas estão no [INSTALACAO.md](INSTALACAO.md).

## Início rápido pelo código-fonte (1 clique)

Se você baixou o código do repositório, use esta opção (requer Python 3.11+):

1. Dê **duplo clique em `INICIAR.bat`**.
2. Na primeira vez, a janela preta prepara o ambiente: cria o `.venv`, instala
   as dependências e baixa o MariaDB portátil (~95 MB). Isso leva alguns
   minutos e só acontece uma vez.
3. O aplicativo abre sozinho e a janela de preparação fecha em seguida.
4. Vá em **Sincronização**, marque os anos desejados e clique em
   **Sincronizar**. Sem isso o programa abre vazio — na primeira vez ele já
   abre nessa tela.
5. Ao terminar, feche a janela do aplicativo. O banco continua ligado para a
   próxima abertura ser imediata; para desligá-lo, use **`ENCERRAR.bat`**.

> Dica: crie um atalho na Área de Trabalho com o botão direito em
> `INICIAR.bat` → **Enviar para** → **Área de trabalho (criar atalho)**.

Se algo der errado, a janela mostra a mensagem e espera uma tecla — leia antes
de fechar.

## O que o INICIAR.bat faz

| Etapa | O que acontece |
|---|---|
| 1 | Confere se o Python é 3.11 ou mais novo |
| 2 | Cria/reutiliza o ambiente virtual `.venv` do projeto |
| 3 | Instala as dependências de `requirements.txt` (só quando mudam) |
| 4 | Cria o `.env` padrão, se ainda não existir |
| 5 | Sobe o MariaDB portátil em `127.0.0.1:3307` (baixa na 1ª vez) |
| 6 | Abre o aplicativo |

Nada é instalado como serviço do Windows e nada é gravado fora da pasta do
projeto (exceto os logs em `%LOCALAPPDATA%\Corrupoliticos\logs`).

## Primeira sincronização

Na tela **Sincronização**:

1. Confira o cartão de conexão — no modo local ele já aparece conectado.
2. Marque **apenas o ano atual** na primeira vez (a sincronização completa de
   vários anos pode demorar bastante).
3. Clique em **Sincronizar** e acompanhe a barra de progresso/registro.
4. Ao terminar, as outras telas passam a mostrar os dados. Use **Atualizar**
   se elas já estavam abertas.

A Câmara é lida deputado por deputado (com pausas para não sobrecarregar a
API). O Senado usa o CSV anual da CEAPS. É seguro repetir a sincronização: os
registros são atualizados pelo `hash_unico`, sem duplicar.

### Espaço para baixar os comprovantes

O banco guarda os links, não os PDFs. Para arquivar os comprovantes e cruzar
com IA, a medição real de 2026 aponta ~80 mil PDFs e **~28 GB brutos**; com
texto extraído e embeddings, reserve **~42 GB**. Para 2025+2026, são ~62 GB
brutos e **~92 GB** com os artefatos de IA. Cerca de 49 mil links de 2026 são
portais estaduais da SEFAZ (captcha ou JavaScript) e não podem ser baixados
automaticamente, mas valor, data, fornecedor e CNPJ dessas notas já estão no
banco e continuam auditáveis. O comando de medição está no README.

## Navegando pelo aplicativo

| Tela | Para que serve |
|---|---|
| **Visão Geral** | Total gasto, média por parlamentar, maior gasto, ranking e distribuição por tipo de despesa. Filtre por ano/mês no topo. |
| **Parlamentares** | Busque por nome e filtre por cargo, partido e UF. Clique em uma linha para abrir o perfil completo do parlamentar. |
| **Tipos de Gasto** | Quanto cada categoria consumiu, quantas notas e a participação no total. Clique para aprofundar. |
| **Auditoria** | Cruza as notas e mostra indícios, cruzamentos, prioridades de verificação e fornecedores compartilhados. |
| **Sincronização** | Conexão com o banco, escolha dos anos e execução da sincronização. |

A janela principal, o perfil do parlamentar e a tela de rastreio abrem
maximizados. Se você restaurar a janela, evite reduzi-la muito: o layout da
Auditoria é largo e, em telas menores, os filtros e botões passam a exigir
rolagem em vez de ficarem comprimidos.

No perfil do parlamentar você vê os totais, a evolução mensal e a lista de
notas fiscais, com link para o documento oficial quando disponível. No painel
lateral, **Fornecedores prioritários** mostra os cinco primeiros do ranking
explicável de 0 a 100; o selo indica a faixa e o tooltip lista os fatores. A
pontuação orienta a conferência e não é acusação. No Senado, o link é montado a
partir do código oficial do documento; se a nota ainda não aparecer com link,
sincronize novamente a fonte **Senado**. Despesas anteriores a 2015 normalmente
não têm comprovante digitalizado, e alguns documentos mais recentes também abrem
uma página vazia quando não foram digitalizados.

### Detalhes do voo

Ao selecionar uma nota de **Passagens Aéreas**, o painel **Detalhes do voo**
mostra o que a casa publicou: **passageiro, trecho, número do voo, localizador
e data de embarque**. A Câmara informa passageiro e trecho no CSV anual da
cota; o Senado informa tudo no campo `DETALHAMENTO` da CEAPS. Se o comprovante
não foi publicado, o painel avisa — a nota continua válida, mas não há link
para abrir.

Nem toda passagem tem detalhe. Em especial, boa parte das notas
`PASSAGEM AÉREA - SIGEPA` da Câmara não aparece no CSV anual e vem sem
`urlDocumento`; nesse caso o aplicativo não inventa passageiro, trecho nem
data. O mesmo vale para notas com documento genérico (`SN`, `S/N`, `NS`):
como esse número se repete em vários gabinetes, o aplicativo não usa o CSV
para completá-las. A conferência de “passageiro recorrente” usa o nome civil
completo do parlamentar, obtido no detalhe do deputado; se a base foi montada
antes desse campo existir, rode `python tools/enriquecer_nomes_civis.py`.
Para completar uma base que já foi sincronizada, rode:

```bat
python -m src.localdb start
python tools/enriquecer_voos.py --fonte ambos
```

O enriquecimento também roda automaticamente ao sincronizar a Câmara: o
aplicativo baixa o CSV anual uma vez por ano e casa as notas pelo número do
bilhete. Rodar de novo não duplica nada.

### Auditoria

1. Abra **Auditoria**; o ano mais recente é analisado automaticamente.
2. Ajuste o recorte (período, fonte, categoria, partido, UF, fornecedor, valor
   mínimo, severidade ou regra) e clique em **Analisar recorte**.
3. Veja as abas **Indícios**, **Cruzamentos**, **Prioridades** e
   **Fornecedores compartilhados**. Selecione um indício e clique em
   **Ver notas do indício** (ou dê duplo clique) para abrir o perfil já
   filtrado nas notas envolvidas.
4. Na aba **Cruzamentos**, selecione uma linha para ver no painel de baixo a
   evidência, a base legal genérica e as notas do cruzamento. **Ver notas do
   cruzamento** abre o perfil filtrado; **Validar com IA** pede um parecer
   sobre aquele indício (exige chave e consentimento).
5. No perfil, notas com fundo colorido têm indícios automáticos. Use a caixa
   **Somente notas com indício** para isolá-las, passe o mouse na coluna
   **INDÍCIO** para ver as regras e clique em **Abrir nota fiscal** para
   conferir o documento oficial. As colunas **RESTITUÍDO** e **GLOSA** mostram
   quanto foi pago e quanto a casa não aceitou na conferência; o cartão
   **GLOSADO** soma o período e **TOTAL RESTITUÍDO** mostra o que foi pago.
6. Use **Metodologia** para entender cada regra e **Exportar** para gravar
   CSV/Excel (ou a análise em Markdown).
7. Em **Análise assistida**, a narrativa automática funciona sem internet. A
   IA é opcional: exige `AI_API_KEY` no `.env` e consentimento marcado na tela.

> **Indício não é prova.** A auditoria prioriza o que conferir; não afirma
> crime nem irregularidade. Confirme cada nota no portal oficial, examine o
> comprovante e registre o que foi esclarecido. A expressão “fora do
> permitido” só vale após comparar a despesa com a norma vigente da
> CEAP/CEAPS.

### Valor de face, glosa e restituído

Cada nota aparece com até três valores:

- **Valor de face** — o total do documento fiscal.
- **Glosa** — a parte que a casa não aceitou na conferência e não restituiu.
- **Restituído** — o valor efetivamente pago ao parlamentar.

Rankings, totais e o filtro de valor mínimo usam o **restituído**. A glosa é
informação complementar e só aparece quando a fonte publica o dado. A Câmara
publica a glosa; quando o campo não vem, o aplicativo calcula a diferença entre
face e restituído. O Senado publica apenas o valor reembolsado, então a glosa
fica **não informada** (não é zero). Na tela, `—` significa não informada e
`R$ 0,00` significa informada sem glosa. A regra **Glosa elevada na nota** só
alcança notas da Câmara. Notas sincronizadas antes desta versão só passam a
mostrar a glosa depois de uma nova sincronização da Câmara.

Glosa **não é** irregularidade: pode ser ajuste de valor, falta de comprovante
ou despesa não enquadrada. Confira o motivo registrado pela casa e o documento.

### Cruzamentos e fornecedores

As regras de **fornecedores em locais diferentes no mesmo dia**, de
**fornecedor aberto há pouco tempo**, de **CNAE incompatível com a categoria** e
de **sócio de parlamentar em fornecedor** usam o cadastro público do CNPJ (UF,
município, data de abertura, atividade principal e quadro societário). Esse
cadastro é opcional e pode ser preenchido em lote, com o banco ligado:

```bat
.venv\Scripts\python.exe tools\enriquecer_fornecedores.py --todos
```

Sem `--todos`, o comando consulta até 300 CNPJs pendentes por execução; rodar de
novo continua de onde parou. CNPJ não encontrado (HTTP 404) fica 90 dias sem
nova consulta, e erros temporários voltam na execução seguinte. Só CNPJ de 14
dígitos é consultado: CPF de pessoa física não é enviado nem gravado. Se a
BrasilAPI bloquear por excesso de uso (HTTP 429), o comando espera e, depois de
8 falhas seguidas, para com o motivo — basta retomar mais tarde.

O jeito mais simples é usar a **Central de Sincronização**: o cartão **Cadastro
de fornecedores** mostra a cobertura do recorte, inicia a consulta em segundo
plano e permite cancelar sem perder o que já foi gravado. A cobertura não chega
a 100% — em amostras reais, uma parcela grande dos CNPJs retorna 404 genuíno, e a
faixa observada fica entre 30% e 60% do recorte. Sem esse passo, a auditoria
continua funcionando, mas os cruzamentos de local, de empresa nova, de CNAE e de
sócio ficam limitados aos CNPJs já consultados. O cartão **Cruzamentos** mostra
quantos CNPJs do recorte já foram enriquecidos.

### Rastrear uma nota na web

Na aba **Auditoria** (indício ou cruzamento) e no **Perfil do parlamentar**,
o botão **Rastrear na web** abre um roteiro de conferência para a nota
selecionada: consultas prontas (Google, Portal da Transparência, Diário
Oficial, Receita Federal, Google Notícias e JusBrasil), a exposição do
fornecedor no recorte sincronizado e a conferência cadastral do CNPJ via
BrasilAPI (situação, abertura, CNAE, capital social, natureza jurídica,
porte, endereço e sócios). Apenas o CNPJ público é enviado; nenhum dado de
parlamentar sai do aplicativo. O resultado é um **indício para conferência**,
não uma prova de irregularidade. Os indícios da nota selecionada aparecem no
rodapé do perfil e no rodapé da aba **Auditoria**.

Sanções públicas vêm das **planilhas oficiais do CEIS e do CNEP**, baixadas do
Portal da Transparência sem chave de API. O comando abaixo importa as duas
fontes e pode ser repetido sem duplicar registros:

```bat
.venv\Scripts\python.exe tools\importar_sancoes.py
```

A importação marca o **CNPJ** do fornecedor (regra `fornecedor_sancionado`,
severidade alta quando a sanção vigora no período das notas e média quando já
terminou) e grava as **pessoas físicas** sancionadas para cruzar com o quadro de
sócios (regra `socio_sancionado`). O CPF da pessoa física **não** é gravado, e o
CPF do sócio não é comparado: por isso a regra de sócio é sempre de severidade
média e traz o selo **“Só o nome foi comparado”**. Homônimo é comum — confira
CPF, identidade e vínculo antes de qualquer conclusão. A **Central de
Sincronização** tem o cartão **Sanções públicas**, com a cobertura e o botão
**Importar CEIS/CNEP** em segundo plano.

Além desses, a aba **Cruzamentos** soma matriz e filiais pela raiz do CNPJ
(concentração em grupo econômico), procura o mesmo documento reapresentado em
outra data, cruza os aeroportos do bilhete com as notas do dia e compara a taxa
de glosa do fornecedor com a da categoria (só Câmara). Todos são **indícios
para conferência**, não prova de irregularidade.

A base oficial traz **apenas a data** da nota. Não há hora, município da
prestação nem comprovante de deslocamento nos dados abertos. Por isso, a UF do
fornecedor é a **sede cadastrada**, não o local do serviço; “mesmo horário em
locais diferentes” só pode ser confirmado lendo os comprovantes e a agenda. O
cruzamento com o **trecho do voo** usa os aeroportos do bilhete como
aproximação: deslocamento terrestre, serviço remoto ou erro cadastral podem
explicar a divergência.

### Preços públicos de referência

O botão **Preços públicos** (no perfil do parlamentar) e o cartão **Preços
públicos de referência** (na aba **Sincronização**) abrem uma tabela com as
medianas de preços praticados em compras públicas, obtidas na API de Dados
Abertos do **Compras.gov.br** (sem chave de acesso).

- A coleta é **explícita**: clique em **Atualizar referências**. A consulta
  usa até 24 meses, uma página por vez, e grava o resultado na tabela
  `precos_referencia` do banco local.
- A **auditoria nunca acessa a rede**: ela usa apenas o cache gravado. Sem
  cache, a regra de sobrepreço continua funcionando com a mediana interna da
  categoria/UF.
- A estatística é robusta: mediana do preço unitário com winsorização
  p10–p90, quartis, amostra e período. A unidade mais frequente é usada para
  não misturar diárias, quilômetros e contratos inteiros.
- A referência só entra na evidência do indício com **amostra de 8 ou mais**
  observações. Amostras menores aparecem na tela como “Amostra insuficiente”.
- **Quantidade implícita** = valor da nota ÷ mediana unitária. É quanto a nota
  compraria pelo preço mediano de compras públicas semelhantes. **Não é a
  quantidade comprovada da nota**, porque a CEAP/CEAPS não publica quantidade
  nem código de catálogo.
- Preço acima da mediana **não prova sobrepreço**: pode ser serviço
  diferenciado, urgência, localização, contrato mensal ou erro de lançamento.
  Por isso a referência é apenas uma **ordem de grandeza** e não altera a
  severidade do indício.

Combustíveis, a rubrica agregada do Senado, manutenção e material de
escritório, telefonia, auxílio-moradia e “Outros” ficam **sem referência
externa**, com o motivo exibido na tela e na documentação. Comparar essas
rubricas com um único item distorceria o resultado.

### Exportar

Nas telas de dados, aplique os filtros desejados e use **Exportar CSV** ou
**Exportar Excel**. O arquivo é gravado no local escolhido, com os mesmos
filtros da tela.

## Abrir, fechar e desligar

- **Abrir de novo**: duplo clique em `INICIAR.bat` (agora abre em segundos).
- **Fechar só o aplicativo**: feche a janela. O banco continua ligado.
- **Desligar o banco**: `ENCERRAR.bat`. Recomendado antes de desligar o
  computador por muito tempo ou de copiar a pasta do projeto.
- **Reiniciar do zero**: `localdb.bat reset` apaga os dados locais (as
  sincronizações precisarão ser refeitas).

## Backup e troca de computador

Com o banco desligado (`ENCERRAR.bat`), copie a pasta do projeto inteira —
inclusive `.localdb` e `.env`. No outro computador, basta abrir o
`INICIAR.bat`; não é preciso instalar MySQL.

## Modos alternativos

```bat
INICIAR.bat demo        REM abre com dados fictícios, sem banco e sem internet
INICIAR.bat --preparar  REM só prepara o ambiente/banco, sem abrir a janela
INICIAR.bat --reinstalar REM reinstala as dependências do .venv
```

Para usar um MySQL já instalado em vez do portátil, configure o `.env` e rode:

```bat
.venv\Scripts\python.exe run.py
```

## API e interface web (para jornalistas e pesquisadores)

Além do aplicativo desktop, os mesmos dados podem ser consultados em uma
interface web e em JSON:

1. Dê duplo clique em **`API.bat`**.
2. Abra **http://127.0.0.1:8000/** no navegador.
3. Para testar sem banco, rode **`API.bat --demo`** (dados fictícios).
4. A documentação das rotas fica em **http://127.0.0.1:8000/api/docs**.

A interface tem as abas **Visão geral**, **Parlamentares**, **Fornecedores**,
**Auditoria**, **Preços públicos**, **Alertas** e **Conferências**. A aba
**Preços públicos** mostra o cache de referências do Compras.gov.br, a
situação de cada categoria e o motivo das que não têm referência confiável.
A rota `GET /api/precos` devolve os mesmos dados em JSON.

A API é somente leitura e não altera o banco. Se quiser exigir uma chave,
inicie com **`API.bat --api-key SUA_CHAVE`**; a interface web pede a chave no
campo do topo. Sem chave, o acesso fica restrito ao próprio computador
(`127.0.0.1`). Para expor na rede, use `--host 0.0.0.0` com cautela e sempre
com chave.

A primeira auditoria de um ano inteiro pode demorar dezenas de segundos; as
consultas seguintes usam cache por cinco minutos. Os indícios são sinais para
conferência, não prova de irregularidade.

## Problemas comuns

| Sintoma | Solução |
|---|---|
| “PYTHON NAO ENCONTRADO” | Instale o Python 3.11+ em python.org e marque **Add python.exe to PATH**. |
| Falha ao instalar dependências | Verifique internet/proxy e rode `INICIAR.bat` de novo. Se persistir, apague `.venv` e repita. |
| Download do MariaDB falhou | Verifique a conexão e rode `localdb.bat setup`. |
| “A porta 3307 já está em uso” | Feche o outro programa ou use `set LOCALDB_PORT=3310` antes de iniciar. |
| Tela abre sem dados | Faça a sincronização na tela **Sincronização**. |
| Preços públicos sem cache | Abra **Preços públicos → Atualizar referências** com internet; a auditoria não consulta a rede sozinha. |
| “Amostra insuficiente” em Preços públicos | A categoria não tem 8 observações no período; o indício segue usando só a mediana interna. |
| Aplicativo fechou com erro | Veja os detalhes em `%LOCALAPPDATA%\Corrupoliticos\logs`. |
| Primeira abertura muito lenta | É o download/instalação inicial; as próximas são rápidas. O antivírus também pode demorar na primeira execução. |

## Requisitos

- Windows 10/11.
- Python **3.11+** (marque “Add python.exe to PATH” na instalação).
- Internet na primeira execução (dependências + MariaDB) e nas sincronizações.
- Cerca de **1,5 GB** livres (`.venv` + `.localdb` com servidor e dados).

O modo `demo` usa dados **fictícios**. Os dados reais vêm exclusivamente das
APIs/arquivos abertos da Câmara e do Senado. No modo `demo`, a tela de
auditoria já traz casos-controlados para você conhecer todos os avisos — as
trinta e uma regras e a aba **Cruzamentos** - sem precisar sincronizar nada.
