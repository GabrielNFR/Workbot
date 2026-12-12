# WorkBot

[English](README.md) | [Português](README.pt-BR.md)

Filtro pessoal de vagas do Upwork: lê os alertas por e-mail, aplica as suas regras, pontua o que sobrou com um LLM e manda no Telegram só o que vale gastar Connects, com link direto e um botão de feedback.

O robô **não acessa o Upwork**. Ele lê a sua caixa de e-mail, decide, armazena e avisa. Quem gera o alerta é o canal oficial (Freelancer Plus) ou qualquer fonte que você plugue depois.

```
e-mail de alerta -> IMAP -> parser -> dedupe (SQLite) -> regras -> LLM -> Telegram
                                                          ^
                                                    você: 👍 / 👎
```

## O problema

Alertas de vaga chegam rápido, mas chegam crus: budget baixo, cliente sem histórico, stack fora do perfil, escopo vago. Triar à mão custa Connects e atenção. E os filtros nativos não sabem o que é "bom para você".

O WorkBot transforma a sua lista de requisitos em um gate determinístico mais um score explicável, com histórico e feedback para calibrar.

## Como funciona

1. **Ingestão**: um poll de 2 minutos no IMAP lê apenas e-mails do remetente configurado. O e-mail cru é guardado comprimido com a versão do parser, para reprocessar quando o layout mudar.
2. **Parser**: não depende de classes CSS. Encontra os links `upwork.com/jobs/~…` no HTML, recorta o texto em volta e extrai título, budget, cliente, propostas e data. Campo ausente vira `null`; o gate não rejeita por ausência.
3. **Regras**: piso hourly (comparado com o **teto** da faixa), piso fixo, dealbreakers, skills core, pagamento verificado e teto de propostas. Barato, determinístico e auditável.
4. **LLM**: só o que passou nas regras é pontuado, em lote de 8. Cadeia: modelo free fixo, depois o router `openrouter/free`, e só então o provedor pago. O pago só entra quando os free falham objetivamente (429, timeout, JSON inválido). Score 0-100 com motivos, riscos e um ângulo de abordagem.
5. **Dispatch**: 72 ou mais alerta, 55-71 entra em resumo, mais de 12h entra em resumo, mais de 3 em 10 minutos vira um resumo, teto de 6 por hora.
6. **Feedback**: 👍/👎 ficam no SQLite; `workbot stats` mostra a precisão e sugere ajuste de perfil (nada muda sozinho).

## Por que essas decisões

- **E-mail em vez de raspagem.** O Upwork proíbe automação de navegador e derruba contas por isso. Ler o próprio e-mail não toca no site; é o único caminho automático que mantém a conta fora do risco.
- **Biblioteca padrão, zero dependências.** `imaplib`, `email`, `html.parser`, `sqlite3`, `urllib`, `tomllib`. Roda em qualquer Python 3.11+, sem `pip install`, sem build, sem supply chain.
- **Regras antes do LLM.** Corta custo e latência; o modelo recebe poucas vagas por ciclo e responde em JSON validado.
- **Fonte atrás de interface.** Se o canal mudar (webhook, outro provedor), muda um adapter e o resto fica.

## Requisitos

