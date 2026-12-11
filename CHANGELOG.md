# Changelog

## 0.2.0 — em desenvolvimento

- Cadeia de LLM com modelo free fixo, router `openrouter/free` e provedor pago como último recurso. O score registra qual provedor respondeu.
- Perfil ganhou `summary` (nível e provas). O prompt penaliza vaga muito acima do nível declarado.
- Launcher Windows `scripts/workbot.ps1` e `workbot.cmd`: hidrata segredos e bundle de CAs a partir do registro.
- Início automático no login pela pasta Startup (`install-autostart.ps1` e `uninstall-autostart.ps1`).
- `fake-run` ficou determinístico: a fixture antiga não cai mais no gate de idade.
- Suíte com 77 testes offline.

## 0.1.0 — em desenvolvimento

Primeira versão do núcleo, validada offline.

- Leitura de alertas por IMAP, com dedupe por `Message-ID` e e-mail cru comprimido.
- Parser tolerante a layout: extrai vagas pelo link, sem depender de classes CSS.
- Gate determinístico: piso hourly/fixo, dealbreakers, skill core, cliente, propostas.
- Score por LLM com cadeia grátis → pago, JSON validado e fallback só-regras.
- Dispatch com limiares, resumo por agrupamento e teto por hora.
- Notificação no Telegram com botões de feedback; modo console para dry-run.
- CLI: `config-check`, `selftest`, `inspect-mail`, `replay`, `run`, `daemon`, `backfill`, `add`, `status`, `stats`, `llm-models`, `fake-run`.
- 75+ testes offline, CI em Ubuntu e Windows, checagem de segredos e artefatos.
