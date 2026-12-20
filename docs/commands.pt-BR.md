# Comandos

[English](commands.md) | [Português](commands.pt-BR.md)

Referência completa do CLI.

## Comando instalado e formas do clone

Depois de `uv tool install .` na raiz do projeto, `workbot <comando>` fica
disponível. Para testar o checkout sem instalar, use
`uvx --from . workbot <comando>`. Sem instalar, a partir de um clone:

| Plataforma | Forma pelo clone |
|---|---|
| Windows | `.\scripts\workbot.cmd <comando>` |
| Linux | `python3 -m workbot <comando>` |

Todos os exemplos abaixo mostram as duas formas do clone; o comando instalado
`workbot` aceita os mesmos argumentos. No Windows o launcher do clone também
carrega segredos e o bundle de certificados; o comando instalado agora faz essa
hidratação sozinho e lê `WORKBOT_CONFIG`/`WORKBOT_PROFILE` do ambiente do
usuário quando presentes.

Windows e Linux diferem no launcher, no autostart, na persistência dos segredos
e na forma de parar o processo. A comparação completa está em
[platforms.pt-BR.md](platforms.pt-BR.md).

## Opções globais

| Opção | Significado |
|---|---|
| `--config CAMINHO` | Arquivo de config. Padrão: `config.toml` ou `WORKBOT_CONFIG` |
| `--profile CAMINHO` | Perfil de requisitos. Padrão: `WORKBOT_PROFILE` ou `profile.toml` |
| `--lang en\|pt-BR` | Sobrescreve `app.language` nesta execução |
| `--help` | Ajuda do comando |

Códigos de saída: `0` sucesso, `1` falha de execução, `2` erro de configuração,
perfil, fonte ou uso.

Caminhos relativos em `app.data_dir` resolvem contra o diretório do arquivo de
config selecionado por `--config` (ou `config.toml` no diretório atual).

## Comandos

| Comando | Para que serve |
|---|---|
| `version` | Imprime a versão |
| `init` | Cria config.toml e profile.toml interativamente |
| `config-check` | Valida config e perfil |
| `selftest` | Checa banco, IMAP, Telegram e LLM |
| `inspect-mail` | Mostra o que o parser extrai de um `.eml` |
| `replay` | Roda o pipeline sobre um `.eml` |
| `run` | Um ciclo de leitura do IMAP |
| `backfill` | Marca o e-mail existente como visto |
| `daemon` | Loop contínuo de polling |
| `stop` | Encerra o daemon que está com o lock |
| `add` | Pontua uma vaga colada manualmente |
| `status` | Estado, PID, contadores e últimas vagas |
| `show` | Regras, score, notificações e feedback de uma vaga |
| `rejected` | Vagas rejeitadas e puladas com motivos em uma janela |
| `stats` | Contadores do banco em JSON |
| `feedback` | Contagens, precisão, faixas de score e vagas 👎 recentes |
| `reparse` | Reprocessa os e-mails crus guardados |
| `redispatch` | Reenvia vagas held/skipped pela política atual |
| `review` | Move rejeições suspeitas de truncamento para revisão |
| `llm-models` | Lista modelos de preço zero no provedor |
| `fake-run` | Demo offline sobre o fixture embutido |

## Configuração e checagens

### `version`

Windows:
```powershell
.\scripts\workbot.cmd version
```

Linux:
```bash
python3 -m workbot version
```

### `init [--force]`

Roda o assistente de setup e cria `config.toml` e `profile.toml` a partir dos
templates do pacote. Pergunta idioma, usuário IMAP, rótulo/caixa do Gmail, chat
id do Telegram opcional, modo dry-run, headline, resumo, pisos de preço e
skills core/strong/avoid e frases de dealbreaker. Listas são digitadas uma por
linha; uma linha vazia encerra. Chat id vazio deixa `[telegram]` comentado.

Os arquivos gerados passam pelos loaders normais de config/perfil; nenhum
segredo é lido ou escrito. `--config` e `--profile` escolhem os caminhos de
saída; `--lang` pré-seleciona o idioma. Arquivos existentes são recusados sem
`--force`. No sucesso, imprime os nomes das variáveis de ambiente a definir e
os próximos comandos `config-check`/`selftest`/`backfill`/`run`.

Windows:
```powershell
.\scripts\workbot.cmd init
.\scripts\workbot.cmd init --force
```

