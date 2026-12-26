# Clanker Project Guardrails

- Read `clanker_antigravity_handoff/README.md` and all relevant files in `clanker_antigravity_handoff/docs/` before making changes.
- Do not implement anything until the user explicitly approves the architecture review.
- Work milestone by milestone; never jump ahead.
- Do not silently change confirmed requirements.
- Maintain modular boundaries and provider adapters.
- Keep production independent of the Windows development PC.
- Do not invent audio hardware, I2S pins, servo mapping, servo limits or mechanical axes.
- Do not let LLM output control raw servo angles.
- Keep secrets out of source control and logs.
- Verify current official model/API documentation, quotas, data-use policies and licenses before selecting dependencies.
- Treat free online quotas as variable and non-guaranteed.
- Provide local fallback and graceful degradation.
- Add tests and update documentation for every milestone.
- Ask before destructive actions, purchases, device control or changes to persistent user data.
