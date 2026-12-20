# Windows e Linux

[English](platforms.md) | [Português](platforms.pt-BR.md)

Guias passo a passo: [Windows](quickstart-windows.pt-BR.md) e
[Linux](quickstart-linux.pt-BR.md).

O WorkBot é Python puro e roda nos dois. As diferenças são operacionais, não de
comportamento: como o daemon inicia, onde ficam os arquivos, como os segredos
são definidos e como o processo é encerrado.

## Matriz rápida

| Tema | Windows | Linux |
|---|---|---|
| Instalação | `uv tool install .`; o launcher do clone continua | `uv tool install .`; `python3 -m workbot` continua |
| Launcher | `workbot` (instalado) ou `scripts\workbot.cmd` | `workbot` (instalado) ou `python3 -m workbot <comando>` |
| Setup | `scripts\bootstrap.cmd` conduz init, segredos e validação; registra `WORKBOT_CONFIG`/`WORKBOT_PROFILE` | `scripts/bootstrap.sh` conduz init, segredos e validação; grava env file e caminhos de config/profile |
| Interpretador | resolvedor compartilhado: `WORKBOT_PYTHON`, msys, `py -3`, `python` | `WORKBOT_PYTHON`, `python3`, `python3.x` versionados (3.11+) |
| Diretório de dados padrão | `%LOCALAPPDATA%\WorkBot` | `~/.local/share/WorkBot` |
| Segredos | bootstrap pergunta oculto e grava no HKCU após confirmação; o comando instalado lê o HKCU; `setx` alternativa | bootstrap grava `~/.config/workbot/env` (modo 600); CLI e systemd leem; exports no shell são alternativa |
| Autostart | pasta Startup (`install-autostart.ps1`) ou Task Scheduler | unit de usuário do systemd via `install-systemd.sh` (template manual `workbot.service`) |
| Processo oculto | `.vbs` -> `powershell` oculto -> python | serviço systemd |
| Parar | `.\scripts\workbot.cmd stop` envia SIGTERM, que o Windows converte em TerminateProcess | `python3 -m workbot stop` ou `systemctl --user stop` envia SIGTERM |
| Lock file | `msvcrt.locking` mais `daemon.pid` | `flock` mais `daemon.pid` |
| Bundle de CA | o comando instalado e o launcher definem `SSL_CERT_FILE` a partir do msys/Git quando necessário | CA do sistema, sem passo extra |
| Logs | `.workbot\workbot.log` | `.workbot/workbot.log` |
| Script de deploy | `scripts\deploy.ps1` | `git pull` manual e restart do serviço |
| CI | testes e checks de bootstrap no `windows-latest` | testes e job de wheel no `ubuntu-latest` |

## Segredos

Windows:

`scripts\bootstrap.cmd` pede os segredos com entrada oculta, confirma e grava
no registro do usuário. O equivalente manual:

```powershell
setx WORKBOT_IMAP_PASSWORD "xxxx xxxx xxxx xxxx"
setx WORKBOT_TELEGRAM_TOKEN "123456:ABC..."
setx OPENROUTER_API_KEY "sk-or-..."
```

`setx` grava no registro do usuário. Só terminais abertos depois enxergam o
valor. O `scripts\workbot.cmd` e o comando instalado `workbot` leem o registro a
cada execução, então funciona até em terminal antigo. O bootstrap também
registra os caminhos absolutos de `WORKBOT_CONFIG` e `WORKBOT_PROFILE`, então o
comando instalado funciona de qualquer diretório.

Linux:

```bash
export WORKBOT_IMAP_PASSWORD="xxxx xxxx xxxx xxxx"
export WORKBOT_TELEGRAM_TOKEN="123456:ABC..."
export OPENROUTER_API_KEY="sk-or-..."
```

`scripts/bootstrap.sh` grava essas variáveis (mais os caminhos absolutos
`WORKBOT_CONFIG` e `WORKBOT_PROFILE`) em `~/.config/workbot/env` com modo `600`;
o CLI carrega o arquivo automaticamente e o systemd o lê via
`EnvironmentFile`. Se preferir variáveis no shell, coloque os exports em
`~/.profile`; evite duplicar segredos nos dois lugares.
Para rodar o comando instalado fora do clone, defina `WORKBOT_CONFIG` e
`WORKBOT_PROFILE` ou passe `--config`/`--profile`.

## Autostart

O Windows usa a pasta Startup, sem admin:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\install-autostart.ps1
```

`install-task.ps1` é a alternativa quando há permissão no Task Scheduler.

O Linux usa uma unit de usuário do systemd. O instalador gera a unit para a raiz
atual do projeto e o Python selecionado; o template manual está em
`scripts/workbot.service`:

```ini
[Unit]
Description=WorkBot daemon
After=network-online.target

[Service]
Type=simple
WorkingDirectory=%h/WorkBot
ExecStart=/usr/bin/python3 -m workbot daemon
Restart=on-failure
RestartSec=30
EnvironmentFile=-%h/.config/workbot/env

[Install]
WantedBy=default.target
```

Instalação (o bootstrap oferece esta etapa; ela habilita o autostart sem
iniciar o daemon):

```bash
bash scripts/install-systemd.sh
systemctl --user start workbot
loginctl enable-linger "$USER"   # inicia no boot sem login
```

Os logs vão para o journal e para `.workbot/workbot.log`:

```bash
journalctl --user -u workbot -f
```

## Parando e reiniciando

Nas duas plataformas:

```bash
python3 -m workbot stop
```

No Linux, `systemctl --user stop workbot` e
`systemctl --user restart workbot` são equivalentes para o serviço.

No Windows, o SIGTERM vira terminação dura do processo, então o daemon não roda
código de limpeza. O lock é liberado pelo SO e o `stop` remove o `daemon.pid`
velho. No Linux, o SIGTERM padrão também termina o processo; o gerenciador de
serviço cuida do restart. Nos dois casos o lock impede uma segunda instância e
o próximo start sobrescreve o PID.

## Caminhos

`app.data_dir` vazio resolve para o padrão da plataforma mostrado acima. Um
caminho relativo resolve contra o diretório do config selecionado, então com
`config.toml` na raiz do repositório `.workbot` significa dentro do
repositório.

`config.toml` e `profile.toml` não são versionados. No Linux, mantenha o
diretório de dados privado:

```bash
chmod 700 .workbot
```

## Sinais e suspensão

- No Windows, suspender pausa o processo. Ao acordar, o daemon faz polling
  imediato; o IMAP entrega o que passou.
- No Linux, a suspensão é igual; o systemd reinicia o serviço em caso de falha.
- Nenhuma das duas perde e-mail com a máquina desligada: o cursor do IMAP volta
  do último UID.

## Exemplos de shell

Windows PowerShell:

```powershell
cd $env:USERPROFILE\WorkBot
.\scripts\workbot.cmd selftest
.\scripts\workbot.cmd reparse --rescore
```

Linux:

```bash
cd ~/WorkBot
python3 -m workbot selftest
python3 -m workbot reparse --rescore
```

## O que é igual

Regras, score, dispatch, Telegram, schema do SQLite, i18n, parser e testes são
idênticos. O CI roda em `ubuntu-latest` e `windows-latest`, então uma mudança
que quebra uma plataforma falha o build.