Linux:
```bash
python3 -m workbot init
python3 -m workbot init --force
```

Exemplo de sessão (cada linha é a resposta digitada no prompt anterior):

```text
Idioma (en/pt-BR) [padrão: en]: pt-BR
E-mail do usuário IMAP: you@gmail.com
Rótulo/caixa do Gmail [padrão: INBOX]: WorkBot
Chat id do Telegram (opcional; Enter deixa [telegram] comentado): 123456789
Notificações em dry-run? [S/n]: s
Headline do perfil (opcional): Desenvolvedor Full-Stack, APIs e React
Resumo do perfil (opcional): Resumo de exemplo com ação, "aspas" e vírgulas.
Piso hourly em USD [padrão: 20]: 20
Piso fixo em USD [padrão: 100]: 100
Skills core (um por linha; linha vazia para terminar):
> Python
> React
> TypeScript
>
Skills fortes (um por linha; linha vazia para terminar):
> PostgreSQL
> Docker
>
Skills a evitar (um por linha; linha vazia para terminar):
> WordPress
> PHP
>
Frases de dealbreaker (um por linha; linha vazia para terminar):
> unpaid test
> free work
>
```

O prompt `>` é o prompt de item da lista. A linha `>` vazia encerra cada
lista; não use linhas separadas por vírgula para listas. Aspas, acentos e
vírgulas dentro de um item são preservados. Booleanos aceitam `s`/`sim` ou
`n`/`não` (e `y`/`yes`/`no`); Enter aceita o padrão. Chat id vazio grava
`[telegram]` como comentário, não como seção ativa.

### `config-check`

Valida os dois arquivos TOML. Com `--imap`, também exige usuário e senha de app
do IMAP. Com `--delivery`, exige também `[telegram]`, `chat_id` e a variável do
token quando `notify.dry_run = false`; não chama a rede e não faz nada quando
`dry_run = true`. Configuração ou sintaxe TOML inválida retorna o código 2. Para
`run`, `backfill`, `daemon` e `add` com `notify.dry_run = false`, configure o ID
do chat do Telegram e defina a variável de ambiente indicada em
`telegram.token_env`. As notificações não passam para o console nesse modo.

Windows:
```powershell
.\scripts\workbot.cmd config-check
.\scripts\workbot.cmd config-check --imap
.\scripts\workbot.cmd config-check --delivery
```

Linux:
```bash
python3 -m workbot config-check
python3 -m workbot config-check --imap
python3 -m workbot config-check --delivery
```

### `selftest`

Checa o banco, faz login no IMAP e abre a mailbox, chama o `getMe` do Telegram e
lista os modelos grátis do primeiro provedor. Imprime `ok`, `skip` ou `fail` por
item. Integração não configurada vira `skip`, não falha. O código de saída é `1`
só quando algo `fail`.

## E-mail e parsing

### `inspect-mail ARQUIVO [--json]`

Faz o parse de um `.eml` e imprime todos os campos que o pipeline veria. Não
grava no banco e não notifica.

Windows:
```powershell
.\scripts\workbot.cmd inspect-mail samples/alerta.eml
.\scripts\workbot.cmd inspect-mail samples/alerta.eml --json
```

Linux:
```bash
python3 -m workbot inspect-mail samples/alerta.eml
python3 -m workbot inspect-mail samples/alerta.eml --json
```

Use `--json` para comparar dois layouts ou anexar um exemplo a um relato de bug.

### `reparse [--oldest N | --latest N] [--rescore]`

Percorre os payloads MIME crus guardados no SQLite e roda o parser atual de
novo. Insere ou atualiza vagas, incrementa `parse_version` e nunca notifica.

Com `--rescore`, também refaz o gate e o LLM sobre as vagas atualizadas. Os
scores mudam; status, notificações e feedback não. Vaga rejeitada perde o score
guardado, para o banco não manter score de vaga que não passa mais nas regras.

`--oldest N` conta **e-mails** guardados em ordem de recebimento (mais antigo
primeiro), não vagas. Um e-mail que não é alerta conta no limite e não gera
vagas. `--rescore` só re-pontua as vagas dos e-mails processados naquela run.

Windows:
```powershell
.\scripts\workbot.cmd reparse
.\scripts\workbot.cmd reparse --oldest 10
.\scripts\workbot.cmd reparse --latest 2
.\scripts\workbot.cmd reparse --rescore
```

