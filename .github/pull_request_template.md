## Resumo

<!-- O que este pull request muda e por quê? -->

## Tipo de mudança

- [ ] Correção de bug
- [ ] Nova funcionalidade ou regra de auditoria
- [ ] Melhoria de interface, desempenho ou refatoração
- [ ] Documentação, testes ou ferramental

## Como foi testado

<!-- Descreva o que você rodou e o resultado. -->

- [ ] `python -m compileall -q src tools tests run.py`
- [ ] `python -m pytest -q`

## Checklist

- [ ] Meu código segue o padrão do projeto e o `CONTRIBUTING.md`.
- [ ] Não incluí segredos, `.env`, dumps do banco, dados locais ou dados pessoais.
- [ ] Textos de interface/API/documentação não afirmam crime, ilegalidade, má-fé ou fraude.
- [ ] Totais e rankings usam o valor restituído; glosa desconhecida não é tratada como zero.
- [ ] Se alterei regras de auditoria, atualizei `regras.py`, `engine.py`, `local.py`, `demo.py` e os testes, mantendo o motor local equivalente ao SQL.
- [ ] Se alterei schema ou migrações, atualizei `schema.sql`, `connection.py` e os testes.
- [ ] Se alterei a interface, conferi as janelas maximizadas e nenhum botão com rótulo cortado.
- [ ] Atualizei README/COMO-USAR quando necessário.

## Evidências (opcional)

<!-- Capturas de tela, logs ou exemplos sintéticos; remova dados sensíveis. -->
