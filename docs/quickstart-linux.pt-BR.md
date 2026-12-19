# Guia rápido no Linux

[English](quickstart-linux.md) | [Português](quickstart-linux.pt-BR.md)

Do zero a um daemon rodando no Linux. Os comandos rodam no terminal, a partir
da raiz do projeto.

O guia usa o clone (`python3 -m workbot`). Opcionalmente, instale o comando
com `uv tool install .` e use `workbot`; veja o README para o comportamento do
comando instalado.

## 1. Requisitos

- Python 3.11+ (`python3 --version`).
- Git.
- Sessão de usuário do systemd (opcional, para autostart).
- Conta no Gmail com verificação em duas etapas, ou outro provedor IMAP.
- Conta no Telegram e um token de bot.

## 2. Pegue o projeto e crie os configs

```bash
cd ~
git clone https://github.com/GabrielNFR/Workbot.git WorkBot
cd WorkBot
python3 -m workbot init
```

O assistente pergunta idioma, usuário IMAP, label do Gmail, chat id opcional do
Telegram, modo dry-run e os campos do perfil. Ele cria `config.toml` e
`profile.toml`, valida os dois pelos loaders normais e imprime o checklist de
segredos. Arquivos existentes são recusados sem `--force`.

Alternativa manual:

```bash
cp config.example.toml config.toml
cp profile.example.toml profile.toml
nano config.toml
nano profile.toml
```

Nesse caminho, defina pelo menos `imap.user`, `imap.mailbox`, o
`[telegram].chat_id` opcional, `[app].language`, `notify.dry_run` e os valores,
skills e dealbreakers do perfil.

## 3. Crie a senha de app e o bot

Gmail: ative a verificação em duas etapas e crie uma senha de app em
<https://myaccount.google.com/apppasswords>. Copie os 16 caracteres.

O lado do Upwork, incluindo preferências de alerta e filtro do Gmail, está em
[setup-upwork-gmail.pt-BR.md](setup-upwork-gmail.pt-BR.md).

Telegram: fale com o [@BotFather](https://t.me/BotFather), envie `/newbot`,
guarde o token, abra o bot e aperte Start. Pegue seu id numérico com o
[@userinfobot](https://t.me/userinfobot).

## 4. Defina os segredos

Temporariamente no shell atual:

```bash
export WORKBOT_IMAP_PASSWORD="xxxx xxxx xxxx xxxx"
export WORKBOT_TELEGRAM_TOKEN="123456:ABC..."
export OPENROUTER_API_KEY="sk-or-..."
export DEEPSEEK_API_KEY="sk-..."
```

Para persistir, coloque as mesmas linhas em `~/.profile` e rode
`source ~/.profile`. Para o systemd, o template lê
`~/.config/workbot/env`.

## 5. Valide

```bash
python3 -m workbot config-check
python3 -m workbot selftest
```

Esperado: `ok` para banco, IMAP e Telegram; `skip` para o que não estiver
configurado. `fail` significa algo para corrigir.

## 6. Primeira leitura, sem notificações

```bash
python3 -m workbot backfill
```

Isso marca como vistos os e-mails que já estão no label, para não receber uma
enxurrada de vagas antigas.

## 7. Teste um ciclo

Com `dry_run = true`, o alerta é impresso em vez de enviado:

```bash
python3 -m workbot run
```

Ou teste um arquivo:

```bash
python3 -m workbot inspect-mail ~/Downloads/alerta.eml
```

## 8. Vá ao ar

Defina `dry_run = false` no `config.toml` e rode:

```bash
python3 -m workbot daemon
```

O daemon faz polling a cada 2 minutos, atende comandos do Telegram e grava
`.workbot/workbot.log`.

## 9. Início automático no login com systemd

```bash
mkdir -p ~/.config/systemd/user ~/.config/workbot
cp scripts/workbot.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now workbot
loginctl enable-linger "$USER"
```

A unit assume o projeto em `~/WorkBot`. Se o seu estiver em outro lugar, edite
`WorkingDirectory` na unit. Os segredos vão em `~/.config/workbot/env`, um
`NOME=valor` por linha, com `chmod 600`.

```bash
systemctl --user status workbot
journalctl --user -u workbot -f
```

## 10. Parar e reiniciar

```bash
python3 -m workbot stop
# ou
systemctl --user stop workbot
```

Suba de novo pelo serviço:

```bash
systemctl --user start workbot
systemctl --user status workbot
```

Ou rode em primeiro plano (o terminal fica preso, Ctrl+C encerra):

```bash
python3 -m workbot daemon
```

Não suba um segundo `daemon`: o lock recusa.

## Onde ficam as coisas

| Caminho | Conteúdo |
|---|---|
| `~/WorkBot` | projeto |
| `.workbot/workbot.db` | banco SQLite |
| `.workbot/workbot.log` | log |
| `.workbot/daemon.pid` | PID do daemon em execução |
| `~/.config/systemd/user/workbot.service` | unit de autostart |
| `~/.config/workbot/env` | segredos para o systemd |

Mantenha o diretório de dados privado:

```bash
chmod 700 .workbot
```

## Solução de problemas

- **`python3` é mais antigo que 3.11**: instale um Python novo ou use
  `python3.13`.
- **Certificados**: o Linux usa a CA do sistema; nenhuma variável extra. Se
  aparecer erro de verificação, instale `ca-certificates`.
- **O serviço reinicia sem parar**: veja `journalctl --user -u workbot -n 50` e
  rode `python3 -m workbot selftest` na raiz do projeto.
- **Segredos faltando no systemd**: eles não vêm do shell; coloque em
  `~/.config/workbot/env`.
- **Segundo daemon**: `python3 -m workbot stop` e suba uma vez.
