# Verified delivery status

- Offline run: 200 messages; one of eight labels each; ten policy-checked draft replies.
- Unit tests: 13/13 passed including mock-Groq handling.
- Live Groq: NOT run. A new Groq key is required; do not copy old keys from any prior project.
- Model: Groq-hosted openai/gpt-oss-20b; no OpenAI API key is needed.
- Google Sheet: a native copy of the 200-row output is prepared; a live hybrid re-run does NOT automatically sync into the sheet.
- Validation: reviewer accuracy unknown because hidden labels have not been provided.
- Live integration (WhatsApp, opt-out): not implemented. Never send an unsubscribe confirmation in production before recording the opt-out.
