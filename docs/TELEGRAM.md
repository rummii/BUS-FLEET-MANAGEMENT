# Telegram channel for the CEO assistant

The Telegram bridge is a thin channel: messages are answered by the same read-only
`ExecutiveAssistant` as `POST /v1/executive/ask`, and every question is audited.
The bot holds no fleet data of its own and cannot approve, post, pay or modify anything.

## Setup

1. **Create the bot.** In Telegram, message `@BotFather` → `/newbot` → choose a name and
   username. BotFather returns a token like `123456:ABC...`. Treat it as a password.
2. **Configure the server** (environment, never in git):
   ```powershell
   $env:TELEGRAM_BOT_TOKEN = '<token from BotFather>'
   $env:TELEGRAM_ALLOWED_CHAT_IDS = '<your telegram chat id>'
   $env:TELEGRAM_POLLING = '1'   # recommended for the sandbox/local server
   ```
   Find your chat ID by messaging `@userinfobot`, or by reading the `chat.id` field of an
   incoming update. The whitelist is **required** in live mode: a public bot must never
   answer strangers with fleet data.
3. **Restart the server** so it reads the environment.
4. **Choose delivery:**
   - **Long polling** (`TELEGRAM_POLLING=1`, recommended for the sandbox): the server asks
     Telegram for updates. No public URL, webhook or tunnel is needed. On startup it
     removes any existing webhook (Telegram rejects polling while one is set).
   - **Webhook** (production): expose the server on public HTTPS and register it:
     ```powershell
     curl.exe "https://api.telegram.org/bot$env:TELEGRAM_BOT_TOKEN/setWebhook" `
       -d "url=https://<public-host>/v1/channels/telegram/webhook" `
       -d "secret_token=$env:TELEGRAM_WEBHOOK_SECRET"
     ```
5. **Test:** send the bot `/start`, then ask "What is the status of routes today?".

## Behavior

| Message | Reply |
| --- | --- |
| `/start` or `/help` | Capability summary and example questions |
| Text question | Same answer as `/v1/executive/ask`, with sources and unknowns |
| Voice note | Transcribed locally (faster-whisper), transcript echoed back, then answered |
| Photo/sticker | "I can only read text messages and voice notes for now." |
| Chat not in whitelist | Ignored (no reply, no data) |

## Voice notes

Voice notes are downloaded from Telegram, transcribed on the server with
`faster-whisper` (CPU, int8) and answered by the same assistant. The reply starts with
`Heard: "<transcript>"` so the sender can confirm what was understood.

- Install once: `python -m pip install faster-whisper` (optional; without it the bot honestly says voice is unavailable).
- Model: `STT_MODEL` environment variable (default `base`; `tiny` is faster, `small` more accurate).
- The first voice note downloads the model (~145 MB for `base`) from Hugging Face; later notes are fast.
- Voice requires live mode (a bot token) because the audio must be downloaded from Telegram.
- If transcription fails or is unclear the bot says so and asks for text; it never invents a transcript.

## Without a token (dry run)

If `TELEGRAM_BOT_TOKEN` is unset, the webhook answers with the reply it *would* send
(`dry_run: true`, `sent: false`). This is how the sandbox and the automated tests run
without real credentials.

## Status and troubleshooting

`GET /v1/channels/telegram/status` reports whether the channel is configured (never the
token value). For delivery problems check `https://api.telegram.org/bot<token>/getWebhookInfo`.

## Security notes

- Token and secret stay server-side; the frontend never sees them.
- Whitelist chat IDs; production should additionally use OIDC-backed identity instead of
  chat-ID trust.
- Answers are read-only and carry `read_only: true`; the assistant cannot approve, post,
  pay or release anything.
- Botpress or another hosted channel can replace this bridge later; the answer engine
  stays in this backend.
