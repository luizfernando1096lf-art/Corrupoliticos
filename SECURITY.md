# Política de segurança

O Corrupoliticos é um aplicativo local, de código aberto, que conversa com APIs
públicas oficiais e expõe uma API HTTP somente leitura. Levamos a segurança a
sério, especialmente porque a configuração local pode guardar senha do banco e
chaves de API opcionais.

## Versões suportadas

| Versão | Suporte |
|---|---|
| Branch `main` (último commit) | Sim |
| Versões antigas, forks e builds não oficiais | Não |

Correções de segurança são aplicadas na `main`. Se você usa um executável
gerado por conta própria, atualize o código e gere o binário novamente.

## Como relatar uma vulnerabilidade

**Não abra uma issue pública para vulnerabilidades.** Use o canal privado de
relato de vulnerabilidades do GitHub:

1. Na página do repositório, abra a aba **Security**.
2. Clique em **Report a vulnerability** (GitHub Security Advisories).
3. Descreva o problema com passos para reproduzir, impacto e versão/commit.

Se o canal privado não estiver disponível no seu fork, entre em contato com os
mantenedores de forma privada pelo perfil do GitHub antes de divulgar qualquer
detalhe.

Inclua, se possível:

- descrição do problema e impacto;
- passos para reproduzir ou prova de conceito mínima;
- commit, sistema operacional e versão do Python;
- sugestão de correção, se tiver.

**Nunca envie** chaves de API reais, senhas, o arquivo `.env`, dumps do banco ou
dados pessoais. Use valores fictícios e recorte o mínimo necessário.

O projeto é mantido por voluntários, sem prazo garantido de resposta. O relato
será tratado com confidencialidade e você será avisado sobre o andamento.

## Escopo

Estão no escopo, entre outros:

- exposição de segredos (`.env`, `config.env`, `API_KEY`, `AI_API_KEY`,
  `PORTAL_TRANSPARENCIA_API_KEY` ou credenciais equivalentes);
- falhas na API HTTP local ou na interface web estática (por exemplo, leitura de
  arquivos fora do diretório servido, injeção ou bypass de autenticação);
- execução de código ou comandos a partir de dados baixados das APIs oficiais;
- gravação de credenciais em logs, exportações ou arquivos versionados;
- vulnerabilidades em dependências que afetem o aplicativo ou o CI.

**Fora do escopo:**

- **Falsos positivos ou limitações das regras de auditoria:** são esperados em
  uma ferramenta heurística de priorização. Abra uma issue comum com a regra, o
  ano e um exemplo anonimizado.
- **Exatidão dos dados oficiais:** erros em despesas, CNPJs, sanções ou notas
  devem ser cobrados da Câmara dos Deputados, do Senado Federal ou do órgão que
  publicou o dado.
- **Ambientes de terceiros:** não teste técnicas de negação de serviço, coleta
  massiva ou varredura contra as APIs públicas usadas pelo projeto.
- **Configuração insegura do próprio usuário:** banco exposto na internet, API
  local publicada sem chave fora de `127.0.0.1` ou senha fraca no MySQL.

## Boas práticas para quem usa ou contribui

- O arquivo `.env` e a pasta `.localdb/` estão no `.gitignore`; mantenha assim.
- Baixe o instalador apenas na página de
  [Releases](https://github.com/luizfernando1096lf-art/Corrupoliticos/releases)
  deste repositório e, se quiser, confira o `SHA256SUMS.txt`. O instalador é
  gerado pelo workflow `.github/workflows/release.yml`; builds de terceiros não
  são suportados. O executável não é assinado digitalmente, então o Windows
  SmartScreen pode exibir um aviso.
- A API HTTP fica aberta por padrão em `127.0.0.1:8000`. Se for expô-la além do
  loopback, defina `API_KEY` e use um proxy com TLS.
- Prefira o modo `--demo` ou dados sintéticos em issues e capturas de tela.
- Se você acha que uma chave foi versionada por engano, revogue-a e gere outra
  imediatamente; apagar o commit não basta, pois o histórico pode ter sido
  copiado.
- Rode o aplicativo com as dependências atualizadas (`python -m pip install -U
  -r requirements.txt`) e revise os avisos do Dependabot no GitHub.

## Divulgação responsável

Pedimos que a divulgação pública ocorra somente depois da correção ou de um
acordo com os mantenedores. Não acesse dados de terceiros, não amplie o impacto
de uma falha e não use o problema para prejudicar usuários.
