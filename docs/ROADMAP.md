# Roadmap (agreed direction, not yet built)

All items are conditional future work for the sandbox prototype. No item here is done
unless it also appears in `CHANGELOG.md` with tests.

## Production deployment
- Deploy the final production model on **Railway** (hosting, environment, persistent storage).
- Keep the sandbox separate from production data and secrets.

## CEO assistant
- **Conversational memory**: short rolling context so follow-ups work ("and yesterday?", "which bus was that?").
- **Cloud LLM**: DeepSeek (subscription before production) is the preferred production model; the local Ollama model is for development/offline only.
- **Expanded tool catalog**: fuel spend, per-route profitability, driver/conductor performance, upcoming service reminders.
- **Multilingual voice replies**: full voice reply (TTS) in several languages; voice input already works through local Whisper transcription.

## Maintenance
- OBD device upgrade path for real-time vehicle data (skeleton only today).

## Rules that do not change
- The AI is read-only: no approval, posting, payment or release authority.
- Unrecorded data stays "Not recorded"/unknown, never zero.
- Every answer cites the tools and data behind it.
