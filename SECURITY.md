# Security policy

## Supported versions

Security fixes are applied to the current `1.0.x` line.

## Reporting a vulnerability

Please do **not** open a public issue with details.

Use GitHub's private vulnerability reporting: open the **Security** tab of this
repository and choose **Report a vulnerability**. If that channel is not
available, open an issue asking for a private contact channel, without technical
details.

Do not include app passwords, Telegram bot tokens, API keys, raw alert e-mails
or any personal data in a report. A minimal reproduction with redacted data is
enough.

Reports are acknowledged as soon as possible, normally within 7 days.

## Scope

In scope:

- code execution, path traversal or unsafe file handling;
- credential or secret leakage through code, logs or error messages;
- SQL injection or data corruption in the SQLite layer;
- SSRF or unsafe URL handling in HTTP clients;
- HTML/Telegram injection in messages;
- lockfile bypass that allows two daemons.

Out of scope:

- the Upwork, Gmail, Telegram, OpenRouter or DeepSeek services themselves;
- social engineering, phishing or physical access;
- denial of service against your own machine;
- account bans caused by third-party tools that this project does not use.

## Handling secrets

- Secrets live only in environment variables. `config.toml`, `profile.toml` and
  the SQLite database are not versioned.
- The bot opens the IMAP mailbox read-only and never sends, deletes or marks
  messages.
- Logs do not print passwords or tokens.

If a secret leaks:

1. Revoke the Gmail app password at <https://myaccount.google.com/apppasswords>.
2. Revoke the Telegram token with `/revoke` in [@BotFather](https://t.me/BotFather)
   and issue a new one.
3. Rotate the OpenRouter and DeepSeek API keys.
4. Delete `.workbot/workbot.db` and `.workbot/workbot.log` if they may contain
   mail content, after backing up what you need.
5. Check the git history before publishing the repository.

## No bug bounty

This is a personal open-source project. There is no monetary reward for reports.
