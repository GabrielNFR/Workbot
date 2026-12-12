# Configuração do Upwork e do Gmail

[English](setup-upwork-gmail.md) | [Português](setup-upwork-gmail.pt-BR.md)

Como fazer o Upwork mandar alertas de vaga para o seu Gmail e como deixar o
WorkBot lê-los. Comece depois de ter uma assinatura **Freelancer Plus** ativa.

O WorkBot nunca faz login no Upwork. Ele só lê os e-mails que o Upwork manda
para a sua caixa.

## 1. Confirme o Freelancer Plus

1. Abra <https://www.upwork.com/nx/plans/membership/index>.
2. A página deve mostrar **Freelancer Plus** e uma data de renovação.

Alerta instantâneo é benefício do Plus. Os Connects podem levar algumas horas
para aparecer depois do upgrade; os alertas também podem demorar um pouco para
começar.

## 2. Cumpra o requisito do alerta

O Upwork só gera alertas se **você enviou proposta para pelo menos uma vaga
ativa como freelancer individual** (proposta via agência não conta).

1. Abra <https://www.upwork.com/nx/proposals> e confirme que ao menos uma
   proposta está em vaga ativa.
2. O alerta nasce do seu histórico de propostas. Para direcionar o feed ao que
   você quer, aplique em vagas que representem esse nicho.
3. Aplicar fora da área faz o feed desviar.

## 3. Configure o alerta

1. Abra o sino na navegação do Upwork, escolha **Job alerts** e depois
   **Alert preferences**.
   Link direto: <https://www.upwork.com/ab/notifications/?tab=job_alerts&settings=true>
2. Marque **Email**.
3. Escolha **Instant** (não o resumo diário).
4. Escolha os tipos de contrato, hourly e/ou fixed-price.
5. Defina pisos de preço compatíveis com o `profile.toml`. O alerta pode ser
   mais amplo que o WorkBot; o gate local filtra de novo.
6. Salve.

Observações:

- **Não existe e-mail de teste.** O alerta é gerado só quando aparece uma vaga
  parecida.
- A aba **Job alerts** é a confirmação ao vivo: quando mostra um item, o e-mail
  foi enviado.
- Buscas salvas ajudam o Upwork a decidir o que é relevante. Mantenha ao menos
  uma busca ampla do seu nicho.

## 4. Prepare o Gmail

### 4.1 Ative o IMAP

1. No Gmail, abra **Configurações → Encaminhamento e POP/IMAP**.
2. Confirme que o IMAP está ativo. Nas versões recentes a página mostra só as
   opções de comportamento, o que indica que está ligado.
3. Salve.

### 4.2 Ative a verificação em duas etapas e crie uma senha de app

1. Abra <https://myaccount.google.com/security> e ative a **Verificação em duas
   etapas** se estiver desligada.
2. Abra <https://myaccount.google.com/apppasswords>.
3. Crie uma senha chamada `WorkBot` e copie os 16 caracteres.

Se a página disser que a configuração não está disponível para a conta, confira:

- a verificação em duas etapas está realmente ativa;
- não há Proteção Avançada;
- a conta não é gerenciada por uma organização;
- o navegador está logado na conta certa.

Não existe contorno com a senha normal: o Gmail exige senha de app para IMAP.
Se o Google nunca oferecer uma na sua conta, você precisa de outro provedor de
e-mail ou de um adapter OAuth, que este projeto não inclui.

### 4.3 Crie o filtro e o label

1. Abra **Configurações → Filtros e endereços bloqueados → Criar um novo
   filtro**.
2. Em **De**, use `upwork.com`.
3. Crie o filtro e marque:
   - **Aplicar o marcador**: `WorkBot` (sem espaços no nome);
   - **Nunca enviar para o spam**;
   - **Categorizar como**: `Atualizações`, ou **Ignorar a caixa de entrada** se
     preferir só o label;
   - **Aplicar também aos X conversas correspondentes**.
4. Confirme que a aba `Atualizações` está ativa em **Configurações → Caixa de
   entrada → Categorias**, se escolheu essa opção.

O label é o que o WorkBot lê. No Gmail, labels viram pastas IMAP, então
`WorkBot` é o nome da mailbox.

