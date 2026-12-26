---
name: architecture-review
description: >-
  Perform the M0 architecture review for the Clanker project. Use when reviewing
  the handoff package, verifying external APIs/models/licenses, assessing
  Raspberry Pi 4 feasibility, or updating the review, verification, and roadmap
  documents before implementation begins.
---

# Clanker Architecture Review

1. Read the full handoff package in `clanker_antigravity_handoff/` (`README.md`, `ANTIGRAVITY_MASTER_PROMPT.md`, and all files in `docs/`).
2. Do not create application source code.
3. Inspect current official documentation for proposed APIs, models, and libraries.
4. Record exact source URLs and access date.
5. Evaluate Raspberry Pi 4 8GB feasibility, including concurrent CPU/RAM demands.
6. Identify contradictions, missing decisions, and risks.
7. Propose a dependency matrix and deployment profiles.
8. Propose module boundaries, state machine, and event contracts.
9. Produce a prioritized implementation plan and measurable acceptance criteria.
10. Return a concise decision report and wait for explicit user approval.

## Output

- `clanker_antigravity_handoff/docs/ANTIGRAVITY_REVIEW.md`
- `clanker_antigravity_handoff/docs/VERIFICATION_REPORT.md`
- `clanker_antigravity_handoff/docs/REVISED_ROADMAP.md`

Do not modify the confirmed baseline documents without explaining each proposed change and obtaining approval.
