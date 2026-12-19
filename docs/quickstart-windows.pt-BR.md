# Guia rápido no Windows

[English](quickstart-windows.md) | [Português](quickstart-windows.pt-BR.md)

Do zero a um daemon rodando no Windows 10/11. Todo comando roda no
**PowerShell**, a partir da raiz do projeto.

## 1. Requisitos

- Python 3.11+ (o Python do msys2 e o do python.org funcionam).
- Git para Windows.
- Conta no Gmail com verificação em duas etapas, ou outro provedor IMAP.
- Conta no Telegram e um token de bot.

## 2. Pegue o projeto

```powershell
cd $env:USERPROFILE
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

```powershell
.\scripts\bootstrap.cmd
```

O bootstrap detecta Python 3.11+ (`WORKBOT_PYTHON`, msys, `py -3` ou
`python`), roda `workbot init` quando `config.toml` e `profile.toml` não
existem, e pede os segredos com entrada oculta. Ele mostra apenas os nomes das
variáveis de ambiente e pede confirmação antes de gravar os valores no registro
do usuário. Depois roda `config-check --imap` e `selftest`, e oferece
`backfill` e autostart.

Arquivos de config/profile existentes não são sobrescritos. Para uma checagem
não interativa (usada no CI), rode `.\scripts\bootstrap.cmd -Check`; ele não
grava arquivos, não pede segredos e não altera o registro.

O bootstrap também registra `WORKBOT_CONFIG` e `WORKBOT_PROFILE` no ambiente do
usuário. O comando instalado `workbot` carrega esses caminhos, os segredos do
registro e o bundle de CA automaticamente, então funciona de outros diretórios
também.

Alternativa manual: rode `.\scripts\workbot.cmd init`, defina os segredos com
`setx`, e rode `config-check` e `selftest` manualmente como abaixo.

## 5. Valide

O bootstrap já roda estes comandos. Para conferir depois:

```powershell
.\scripts\workbot.cmd config-check
.\scripts\workbot.cmd selftest
```

Esperado: `ok` para banco, IMAP e Telegram; `skip` para o que não estiver
configurado. `fail` significa algo para corrigir.

## 6. Primeira leitura, sem notificações

O bootstrap oferece `backfill`. Se você pulou:

```powershell
.\scripts\workbot.cmd backfill
```

Isso marca como vistos os e-mails que já estão no label, para não receber uma
enxurrada de vagas antigas.

## 7. Teste um ciclo

Com `dry_run = true`, o alerta é impresso em vez de enviado:

```powershell
.\scripts\workbot.cmd run
```

Ou teste um arquivo:

```powershell
.\scripts\workbot.cmd inspect-mail "C:\caminho\alerta.eml"
```

## 8. Vá ao ar

Defina `dry_run = false` no `config.toml` e rode:

```powershell
.\scripts\workbot.cmd daemon
```

O daemon faz polling a cada 2 minutos, atende comandos do Telegram e sobrevive
ao fim de cada ciclo. O log fica em `.workbot\workbot.log`.

## 9. Início automático no login

O bootstrap oferece esta etapa; para instalar manualmente:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\install-autostart.ps1
```

Isso grava `WorkBot.vbs` em `%APPDATA%\...\Startup`. Sem admin e sem Task
Scheduler. Se o Task Scheduler funcionar no seu ambiente, `install-task.ps1` é
a alternativa com reinício em caso de falha.

## 10. Parar e reiniciar

```powershell
.\scripts\workbot.cmd stop
```

Depois suba de novo. Para o processo em segundo plano/autostart:

```powershell
wscript "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Startup\WorkBot.vbs"
```

Ou rode em primeiro plano (o terminal fica preso, Ctrl+C encerra):

```powershell
.\scripts\workbot.cmd daemon
```

Confirme com `.\scripts\workbot.cmd status`; o log deve mostrar
`daemon started (version=..., pid=...)`. Não suba um segundo `daemon`: o lock
recusa.

## Onde ficam as coisas

| Caminho | Conteúdo |
|---|---|
| `%USERPROFILE%\WorkBot` | projeto |
| `.workbot\workbot.db` | banco SQLite |
| `.workbot\workbot.log` | log |
| `.workbot\daemon.pid` | PID do daemon em execução |
| `%APPDATA%\...\Startup\WorkBot.vbs` | entrada de autostart |

## Solução de problemas

- **O PowerShell bloqueia o `.ps1`**: use `scripts\workbot.cmd`, que chama o
  script com `-ExecutionPolicy Bypass`.
- **`python` abre a Microsoft Store**: o launcher escolhe um interpretador que
  funciona; use o `.cmd` e não dependa do `python` puro.
- **`CERTIFICATE_VERIFY_FAILED`**: o launcher define `SSL_CERT_FILE` a partir de
  um bundle msys/Git. Com o python.org isso normalmente não ocorre.
- **`setx` não pegou**: o launcher lê o registro e funciona assim mesmo; senão,
  abra um terminal novo.
- **Segundo daemon**: `.\scripts\workbot.cmd stop` e suba uma vez.
