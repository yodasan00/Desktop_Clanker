# Security, Privacy and Safety Requirements

## 1. Credentials
- Read API keys from environment variables or a local secret store.
- Provide `.env.example` with placeholder names only.
- Add `.env`, database files, audio recordings and local model files to `.gitignore` as appropriate.
- Never print credentials in logs or exception traces.
- Never ask the user to paste API keys into source files.

## 2. Cloud privacy
- Memory database remains local by default.
- Minimize prompt context sent to cloud providers.
- Never send passwords, tokens, keys or sensitive personal records.
- Provide online/offline/privacy modes.
- Document provider data-use and retention terms at implementation time.

## 3. Microphone privacy
- Do not save raw audio by default.
- Provide clear listening/mute status.
- PTT must remain available if wake-word mode is disabled.
- Allow microphone disable.
- Document any cloud audio/transcription path.

## 4. Skill safety
- Tool arguments must be schema-validated.
- Skills must be allowlisted/registered.
- Do not execute arbitrary shell commands or LLM-generated code.
- Require confirmation for consequential or destructive actions.
- Apply least privilege and timeouts.
- Log action metadata without logging secrets or unnecessary personal content.

## 5. Device safety
- ESP32 firmware enforces hard movement limits.
- LLM cannot issue raw servo commands.
- Communication loss must not cause uncontrolled motion.
- Electrical power design and servo supply safety are separate hardware tasks and must be reviewed before physical operation.

## 6. Data integrity
- Use SQLite transactions and schema migrations.
- Back up memory database.
- Implement explicit delete semantics.
- Avoid logging full conversation transcripts by default.