- Python 3.11+ (testado em 3.12 e 3.13).
- Um e-mail com IMAP e senha de app (Gmail: 2FA mais senha de app).
- Um bot no Telegram (via [@BotFather](https://t.me/BotFather)) e o seu `chat_id`.
- Opcional: chave do OpenRouter (modelo grátis) e/ou DeepSeek (fallback pago).

## Setup

```bash
git clone https://github.com/GabrielNFR/Workbot.git workbot && cd workbot

# 1. config e perfil
cp config.example.toml config.toml
cp profile.example.toml profile.toml
# edite os dois (o profile é a sua lista de requisitos)

# 2. segredos (nunca em arquivo versionado)
setx WORKBOT_IMAP_PASSWORD "xxxx xxxx xxxx xxxx"
setx WORKBOT_TELEGRAM_TOKEN "123456:ABC..."
setx OPENROUTER_API_KEY "sk-or-..."
setx DEEPSEEK_API_KEY "sk-..."
# abra um terminal novo para as variáveis valerem

# 3. valide
python -m workbot config-check
python -m workbot selftest

# 4. primeira leitura: marca o que já existe como visto, sem notificar
python -m workbot backfill

# 5. ciclo único (dry-run por padrão: imprime em vez de enviar)
python -m workbot run

# 6. quando confiar: dry_run = false no config, depois
python -m workbot daemon
```

No Windows, use o launcher em vez de chamar o Python direto. Ele lê os segredos e o bundle de certificados do registro da sua conta e escolhe o interpretador disponível:

```powershell
.\scripts\workbot.cmd selftest
.\scripts\workbot.cmd daemon
```

Início automático no login, sem admin e sem Task Scheduler (pasta Startup por usuário):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\install-autostart.ps1
```

O script cria `WorkBot.vbs` em `%APPDATA%\...\Startup`, que sobe o daemon oculto. Remova com `uninstall-autostart.ps1`. Em máquinas onde o Task Scheduler funciona, `install-task.ps1` é a alternativa com reinício automático em caso de falha.

O launcher define `SSL_CERT_FILE` quando encontra um bundle local (msys ou Git). Com o Python oficial do python.org isso normalmente não é necessário.

Para reiniciar o daemon: `.\scripts\workbot.cmd stop` e depois suba o atalho da pasta Startup de novo (ou faça logoff e login). Um arquivo de lock impede um segundo daemon de fazer polling na mesma caixa; o `stop` lê o PID gravado ao lado do lock e encerra o processo. O log registra `daemon started (version=..., pid=...)`, então dá para confirmar qual build está rodando.

## Idioma

As mensagens saem em inglês ou português do Brasil, definido uma vez no config:

```toml
[app]
language = "pt-BR"   # ou "en"
```

`--lang` e `WORKBOT_LANG` sobrescrevem por uma execução. A configuração cobre os cards do Telegram, a saída do CLI, os comandos manuais e os motivos das regras. Logs ficam em inglês. Motivos já gravados no SQLite mantêm o idioma da época.

## Uso

| Comando | O que faz |
|---|---|
| `workbot inspect-mail arquivo.eml` | Mostra exatamente o que o parser extrai; `--json` para diff |
| `workbot replay arquivo.eml` | Roda o pipeline inteiro sobre um e-mail, sem IMAP |
| `workbot run` | Um ciclo de leitura |
| `workbot daemon` | Loop contínuo mais comandos do Telegram |
| `workbot stop` | Encerra o daemon que está com o lock |
| `workbot backfill` | Marca tudo como visto (use uma vez) |
| `workbot add <url> --text "..."` | Pontua uma vaga colada manualmente |
| `workbot status` / `stats` | Estado, contadores e feedback |
| `workbot llm-models` | Lista modelos com preço zero no provedor |
| `workbot fake-run` | Pipeline offline sobre a fixture, para CI/demo |

No Windows, prefixe com `.\scripts\workbot.cmd` (por exemplo `.\scripts\workbot.cmd status`). O `workbot` puro funciona quando o Python certo está no PATH e as variáveis já estão no processo.

No Telegram, depois que o daemon estiver rodando: `/job <link> <descrição>`, `/status`, `/stats`, `/last`, `/help`.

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
python -m unittest discover -s tests -t . -v     # 94 testes, 100% offline
python -m workbot fake-run                       # demo determinística do pipeline
python scripts/check_repo_hygiene.py             # segredos e artefatos versionados
```

O CI (GitHub Actions) roda em Ubuntu e Windows: compile, suíte offline, `config-check`, `fake-run` e a checagem de higiene. Nenhum segredo, nenhuma chamada de rede nos testes.

## Estrutura

```
workbot/            núcleo (config, store, pipeline, dispatch, cli)
  i18n.py, locales/ catálogos de mensagens en e pt-BR
  sources/          imap_alert, manual (Telegram)
  parse/            htmltext, extract, upwork_email
  analyze/          rules, llm, prompt
  notify/           telegram, console
tests/              fixtures e testes offline
scripts/            workbot.cmd/.ps1, install-autostart, install-task, deploy, check_repo_hygiene
docs/architecture.md
```

Mais detalhes de fluxo, contrato de dados e modos de falha em [docs/architecture.md](docs/architecture.md).

## Limites e responsabilidade

- O WorkBot só lê e-mails. Ele não faz login, não abre página do Upwork e não automatiza sua conta.
- Usar o canal oficial de alertas (Freelancer Plus) é o caminho suportado. Ferramentas de terceiros que varrem o Upwork estão na zona cinzenta da política da plataforma; este projeto não faz isso.
- O score é um apoio à decisão, não uma garantia. A decisão de gastar Connects continua sua.
- Segredos vivem em variáveis de ambiente; `config.toml` e `profile.toml` não são versionados.

## Roadmap

Feito:
- [x] **Mapear o layout real do e-mail de alerta.** Dois alertas redigidos estão em `tests/fixtures/emails/`; rating do cliente, budget em várias linhas e limpeza do rodapé estão cobertos por testes.

Próximos:
- [ ] **Comando `reparse`.** Reprocessar os e-mails crus já guardados no SQLite depois de mudar o parser, sem baixar de novo.
- [ ] **Adapter WhatsApp Cloud API.** Mesma interface `Notifier` do Telegram, com template aprovado, janela de 24 horas e custo por mensagem. Exige app Meta e um número.
- [ ] **Resumo diário e relatório semanal de precisão.** Uma mensagem opcional por dia com os matches do dia, mais um balanço semanal de alertas, 👍 e falsos positivos.
- [ ] **Fonte via webhook/RSS.** Um segundo adapter de `Source` para um feed pago ou webhook substituir o IMAP sem tocar em regras, score ou entrega.
- [ ] **Página de portfólio com histórico anonimizado.** Página estática gerada do banco com contagens, distribuição de scores e resultados, sem nomes de cliente nem URLs de vaga.

## Licença

MIT.
