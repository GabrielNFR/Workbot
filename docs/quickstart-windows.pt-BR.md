# Guia rápido no Windows

[English](quickstart-windows.md) | [Português](quickstart-windows.pt-BR.md)

Do zero a um daemon rodando no Windows 10/11. Todo comando roda no
**PowerShell**, a partir da raiz do projeto.

## 1. Requisitos

- Python 3.11+ (o Python do msys2 e o do python.org funcionam).
- Git para Windows.
- Conta no Gmail com verificação em duas etapas, ou outro provedor IMAP.
- Conta no Telegram e um token de bot.

## 2. Pegue o projeto e crie os configs

```powershell
cd $env:USERPROFILE
git clone https://github.com/GabrielNFR/Workbot.git WorkBot
cd WorkBot
.\scripts\workbot.cmd init
```

O assistente pergunta idioma, usuário IMAP, label do Gmail, chat id opcional do
Telegram, modo dry-run e os campos do perfil. Ele cria `config.toml` e
`profile.toml`, valida os dois pelos loaders normais e imprime o checklist de
segredos. Arquivos existentes são recusados sem `--force`.

Alternativa manual:

```powershell
Copy-Item config.example.toml config.toml
Copy-Item profile.example.toml profile.toml
notepad config.toml
notepad profile.toml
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

```powershell
setx WORKBOT_IMAP_PASSWORD "xxxx xxxx xxxx xxxx"
setx WORKBOT_TELEGRAM_TOKEN "123456:ABC..."
setx OPENROUTER_API_KEY "sk-or-..."
setx DEEPSEEK_API_KEY "sk-..."
```

O launcher lê essas variáveis do registro do usuário a cada execução, então
funciona até em terminal aberto antes do `setx`. Um terminal novo também as vê.

## 5. Valide

```powershell
.\scripts\workbot.cmd config-check
.\scripts\workbot.cmd selftest
```

Esperado: `ok` para banco, IMAP e Telegram; `skip` para o que não estiver
configurado. `fail` significa algo para corrigir.

## 6. Primeira leitura, sem notificações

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
