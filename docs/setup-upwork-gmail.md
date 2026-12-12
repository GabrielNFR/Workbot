# Upwork and Gmail setup

[English](setup-upwork-gmail.md) | [Português](setup-upwork-gmail.pt-BR.md)

How to make Upwork send job alerts to your Gmail and how to let WorkBot read
them. Start after you have an active **Freelancer Plus** subscription.

WorkBot never logs into Upwork. It only reads the e-mails that Upwork sends to
your mailbox.

## 1. Confirm Freelancer Plus

1. Open <https://www.upwork.com/nx/plans/membership/index>.
2. The page should show **Freelancer Plus** and a renewal date.

Instant job alerts are a Plus benefit. Connects can take a few hours to appear
after the upgrade; alerts also may take a little while to start.

## 2. Meet the alert requirement

Upwork only generates alerts if **you have submitted a proposal to at least one
active job as an individual freelancer** (agency proposals do not count).

1. Open <https://www.upwork.com/nx/proposals> and confirm that at least one
   proposal is on an active job.
2. Alerts are based on your proposal history. To steer the feed toward the work
   you want, apply to jobs that represent that niche.
3. Applying outside your target area makes the feed drift.

## 3. Configure the alert

1. Open the bell icon in the Upwork navigation, choose **Job alerts**, then
   **Alert preferences**.
   Direct link: <https://www.upwork.com/ab/notifications/?tab=job_alerts&settings=true>
2. Check **Email**.
3. Choose **Instant** (not daily digest).
4. Choose the job types you want, hourly and/or fixed-price.
5. Set minimum rates that match your `profile.toml`. The alert can be broader
   than WorkBot; the local gate filters it again.
6. Save.

Notes:

- There is **no test e-mail**. An alert is generated only when a similar job is
  posted.
- The **Job alerts** tab is the live confirmation: when it shows an item, the
  e-mail was sent.
- Saved searches can help Upwork decide what is relevant. Keep at least one
  broad search for your niche.

## 4. Prepare Gmail

### 4.1 Enable IMAP

1. In Gmail, open **Settings → Forwarding and POP/IMAP**.
2. Confirm that IMAP access is enabled. In recent Gmail versions the page shows
   only the IMAP behavior options, which means it is on.
3. Save.

### 4.2 Enable 2-Step Verification and create an app password

1. Open <https://myaccount.google.com/security> and enable **2-Step
   Verification** if it is off.
2. Open <https://myaccount.google.com/apppasswords>.
3. Create a password named `WorkBot` and copy the 16 characters.

If the page says the setting is not available for your account, check:

- 2-Step Verification is actually on;
- the account has no Advanced Protection;
- the account is not managed by an organization;
- the browser is signed into the right account.

There is no way around it with a normal password: Gmail requires an app password
for IMAP. If Google never offers one on your account, you need a different
mailbox provider or an OAuth adapter, which this project does not include.

### 4.3 Create the filter and label

1. Open **Settings → Filters and Blocked Addresses → Create a new filter**.
2. In **From**, use `upwork.com`.
3. Create the filter and check:
   - **Apply the label**: `WorkBot` (no spaces in the name);
   - **Never send it to Spam**;
   - **Categorize as**: `Updates`, or **Skip the Inbox** if you prefer the label
     only;
   - **Also apply filter to matching conversations**.
4. Confirm that the `Updates` tab is enabled under **Settings → Inbox →
   Categories**, if you chose it.

The label is what WorkBot reads. In Gmail, labels are exposed as IMAP folders,
so `WorkBot` becomes the mailbox name.

## 5. Point WorkBot at the label

`config.toml`:

```toml
[imap]
host = "imap.gmail.com"
port = 993
user = "your-address@gmail.com"
password_env = "WORKBOT_IMAP_PASSWORD"
mailbox = "WorkBot"
sender_contains = "upwork.com"
subject_contains = ""
initial_lookback_days = 2
```

Set the secret in the environment:

Windows:

```powershell
setx WORKBOT_IMAP_PASSWORD "xxxx xxxx xxxx xxxx"
```

Linux:

```bash
export WORKBOT_IMAP_PASSWORD="xxxx xxxx xxxx xxxx"
```

The app password only grants mail access. It can be revoked at any time, and
WorkBot opens the folder read-only: it does not send, delete or mark messages.

## 6. Validate

```powershell
.\scripts\workbot.cmd selftest
```

Linux:

```bash
python3 -m workbot selftest
```

Expected: `ok imap WorkBot`. `skip` means the password variable is not in the
process. `fail` usually means a wrong or revoked app password, IMAP disabled, or
a renamed label.

Then read one real alert:

```powershell
.\scripts\workbot.cmd inspect-mail "C:\path\to\alert.eml"
```

## 7. First run

```powershell
.\scripts\workbot.cmd backfill
.\scripts\workbot.cmd run
```

`backfill` marks the e-mails already in the label as seen, so you do not get a
burst of old jobs. `run` processes the next e-mail. When it works, set
`notify.dry_run = false` and start the daemon.

## Troubleshooting

| Symptom | Check |
|---|---|
| No alert e-mail at all | Plus active, at least one active proposal, Email checked, Instant selected, Job alerts tab |
| Alerts arrive slowly | Normal if your niche is quiet; the alert only fires for similar new jobs |
| E-mail not in the label | Filter `From`, "Also apply" checked, label name correct |
| `selftest` shows `skip imap` | `WORKBOT_IMAP_PASSWORD` not visible in that process |
| `selftest` shows `fail imap` | App password revoked or wrong, IMAP off, label renamed |
| App password page unavailable | 2-Step Verification off, Advanced Protection, managed account |
| Bot sees other Upwork mail | Expected: the filter is broad. The parser ignores e-mails without job links |

## Upwork help and general troubleshooting

WorkBot can only act after the e-mail arrives. For account, billing, proposals
or alerts that Upwork never generated, use Upwork's own documentation:

- [Upwork Help Center](https://support.upwork.com/hc/en-us)
- [How to get instant job alerts](https://support.upwork.com/hc/en-us/articles/36001273797907-How-to-get-instant-job-alerts)
- [What is Freelancer Plus](https://support.upwork.com/hc/en-us/articles/211062888-Freelancer-Plus)
- [How to change email and notification settings](https://support.upwork.com/hc/en-us/articles/211067708-How-to-change-your-Upwork-email-and-notification-settings)
- [How the job digest email works](https://support.upwork.com/hc/en-us/articles/219801168-How-the-Upwork-job-digest-email-works)
- [About Connects: costs, uses and expiration](https://support.upwork.com/hc/en-us/articles/211062898-About-Connects-costs-uses-balances-and-expiration)
- [Use bots and other automation properly](https://support.upwork.com/hc/en-us/articles/43342677368467-Use-bots-and-other-automation-properly)

If the **Job alerts** tab stays empty after you meet the requirements, the issue
is on Upwork's side: plan status, proposal history or their alert engine. Open
a support ticket with the membership page and the empty Job alerts tab.

## Security notes

- Never commit `config.toml`, `profile.toml` or the app password.
- Do not reuse your Google account password. Use the app password only.
- Revoke the app password if you stop using WorkBot.
- Upwork credentials are never used by this project.