Linux:
```bash
python3 -m workbot reparse
python3 -m workbot reparse --oldest 10
python3 -m workbot reparse --latest 2
python3 -m workbot reparse --rescore
```

`--latest N` processa os N e-mails mais recentes guardados; `--oldest N`
processa os N mais antigos. São mutuamente exclusivos. Nenhum conta vagas,
apenas e-mails.

### `redispatch (--url URL | --latest N) [--json]`

Recarrega vagas held/skipped, roda o gate de regras de novo e envia as
aprovadas pela política atual com o score guardado. Não faz reparse nem
rescore e não chama o LLM. `--latest` conta vagas elegíveis; `--url` seleciona
uma URL canônica. Vagas antigas são puladas; falha no gate vira `rejected`.

Windows:
```powershell
.\scripts\workbot.cmd redispatch --latest 1
.\scripts\workbot.cmd redispatch --url "https://www.upwork.com/jobs/~02..."
```

Linux:
```bash
python3 -m workbot redispatch --latest 1
python3 -m workbot redispatch --url "https://www.upwork.com/jobs/~02..."
```

### `review (--url URL | --latest N) [--json]`

Reavalia vagas rejeitadas guardadas e move apenas as suspeitas de truncamento
(rejeição só por `no_core` mais `… more` / `... more`) para o status `review`.
Envia mensagem de revisão e nunca cria score nem alerta. `--latest` conta vagas
rejeitadas; `--url` seleciona uma.

Windows:
```powershell
.\scripts\workbot.cmd review --latest 5
.\scripts\workbot.cmd review --url "https://www.upwork.com/jobs/~02..."
```

Linux:
```bash
python3 -m workbot review --latest 5
python3 -m workbot review --url "https://www.upwork.com/jobs/~02..."
```

## Rodando o pipeline

### `replay ARQUIVO [--bootstrap] [--no-llm]`

Pipeline completo sobre um arquivo, sem IMAP. Usa o banco configurado e imprime
no console. Útil para testar mudança de parser ou de prompt.

### `run [--bootstrap] [--no-llm]`

Um ciclo de IMAP: busca e-mail novo, faz parse, gate, score e dispatch. Respeita
`notify.dry_run`.

### `backfill`

Atalho para `run --bootstrap`. Marca todas as vagas existentes como vistas sem
notificar. Rode uma vez depois de instalar, antes do primeiro alerta real.

### `daemon [--no-llm]`

Loop contínuo com lock file. Recusa iniciar quando outro daemon já está rodando.
Faz polling do IMAP a cada `app.poll_seconds`, atende comandos do Telegram,
grava log e heartbeat.

### `stop`

Lê `daemon.pid`, envia SIGTERM, confirma que o lock foi liberado e informa o
PID. Sem daemon rodando, imprime `nenhum daemon rodando` e sai com 0.

Windows:
```powershell
.\scripts\workbot.cmd stop
```

Linux:
```bash
python3 -m workbot stop
```

Para subir de novo, rode o daemon (`.\scripts\workbot.cmd daemon` no Windows,
`python3 -m workbot daemon` no Linux) ou o atalho da Startup no Windows com
`wscript`. No Linux com systemd, `systemctl --user start workbot`.

## Entrada manual

### `add URL [--text TEXTO] [--title TITULO]`

Cria uma vaga a partir da URL e da descrição, roda o mesmo gate e score, e faz o
dispatch. Útil quando a vaga chega fora do e-mail de alerta.

Windows:
```powershell
.\scripts\workbot.cmd add "https://www.upwork.com/jobs/~01abc" --text "Descrição da vaga..."
```

Linux:
```bash
python3 -m workbot add "https://www.upwork.com/jobs/~01abc" --text "Descrição da vaga..."
```

## Inspeção e dados

### `status`

Mostra caminho do banco, PID do daemon, estado de bootstrap, último poll, último
UID, UIDVALIDITY da caixa, falhas de LLM, contadores, contagem de feedback e
as últimas vagas com status, score e timestamp do último parse/status.

### `show URL`

Visão somente leitura de uma vaga. Canonicaliza a `URL` (remove parâmetros de
tracking) e imprime título, status, veredito e motivos das regras, detalhes do
score guardado, notificações da mais recente para a mais antiga e o último
feedback. URL desconhecida imprime erro em stderr e sai com `2`. Nenhuma tabela
é alterada.

