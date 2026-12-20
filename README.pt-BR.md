# WorkBot

[![CI](https://github.com/GabrielNFR/Workbot/actions/workflows/ci.yml/badge.svg)](https://github.com/GabrielNFR/Workbot/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/GabrielNFR/Workbot?label=release)](https://github.com/GabrielNFR/Workbot/releases/latest)

[English](README.md) | [Português](README.pt-BR.md)

Filtro pessoal de vagas do Upwork: lê os alertas por e-mail, aplica as suas regras, pontua os matches com um LLM e manda no Telegram todo match que passa nas regras, com o score, link direto e um botão de feedback.

O robô **não acessa o Upwork**. Ele lê a sua caixa de e-mail, decide, armazena e avisa. Quem gera o alerta é o canal oficial (Freelancer Plus) ou qualquer fonte que você plugue depois.

```
e-mail de alerta -> IMAP -> parser -> dedupe (SQLite) -> regras -> LLM -> Telegram
                                                                          |
                                                                você: 👍 / 👎 -> feedback (SQLite)
```

O feedback é guardado como o último voto por vaga. O `workbot status` conta e o `workbot feedback` mostra contagens, precisão e vagas 👎 recentes; nada altera regras ou scores automaticamente.

## Instalando e rodando os comandos

O WorkBot é instalável como pacote Python, sem dependências de runtime
(Python 3.11+). A partir de um clone:

```bash
uv tool install .
workbot version
```

Rode `uv tool install .` para ter um comando `workbot` permanente. No Windows,
prefira `.\scripts\workbot.cmd` (ou `bootstrap.cmd`) para o daemon/autostart.
Para testar o checkout sem instalar:

```bash
uvx --from . workbot version
```

Os launchers do clone continuam funcionando:

| Plataforma | Forma pelo clone |
|---|---|
| Windows (PowerShell) | `.\scripts\workbot.cmd <comando>` |
| Linux | `python3 -m workbot <comando>` |

Exemplo: `.\scripts\workbot.cmd status` no Windows,
`python3 -m workbot status` no Linux. O comando instalado aceita os mesmos
argumentos; `uvx --from . workbot <comando>` usa o código do checkout.

O `workbot` lê `config.toml` do diretório atual (ou `--config`). Caminhos
relativos em `app.data_dir` resolvem contra o diretório do arquivo de config;
rodar o comando instalado da raiz do clone usa o mesmo banco `.workbot` do
launcher.

No Windows, o comando instalado carrega automaticamente os mesmos segredos do
registro do usuário e o bundle de CA que o launcher carrega. O bootstrap também
registra `WORKBOT_CONFIG` e `WORKBOT_PROFILE` no ambiente do usuário, então o
`workbot` funciona de qualquer diretório depois de um bootstrap.

No Linux, o comando instalado e o `python3 -m workbot` carregam
`~/.config/workbot/env` automaticamente. O `scripts/bootstrap.sh` grava esse
arquivo com modo `600` e registra os caminhos de config/profile nele.

O comando instalado é um snapshot do pacote. Depois de atualizar o repositório,
rode `uv tool install . --force --reinstall`; `uvx --from .` sempre usa o
checkout. Se o shell não encontrar `workbot`, adicione o diretório bin do uv ao
PATH (por exemplo com `uv tool update-shell`) ou abra um terminal novo.

## O problema

Alertas de vaga chegam rápido, mas chegam crus: budget baixo, cliente sem histórico, stack fora do perfil, escopo vago. Triar à mão custa Connects e atenção. E os filtros nativos não sabem o que é "bom para você".

O WorkBot transforma a sua lista de requisitos em um gate determinístico mais um score explicável, com histórico e feedback guardados para você inspecionar.

## Como funciona

1. **Ingestão**: um poll de 2 minutos no IMAP lê apenas e-mails do remetente configurado. O e-mail cru é guardado comprimido com a versão do parser, para reprocessar quando o layout mudar.
2. **Parser**: não depende de classes CSS. Encontra os links `upwork.com/jobs/~…` no HTML, recorta o texto em volta e extrai título, budget, cliente, propostas e data. Campo ausente vira `null`; o gate não rejeita por ausência.
3. **Regras**: piso hourly (comparado com o **teto** da faixa), piso fixo, dealbreakers, skills core, pagamento verificado e teto de propostas. Barato, determinístico e auditável. Uma rejeição causada só pela falta de skill core numa descrição truncada (`… more`) vira mensagem de revisão manual em vez de ser descartada.
4. **LLM**: só o que passou nas regras é pontuado, em lote de 8. Cadeia: modelo free fixo, depois o router `openrouter/free`, e só então o provedor pago. O pago só entra quando os free falham objetivamente (429, timeout, JSON inválido). Score 0-100 com motivos, riscos e um ângulo de abordagem. Seções como **Must have**, **Minimum Requirements** e **Pré-requisitos** são um OU: o gate determinístico as interpreta e rejeita com o motivo `hard_requirements` antes do LLM quando nenhum item concreto bate com core/strong; descrições truncadas passam por fora desse check para preservar a fila de revisão, e a flag `hard_requirements_met` do LLM continua como fallback.
5. **Dispatch**: toda vaga que passa nas regras, nos hard requirements e em `notify.min_score` (padrão 55) vira alerta individual com o score; vaga abaixo do piso ou com verdict `skip` é pulada. Mais de 3 alertas em 10 minutos ou 6 em uma hora ficam held e viram um resumo. Vagas com mais de `gates.max_job_age_hours` são puladas. O score não decide mais alerta versus digest, mas é um piso de qualidade; vaga sem score ainda alerta.
6. **Feedback**: 👍/👎 são guardados como o último voto por vaga e aparecem no `workbot status` e no `workbot feedback`; nada muda sozinho.

## Por que essas decisões

- **E-mail em vez de raspagem.** O Upwork proíbe automação de navegador e derruba contas por isso. Ler o próprio e-mail não toca no site; é o único caminho automático que mantém a conta fora do risco.
- **Biblioteca padrão, zero dependências de runtime.** `imaplib`, `email`, `html.parser`, `sqlite3`, `urllib`, `tomllib`. Roda em qualquer Python 3.11+; a instalação é opcional (`uv tool install .` ou `uvx --from .`) e o clone não precisa de build.
- **Regras antes do LLM.** Corta custo e latência; o modelo recebe poucas vagas por ciclo e responde em JSON validado.
- **Fonte atrás de interface.** Se o canal mudar (webhook, outro provedor), muda um adapter e o resto fica.

## Requisitos

- Python 3.11+ (testado em 3.12 e 3.13).
- Windows ou Linux. Launcher, autostart e forma de parar diferem; veja [docs/platforms.md](docs/platforms.md).
- Um e-mail com IMAP e senha de app (Gmail: 2FA mais senha de app).
- Um bot no Telegram (via [@BotFather](https://t.me/BotFather)) e o seu `chat_id`.
- Opcional: chave do OpenRouter (modelo grátis) e/ou DeepSeek (fallback pago).

## Setup

Escolha a sua plataforma e siga o guia passo a passo:

| Plataforma | Guia | Comando do dia a dia |
|---|---|---|
| Windows | [quickstart-windows.pt-BR.md](docs/quickstart-windows.pt-BR.md) | `.\scripts\workbot.cmd <comando>` |
| Linux | [quickstart-linux.pt-BR.md](docs/quickstart-linux.pt-BR.md) | `python3 -m workbot <comando>` |

No Windows, `.\scripts\bootstrap.cmd` detecta o Python, roda `workbot init`, pede os segredos com entrada oculta, valida e oferece `backfill` e autostart. No Linux, `./scripts/bootstrap.sh` faz o mesmo via Bash e grava os segredos em `~/.config/workbot/env`; o comando e o systemd leem esse arquivo.

Primeira vez no lado do Upwork? [docs/setup-upwork-gmail.pt-BR.md](docs/setup-upwork-gmail.pt-BR.md) mostra Freelancer Plus, preferências do alerta, filtro do Gmail, senha de app e o label que o WorkBot lê.

A comparação entre plataformas (caminhos, autostart, sinais) está em [docs/platforms.pt-BR.md](docs/platforms.pt-BR.md).

## Idioma

As mensagens saem em inglês ou português do Brasil, definido uma vez no config:

```toml
[app]
language = "pt-BR"   # ou "en"
```

`--lang` e `WORKBOT_LANG` sobrescrevem por uma execução. A configuração cobre os cards do Telegram, a saída do CLI, os comandos manuais e os motivos das regras. Logs ficam em inglês. Motivos já gravados no SQLite mantêm o idioma da época.

## Uso

| O que faz | Windows | Linux |
|---|---|---|
| Cria config/perfil interativamente | `.\scripts\workbot.cmd init` | `python3 -m workbot init` |
| Inspeciona um e-mail | `.\scripts\workbot.cmd inspect-mail arquivo.eml` | `python3 -m workbot inspect-mail arquivo.eml` |
| Roda o pipeline sobre um e-mail | `.\scripts\workbot.cmd replay arquivo.eml` | `python3 -m workbot replay arquivo.eml` |
| Um ciclo de leitura | `.\scripts\workbot.cmd run` | `python3 -m workbot run` |
| Loop contínuo | `.\scripts\workbot.cmd daemon` | `python3 -m workbot daemon` |
| Para o daemon | `.\scripts\workbot.cmd stop` | `python3 -m workbot stop` |
| Reprocessa e-mails; rescore opcional | `.\scripts\workbot.cmd reparse --rescore` | `python3 -m workbot reparse --rescore` |
| Reenvia vagas held/skipped pela política atual | `.\scripts\workbot.cmd redispatch --latest 1` | `python3 -m workbot redispatch --latest 1` |
| Move rejeições suspeitas de truncamento para revisão | `.\scripts\workbot.cmd review --url <url>` | `python3 -m workbot review --url <url>` |
| Marca o e-mail existente como visto | `.\scripts\workbot.cmd backfill` | `python3 -m workbot backfill` |
| Pontua uma vaga colada | `.\scripts\workbot.cmd add <url> --text "..."` | `python3 -m workbot add <url> --text "..."` |
| Estado, PID e últimas vagas com score e timestamp | `.\scripts\workbot.cmd status` | `python3 -m workbot status` |
| Mostra regras, score, notificações e feedback de uma vaga | `.\scripts\workbot.cmd show <url>` | `python3 -m workbot show <url>` |
| Lista vagas rejeitadas e puladas com motivos | `.\scripts\workbot.cmd rejected --days 7` | `python3 -m workbot rejected --days 7` |
| Contadores em JSON | `.\scripts\workbot.cmd stats` | `python3 -m workbot stats` |
| Relatório de feedback | `.\scripts\workbot.cmd feedback` | `python3 -m workbot feedback` |
| Lista modelos de preço zero | `.\scripts\workbot.cmd llm-models` | `python3 -m workbot llm-models` |
| Demo offline | `.\scripts\workbot.cmd fake-run` | `python3 -m workbot fake-run` |

No Telegram, depois que o daemon estiver rodando: `/job <link> <descrição>`, `/status`, `/stats`, `/last`, `/help`.

`status` lista as últimas vagas com status, score e timestamp de criação. `redispatch` reavalia vagas held/skipped e as envia pela política atual; não faz reparse nem rescore.

## Perfil de requisitos

`profile.toml` é o coração do filtro:

```toml
[identity]
headline = "Back-end (Java/Spring, Python/Django). Início de carreira."
summary = "Estudante de CS, primeira oportunidade. Projetos com Spring Boot, Django e C."

[rates]
hourly_min_usd = 20     # compara com o teto da faixa: $10-$25/h passa
fixed_min_usd = 100     # trabalho curto e simples acima disso é bem-vindo

[skills]
core = ["Java", "Spring", "Python", "Django", "React", "TypeScript"]
strong = ["Spring Boot", "PostgreSQL", "Docker", "GitHub Actions", "AWS"]
avoid = ["WordPress", "PHP"]

[dealbreakers]
phrases = ["unpaid test", "teste gratis", "agencia apenas"]
```

Como ler:

- `core` é um gate "OU": basta uma aparecer na vaga para ela passar. Só entram tecnologias concretas; termo genérico como "API" ou "Web Development" deixaria passar tudo.
- `strong` é contexto para o LLM, sem cortar vaga.
- `summary` diz ao modelo o seu nível. Ele penaliza vaga muito acima (5+ anos, liderança) e valoriza vaga coerente com início de carreira.
- `avoid` corta stack que você não quer manter.

O matching normaliza acentos e separadores (`Node.js` = `node js`) e exige fronteira de palavra (`react` não casa com `reactive`).

## Testes e CI

```bash
python -m unittest discover -s tests -t . -v     # 203 testes, 100% offline
python -m workbot fake-run                       # demo determinística do pipeline
python scripts/check_repo_hygiene.py             # segredos e artefatos versionados
```

O CI (GitHub Actions) roda em Ubuntu e Windows: compile, suíte offline, `config-check`, `fake-run`, higiene, os checks de bootstrap do Linux e do Windows e um job de wheel com instalação e smoke de `uvx`. Nenhum segredo, nenhuma chamada de rede nos testes.

## Estrutura

```
workbot/            núcleo (config, store, pipeline, dispatch, cli)
  i18n.py, locales/ catálogos de mensagens en e pt-BR
  sources/          imap_alert, manual (Telegram)
  parse/            htmltext, extract, upwork_email
  analyze/          rules, llm, prompt
  notify/           telegram, console
tests/              fixtures e testes offline
scripts/            workbot.cmd/.ps1, bootstrap.cmd/.ps1, bootstrap.sh, bootstrap_config.py, python-detect, install-systemd, uninstall-systemd, install-autostart, install-task, deploy, check_repo_hygiene
docs/architecture.md  fluxos, contrato de dados, modos de falha (inglês)
docs/features.md      lista completa de features (inglês)
docs/commands.pt-BR.md      referência completa do CLI
docs/platforms.pt-BR.md     Windows vs Linux
docs/setup-upwork-gmail.pt-BR.md  alertas do Upwork e label do Gmail
docs/quickstart-windows.pt-BR.md  passo a passo no Windows
docs/quickstart-linux.pt-BR.md    passo a passo no Linux
```

Mais detalhes em [arquitetura](docs/architecture.md) e [features](docs/features.md) (em inglês), [comandos](docs/commands.pt-BR.md), [plataformas](docs/platforms.pt-BR.md) e nos guias de [Windows](docs/quickstart-windows.pt-BR.md) e [Linux](docs/quickstart-linux.pt-BR.md).

## Limites e responsabilidade

- O WorkBot só lê e-mails. Ele não faz login, não abre página do Upwork e não automatiza sua conta.
- Usar o canal oficial de alertas (Freelancer Plus) é o caminho suportado. Ferramentas de terceiros que varrem o Upwork estão na zona cinzenta da política da plataforma; este projeto não faz isso.
- O score é um apoio à decisão, não uma garantia. A decisão de gastar Connects continua sua.
- Segredos vivem em variáveis de ambiente; `config.toml` e `profile.toml` não são versionados.

## Roadmap

- [ ] **Resumo diário e relatório semanal de precisão.** Uma mensagem opcional por dia com os matches do dia, mais um balanço semanal de alertas, 👍 e falsos positivos.
- [ ] **Página de portfólio com histórico anonimizado.** Página estática gerada do banco com contagens, distribuição de scores e resultados, sem nomes de cliente nem URLs de vaga.

## Contribuição e segurança

Veja [CONTRIBUTING.md](CONTRIBUTING.md) para os checks locais e o escopo, e
[SECURITY.md](SECURITY.md) para relato privado de vulnerabilidade e manuseio de
segredos. Os dois estão em inglês.

## Licença

MIT.
