# Clanker — Antigravity Handoff

**Version:** 1.0  
**Status:** Architecture brief; implementation not authorized  
**Purpose:** Give Google Antigravity a complete, reviewable engineering brief for Clanker.

## What this package is

Clanker is a personalized, voice-first AI companion with a physical animatronic face. The production target is a Raspberry Pi 4 Model B with 8 GB RAM, paired with an ESP32-WROOM-32 that controls seven servos (six for the eyes and one for the mouth).

Development and model benchmarking will initially happen on a Windows PC. The PC is not part of the production deployment.

## Read in this order

1. `docs/PRD.md`
2. `docs/ARCHITECTURE.md`
3. `docs/TECH_STACK.md`
4. `docs/MODULE_CONTRACTS.md`
5. `docs/VOICE_DESIGN.md`
6. `docs/PERSONALITY_AND_MEMORY.md`
7. `docs/DEVICE_INTERFACE.md`
8. `docs/SECURITY_PRIVACY.md`
9. `docs/ROADMAP_AND_ACCEPTANCE.md`
10. `docs/OPEN_DECISIONS.md`
11. `ANTIGRAVITY_MASTER_PROMPT.md`

## Important instruction

The master prompt explicitly prohibits implementation during the first phase. Antigravity must review the architecture, identify risks and unresolved decisions, and propose a plan. It must wait for explicit user approval before creating application code.

## Non-goals for the initial milestone

- Do not implement servo control before the actual mechanical model and axis mapping are supplied.
- Do not assume a particular I2S microphone, DAC, amplifier, sample rate, pinout, or audio driver.
- Do not assume a cloud API has a permanent free tier.
- Do not hard-code a model name, model endpoint, or provider feature without verifying current official documentation.
- Do not put API keys or personal data in source control.