Windows:
```powershell
.\scripts\workbot.cmd show "https://www.upwork.com/jobs/~..."
```

Linux:
```bash
python3 -m workbot show "https://www.upwork.com/jobs/~..."
```

### `rejected [--days N]`

Lista vagas cujo status atual é `rejected` ou `skip`, com os motivos de regra
guardados (se houver) e o timestamp da decisão. O status exibido é o atual:
vagas puladas aparecem como `[skip]` e com motivo derivado (por exemplo
`score muito baixo (35 < 55)` ou `verdict skip do LLM`). Vagas em `review` ficam
de fora porque são enviadas ao Telegram para revisão e não são tratadas como
rejeitadas. `--days` tem padrão `7`; `0` significa todo o período; valor negativo
sai com `2`. A janela usa `rules.created_at`, com fallback para `jobs.updated_at`
quando não há linha de regra. Nunca altera nenhuma tabela.

Windows:
```powershell
.\scripts\workbot.cmd rejected
.\scripts\workbot.cmd rejected --days 0
```

Linux:
```bash
python3 -m workbot rejected
python3 -m workbot rejected --days 0
```

### `stats`

Imprime os contadores do banco em JSON. Serve para scripts ou para a página de
portfólio.

### `feedback [--days N] [--json]`

Mostra o relatório de feedback: vagas avaliadas, 👍/👎, precisão entre alertas
avaliados, score médio por sinal, faixas de score e as vagas 👎 recentes. É
descritivo; não sugere mudança de perfil e não grava arquivo nenhum.

Windows:
```powershell
.\scripts\workbot.cmd feedback
.\scripts\workbot.cmd feedback --days 30
.\scripts\workbot.cmd feedback --json
```

Linux:
```bash
python3 -m workbot feedback
python3 -m workbot feedback --days 30
python3 -m workbot feedback --json
```

`--days 0` (padrão) usa todo o feedback. Alertas individuais e mensagens de
resumo têm botões de feedback; vagas held e skipped não têm.

### `llm-models`

Lista os modelos com preço de prompt zero no primeiro provedor configurado.
Exige a chave do provedor. Use quando um ID de modelo grátis mudar.

## Demo

### `fake-run`

Roda o pipeline inteiro sobre um e-mail de demonstração embutido no pacote, em
um banco temporário, com o LLM desligado. Determinístico e offline, usado pelo
CI; funciona no pacote instalado e no clone.

## Comandos do Telegram

Com o daemon rodando e `telegram.chat_id` definido:

| Comando | Efeito |
|---|---|
| `/job <link> <descrição>` | Pontua uma vaga manualmente |
| `/status` | Último UID, último poll e contadores |
| `/stats` | Contadores do banco |
| `/last` | Últimas vagas |
| `/help` | Lista de comandos |

Os cartões de alerta também têm os botões `Open job`, `👍` e `👎`. O feedback é
guardado no SQLite e nunca altera o perfil automaticamente.

## Variáveis de ambiente

| Variável | Usada por |
|---|---|
| `WORKBOT_IMAP_PASSWORD` | Senha de app do IMAP |
| `WORKBOT_TELEGRAM_TOKEN` | Token do bot do Telegram |
| `OPENROUTER_API_KEY` | Cadeia de modelos grátis |
| `DEEPSEEK_API_KEY` | Fallback pago |
| `WORKBOT_CONFIG` | Caminho alternativo do config |
| `WORKBOT_PROFILE` | Caminho alternativo do profile |
| `WORKBOT_LANG` | Sobrescreve o idioma |
| `WORKBOT_PYTHON` | Caminho explícito do interpretador para os bootstraps Linux/Windows (e o launcher do Windows) |
| `SSL_CERT_FILE` | Bundle de CA, definido pelo launcher quando necessário |

No Linux, o CLI também carrega variáveis ausentes de
`~/.config/workbot/env`; o `scripts/bootstrap.sh` grava esse arquivo com modo
`600`. No Windows, o comando instalado hidrata o registro do usuário e o
launcher também carrega o bundle de CA.

## Arquivos de runtime

Em `app.data_dir`, por padrão `.workbot/`:

| Arquivo | Significado |
|---|---|
| `workbot.db` | Banco SQLite |
| `workbot.log` | Log rotativo |
| `daemon.lock` | Lock de instância |
| `daemon.pid` | PID do daemon em execução |
| `backups/` | Backups do banco feitos pelo `deploy.ps1` |
