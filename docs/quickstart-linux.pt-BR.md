# Guia rápido no Linux

[English](quickstart-linux.md) | [Português](quickstart-linux.pt-BR.md)

Do zero a um daemon rodando no Linux. Os comandos rodam no terminal, a partir
da raiz do projeto.

O guia usa o clone (`python3 -m workbot`). Opcionalmente, instale o comando
com `uv tool install .` e use `workbot`; o bootstrap registra os caminhos de
config/profile e o CLI lê `~/.config/workbot/env`, então o comando instalado
também funciona fora do clone.

## 1. Requisitos

- Python 3.11+ (`python3 --version`).
- Git.
- Sessão de usuário do systemd (opcional, para autostart).
- Conta no Gmail com verificação em duas etapas, ou outro provedor IMAP.
- Conta no Telegram e um token de bot.

## 2. Pegue o projeto

```bash
cd ~
git clone https://github.com/GabrielNFR/Workbot.git WorkBot
cd WorkBot
```

## 3. Crie a senha de app e o bot

Gmail: ative a verificação em duas etapas e crie uma senha de app em
<https://myaccount.google.com/apppasswords>. Copie os 16 caracteres.

O lado do Upwork, incluindo preferências de alerta e filtro do Gmail, está em
[setup-upwork-gmail.pt-BR.md](setup-upwork-gmail.pt-BR.md).

Telegram: fale com o [@BotFather](https://t.me/BotFather), envie `/newbot`,
guarde o token, abra o bot e aperte Start. Pegue seu id numérico com o
[@userinfobot](https://t.me/userinfobot).

## 4. Rode o bootstrap

```bash
./scripts/bootstrap.sh
```

O bootstrap detecta Python 3.11+ (`WORKBOT_PYTHON`, depois `python3` e
comandos versionados), roda `workbot init` quando `config.toml` e
`profile.toml` não existem, e pede os segredos com entrada oculta. Ele mostra
apenas os nomes das variáveis, pede confirmação e grava em
`~/.config/workbot/env` com modo `600`, junto com os caminhos absolutos
`WORKBOT_CONFIG` e `WORKBOT_PROFILE`. Depois roda `config-check --imap` e
`selftest`, e oferece `backfill` e autostart opcional via systemd.

O CLI carrega esse env file automaticamente no Linux; não há edição de
profile do shell. O `systemd` lê o mesmo arquivo. Arquivos de config/profile
existentes não são sobrescritos. Para uma checagem não interativa (usada no CI):

```bash
./scripts/bootstrap.sh --check
```

Alternativa manual: rode `python3 -m workbot init`, defina as variáveis no
shell atual ou em `~/.config/workbot/env`, e rode `config-check` e `selftest`
você mesmo.

## 5. Valide

O bootstrap já roda estes comandos. Para conferir depois:

```bash
python3 -m workbot config-check
python3 -m workbot selftest
```

Esperado: `ok` para banco, IMAP e Telegram; `skip` para o que não estiver
configurado. `fail` significa algo para corrigir.

## 6. Primeira leitura, sem notificações

O bootstrap oferece `backfill`. Se você pulou:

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

O bootstrap oferece esta etapa; para instalar manualmente depois do setup:

```bash
bash scripts/install-systemd.sh
```

Ele gera `~/.config/systemd/user/workbot.service` com a raiz atual do projeto e
o Python selecionado, recarrega o user manager e habilita a unit sem iniciar o
daemon. Os segredos já estão em `~/.config/workbot/env` (modo `600`) desde o
bootstrap. Inicie com:

```bash
systemctl --user start workbot
loginctl enable-linger "$USER"   # opcional: iniciar no boot sem login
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
| `~/.config/systemd/user/workbot.service` | unit de autostart gerada pelo instalador |
| `~/.config/workbot/env` | segredos e caminhos de config/profile para o CLI e o systemd |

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
- **Segredos faltando no systemd**: eles não vêm do shell; rode o bootstrap ou
  coloque em `~/.config/workbot/env`.
- **Segundo daemon**: `python3 -m workbot stop` e suba uma vez.
