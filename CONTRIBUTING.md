# Contributing

This is a personal project, maintained primarily for one user's workflow.
Issues and pull requests are welcome when they respect the scope below.

## Before you start

- Python 3.11+.
- The runtime is standard library only. Do not add a runtime dependency without
  discussing it first.
- Do not commit `config.toml`, `profile.toml`, `.workbot/`, real alert e-mails,
  API keys, bot tokens or app passwords.

## Local checks

Run from the project root:

```bash
python -m compileall -q workbot
python -m unittest discover -s tests -t . -v
python -m workbot --config config.example.toml --profile profile.example.toml config-check
python -m workbot fake-run
python scripts/check_repo_hygiene.py
```

The suite is offline. Do not add tests that need IMAP, Telegram, the LLM or the
network; use fixtures and fakes.

## Tests and fixtures

- Add a regression test for every bug fix.
- E-mail fixtures must be redacted: no personal address, name or token.
- Prefer small synthetic fixtures over real mail when the bug does not depend on
  the real layout.

## Style

- English identifiers and comments; user-facing strings go through `workbot/i18n.py`.
- Standard library over new packages.
- Follow the existing module boundaries: source, parser, rules, LLM, dispatch,
  notify, store.
- Keep `main` runnable at every commit.

## Scope boundaries

- No Upwork login, scraping or browser automation.
- No automatic bidding or proposal submission.
- No bypass of Upwork, Gmail or Telegram terms.
- WhatsApp and webhook/RSS sources are out of scope for now.

## Pull requests

- Keep the change small and describe the behavior it changes.
- Include tests and update the relevant docs in `docs/`.
- Update `CHANGELOG.md` for user-visible changes.
- Do not bump the version; the maintainer handles releases.
