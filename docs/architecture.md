# Arquitetura

## Visão

```
┌──────────────┐   IMAP    ┌─────────────────────────────────────────────┐
│ provedor de  │ ────────▶ │ workbot daemon (Python, stdlib)             │
│ e-mail       │           │                                             │
└──────────────┘           │  sources/imap_alert  →  parse/upwork_email  │
                           │        │                     │              │
                           │        ▼                     ▼              │
                           │     SQLite  ◀───────  analyze/rules         │
                           │        │                     │              │
                           │        │                     ▼              │
                           │        │              analyze/llm (chain)   │
                           │        ▼                     │              │
                           │     dispatch  ◀──────────────┘              │
                           │        │                                    │
                           └────────┼────────────────────────────────────┘
                                    ▼
                              notify/telegram
```

O daemon nunca inicia conexão com o Upwork. Só IMAP, LLM e Telegram.

## Contrato de dados

`Job` é o único formato que atravessa o pipeline:

| Campo | Origem | Uso |
|---|---|---|
| `url` / `canonical_url` | link do e-mail | identidade e dedupe |
| `ext_id` | id extraído do link | debug |
| `title`, `description` | bloco de texto do card | regras + LLM |
| `job_type`, `budget_min_usd`, `budget_max_usd`, `budget_raw` | parser | piso de preço |
| `client.payment_verified`, `client.rating`, `client.total_spent_usd` | parser | gate de qualidade |
| `proposals_raw` | parser | teto de propostas |
| `posted_at`, `posted_source` | parser | idade / resumo |
| `parse_version` | parser | `reparse` sem baixar de novo |

`RulesVerdict` (`pass`/`reject` + motivos) e `Score` (0-100, verdict, fits, gaps, risks, angle) são persistidos por vaga. O `Score` fica `null` quando o LLM está desligado: nesse caso o alerta sai marcado como "análise simplificada" — o sistema não inventa número.

## Fluxos

### F1 — ciclo normal

1. `fetch()` busca UIDs novos (`UID n:*`), baixa RFC822 e grava o MIME comprimido; dedupe por `Message-ID`.
2. Parser gera `Job[]`; dedupe por id do job.
3. Cada vaga nova passa pelo gate: budget, dealbreakers, skill core, cliente, propostas.
4. Sobras vão em lotes de 8 para o LLM. A cadeia tenta o modelo free fixo, depois o router `openrouter/free`, e só então o provedor pago. O prompt carrega headline, resumo do freelancer (nível e provas), pisos, skills core/fortes/evitar e dealbreakers.
5. Dispatch: alerta, segura para resumo, ou descarta. Feedback vai para o SQLite.

### F2 — manual

`/job` (Telegram) ou `workbot add` criam `Job` com `source=manual` e entram no mesmo gate/score.

### F3 — retorno após máquina desligada

IMAP é stateful: e-mails não expiram. Na volta, tudo é processado; vagas com mais de `max_job_age_hours` não viram alerta individual, apenas linha do resumo.

### F4 — primeira execução

`backfill` marca tudo como visto, sem notificar. Só o próximo e-mail gera alerta — evita a explosão de mensagens no primeiro run.

### F5 — falhas

| Falha | Comportamento |
|---|---|
| Layout do e-mail mudou | parser devolve `notes`; log + aviso; `reparse` após correção |
| IMAP fora / senha revogada | ciclo falha, heartbeat avisa após 3 h |
| LLM 429/timeout/JSON inválido | tenta o próximo provedor; 3 falhas → modo só-regras |
| Telegram 429 | erro registrado; próximo ciclo tenta de novo |
| Banco travado | WAL + writer único |
| Duas instâncias | dedupe por `Message-ID` evita alerta duplicado; lockfile de processo está no roadmap |

## Estados de uma vaga

```
new → rejected
    → queued → scored → notified
                      → held → digested
    → seen (bootstrap)
```

## Decisões

- **Sem dependências.** O valor do projeto é o julgamento, não a plumbing. Stdlib reduz superfície de ataque e facilita rodar em qualquer máquina.
- **Parser tolerante.** O layout do alerta não é nosso contrato; o único invariante é o link da vaga. Texto cru fica guardado com versão para reprocessar.
- **Cadeia de LLM por falha, não por qualidade.** Escalar por "achei o score baixo" tornaria o custo imprevisível e os scores incomparáveis.
- **Sem silêncio noturno.** O usuário controla o silêncio no próprio Telegram; o sistema só limita volume.
- **Resumo em vez de enxurrada.** Mais de 3 alertas em 10 min, ou 6 na hora, viram uma mensagem.
- **Nada de segredo em arquivo.** Chaves só em variáveis de ambiente; CI falha se aparecer padrão de segredo versionado.

## Runtime no Windows

- `scripts/workbot.cmd` chama `workbot.ps1`, que hidrata `WORKBOT_IMAP_PASSWORD`, `WORKBOT_TELEGRAM_TOKEN`, `OPENROUTER_API_KEY` e `DEEPSEEK_API_KEY` a partir do registro do usuário e define `SSL_CERT_FILE` quando encontra um bundle local (msys/Git). Isso evita depender de "abrir um terminal novo" depois de `setx`.
- Início automático: `install-autostart.ps1` grava um `.vbs` na pasta Startup do usuário. Sem admin, sem Task Scheduler. `uninstall-autostart.ps1` remove.
- Alternativa com reinício em caso de falha: `install-task.ps1`, quando o Task Scheduler permite criar a tarefa.
- Logs em `.workbot/workbot.log`, rotativo, com o mesmo formato do console.
- O daemon não tem lockfile: rodar `daemon` duas vezes duplica o polling. A dedupe por `Message-ID` impede alerta duplicado, mas lockfile e comando `stop` estão no roadmap.

## CI/CD

- CI: matriz Ubuntu/Windows, Python 3.13, compile + testes offline + `config-check` + `fake-run` + higiene.
- Release: tag `vX.Y.Z` gera zip via `git archive`.
- Deploy manual: backup do SQLite → checkout da tag → `selftest` (config, banco, IMAP, Telegram, LLM) → restart da tarefa agendada, ou aviso para reiniciar o autostart manualmente → `status`; rollback automático para a tag anterior se algo falhar.
- Migrations são aditivas: código antigo consegue ler o banco novo, então rollback não corrompe dados.