## 5. Aponte o WorkBot para o label

`config.toml`:

```toml
[imap]
host = "imap.gmail.com"
port = 993
user = "seu-endereco@gmail.com"
password_env = "WORKBOT_IMAP_PASSWORD"
mailbox = "WorkBot"
sender_contains = "upwork.com"
subject_contains = ""
initial_lookback_days = 2
```

Defina o segredo no ambiente:

Windows:

```powershell
setx WORKBOT_IMAP_PASSWORD "xxxx xxxx xxxx xxxx"
```

Linux:

```bash
export WORKBOT_IMAP_PASSWORD="xxxx xxxx xxxx xxxx"
```

A senha de app só dá acesso a e-mail. Pode ser revogada a qualquer momento, e o
WorkBot abre a pasta em modo somente leitura: não envia, não apaga e não marca
mensagens.

## 6. Valide

```powershell
.\scripts\workbot.cmd selftest
```

Linux:

```bash
python3 -m workbot selftest
```

Esperado: `ok imap WorkBot`. `skip` significa que a variável de senha não está
no processo. `fail` normalmente é senha de app errada ou revogada, IMAP
desligado ou label renomeado.

Depois leia um alerta real:

```powershell
.\scripts\workbot.cmd inspect-mail "C:\caminho\alerta.eml"
```

## 7. Primeira execução

```powershell
.\scripts\workbot.cmd backfill
.\scripts\workbot.cmd run
```

`backfill` marca os e-mails já no label como vistos, para não disparar uma
enxurrada de vagas antigas. `run` processa o próximo e-mail. Quando funcionar,
defina `notify.dry_run = false` e suba o daemon.

## Solução de problemas

| Sintoma | Verifique |
|---|---|
| Nenhum e-mail de alerta | Plus ativo, ao menos uma proposta ativa, Email marcado, Instant selecionado, aba Job alerts |
| Alertas demoram | Normal se o nicho está parado; o alerta só dispara para vaga nova parecida |
| E-mail não cai no label | Filtro `De`, "Aplicar também" marcado, nome do label correto |
| `selftest` mostra `skip imap` | `WORKBOT_IMAP_PASSWORD` não visível naquele processo |
| `selftest` mostra `fail imap` | Senha de app revogada ou errada, IMAP desligado, label renomeado |
| Página de senha de app indisponível | Verificação em duas etapas desligada, Proteção Avançada, conta gerenciada |
| O bot vê outros e-mails do Upwork | Esperado: o filtro é amplo. O parser ignora e-mail sem link de vaga |

## Ajuda do Upwork e troubleshooting geral

O WorkBot só age depois que o e-mail chega. Para conta, cobrança, propostas ou
alertas que o Upwork nunca gerou, use a documentação oficial:

- [Central de ajuda do Upwork](https://support.upwork.com/hc/en-us)
- [Como receber alertas instantâneos](https://support.upwork.com/hc/en-us/articles/36001273797907-How-to-get-instant-job-alerts)
- [O que é o Freelancer Plus](https://support.upwork.com/hc/en-us/articles/211062888-Freelancer-Plus)
- [Como mudar e-mail e notificações](https://support.upwork.com/hc/en-us/articles/211067708-How-to-change-your-Upwork-email-and-notification-settings)
- [Como funciona o e-mail de resumo](https://support.upwork.com/hc/en-us/articles/219801168-How-the-Upwork-job-digest-email-works)
- [Sobre Connects: custos, usos e expiração](https://support.upwork.com/hc/en-us/articles/211062898-About-Connects-costs-uses-balances-and-expiration)
- [Uso correto de bots e automação](https://support.upwork.com/hc/en-us/articles/43342677368467-Use-bots-and-other-automation-properly)

Se a aba **Job alerts** continua vazia depois de cumprir os requisitos, o
problema é do lado do Upwork: status do plano, histórico de propostas ou o motor
de alertas. Abra um ticket com print da página de membership e da aba vazia.

## Notas de segurança

- Nunca faça commit de `config.toml`, `profile.toml` ou da senha de app.
- Não reutilize a senha da conta Google. Use só a senha de app.
- Revogue a senha de app se parar de usar o WorkBot.
- O projeto nunca usa credenciais do Upwork.
