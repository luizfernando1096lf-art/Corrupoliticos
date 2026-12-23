# Contribuindo com o Corrupoliticos

Obrigado pelo interesse em contribuir. O projeto reúne dados públicos de
despesas parlamentares e gera indícios para **priorizar a conferência humana**.
Correções de bugs, melhorias de interface, documentação, testes e novas fontes
oficiais são bem-vindas.

Ao participar, você concorda em seguir o
[Código de Conduta](CODE_OF_CONDUCT.md).

## Antes de começar

- **Segurança:** não abra issue pública para vulnerabilidades. Siga o
  [SECURITY.md](SECURITY.md).
- **Dados sensíveis:** nunca envie `.env`, chaves de API, senhas, dumps do banco
  ou dados pessoais em issues, pull requests, capturas de tela ou logs.
- **Indícios não são prova:** o projeto não afirma crime, ilegalidade, má-fé ou
  fraude. Qualquer texto novo (interface, API, documentação ou regra) precisa
  manter a linguagem cautelosa e pedir conferência.

## Relatando problemas e sugerindo melhorias

Use os templates em `.github/ISSUE_TEMPLATE/`:

- **Bug:** descreva o que aconteceu, como reproduzir, o ambiente (Windows,
  Python, MySQL/MariaDB) e o modo de execução (`--demo`, `--local` ou banco
  externo). Se o problema for em uma regra de auditoria, informe a regra, o ano
  e, se possível, um exemplo anonimizado.
- **Melhoria:** explique o problema que a proposta resolve, o comportamento
  desejado e as alternativas consideradas. Para novas regras, deixe claro o
  limiar, a fonte oficial e os possíveis falsos positivos.

## Ambiente de desenvolvimento

Requisitos: Python 3.11+ e Git. MySQL/MariaDB e internet **não** são necessários
para rodar os testes.

```powershell
git clone https://github.com/luizfernando1096lf-art/Corrupoliticos.git
cd Corrupoliticos
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt
```

No prompt de comando clássico (`cmd`), ative o ambiente com
`.venv\Scripts\activate.bat`. Para usar a interface sem banco, rode
`python run.py --demo`.

## Testes e validação

Antes de abrir um pull request, rode:

```powershell
python -m compileall -q src tools tests run.py
python -m pytest -q
```

Os testes usam Qt em modo `offscreen`, não precisam de MySQL nem de internet e
cobrem as duas casas, o motor local de auditoria, a pontuação, as exportações e
os clientes HTTP. O mesmo comando é executado pelo CI no GitHub Actions
(`.github/workflows/ci.yml`).

Se você tiver o MariaDB portátil instalado, pode validar o motor SQL real com
dados sintéticos que disparam todas as regras:

```powershell
python -m src.localdb start
python tools/smoke_auditoria.py
python -m src.localdb stop
```

## Regras do projeto que precisam ser preservadas

### Linguagem e metodologia

- **Indício não é prova.** Não use “fraude”, “crime”, “ilegal”, “má-fé” ou
  termos equivalentes para descrever um resultado automático. Prefira “indício”,
  “sanção pública registrada”, “ponto para conferência” e “requer conferência”.
- **Glosa desconhecida não é glosa zero.** O Senado não publica glosa; mostre a
  ausência do dado em vez de assumir zero.
- **Totais, rankings e limites usam o valor restituído.** O valor de face e a
  glosa continuam visíveis no perfil, na exportação e nos indícios.
- **Selo de confiança:** comparações apenas por nome (`socio_sancionado`,
  `passageiro_recorrente` etc.) precisam avisar que só o nome foi comparado e
  que homônimos são possíveis.
- **Preço público de referência** é ordem de grandeza, nunca prova de
  sobrepreço; a unidade do item público pode não ser a mesma da nota.
- **Data da consulta:** situações cadastrais e sanções refletem o momento da
  importação/consulta e devem informar isso.

### Arquitetura

- **Motor local espelha o SQL.** `src/audit/engine.py` (MySQL/MariaDB) e
  `src/audit/local.py` (em memória, demo e testes) precisam produzir os mesmos
  indícios. Ao criar ou alterar uma regra, atualize também
  `src/audit/regras.py`, `src/demo.py` e os testes; rode o smoke SQL se puder.
- **Dependências enxutas.** Não adicione dependências pesadas: `numpy` é o
  limite atual. A API HTTP (`src/api/server.py`) usa apenas a biblioteca padrão.
- **Schema e migrações.** Alterações de tabela vão em `schema.sql` e nas
  migrações tolerantes de `src/database/connection.py`, com teste em
  `tests/test_schema.py`.
- **Interface (PySide6).** Janelas e diálogos abrem maximizados e nenhum botão
  pode ter o rótulo cortado. Reaproveite os widgets e o tema existentes
  (`src/ui/theme.py`, `src/ui/widgets/`).
- **Privacidade e segredos.** Chaves de API ficam no `.env` ou em
  `%LOCALAPPDATA%\Corrupoliticos\config.env`; nunca no código. Serviços externos
  só recebem os dados públicos necessários à consulta.
- **Documentação viva.** Mudou comportamento visível, variável de ambiente,
  regra ou ferramenta? Atualize `README.md` e, quando afetar o uso,
  `COMO-USAR.md`.

## Fluxo de pull request

1. Crie uma branch a partir da `main` com nome descritivo, por exemplo
   `fix/passageiro-nome-civil` ou `feat/nova-regra`.
2. Faça mudanças pequenas e focadas; evite misturar refatoração ampla com
   funcionalidade nova.
3. Adicione ou atualize testes para o comportamento alterado.
4. Rode `compileall` e a suíte completa localmente.
5. Abra o pull request preenchendo o template: resumo, tipo de mudança, como
   testou e checklist. Se houver mudança visual, anexe capturas de tela sem
   dados pessoais.
6. Aguarde o CI ficar verde e responda aos comentários da revisão.

Pull requests que quebram os princípios de linguagem, a equivalência entre os
motores ou a privacidade dos dados não serão aceitos, mesmo que os testes
passem.
