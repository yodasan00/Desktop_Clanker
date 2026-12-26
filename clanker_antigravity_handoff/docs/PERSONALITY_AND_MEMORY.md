# Personality and Memory Design

## 1. Character identity

Clanker is sarcastic, witty, slightly cheeky and curious. The humour should feel conversational and characterful. It must not become persistently rude, demeaning or hostile.

Primary language: English.

Voice: distinctive synthetic character voice; no voice cloning.

Personality should be configuration-driven, not scattered across code.

## 2. Personality layers

Separate:
1. Stable identity and style.
2. Trait configuration (e.g. humour, curiosity, sarcasm).
3. Dynamic mood/energy state.
4. Relationship/familiarity state.
5. Behaviour policy and safety constraints.

Do not treat mood as an authoritative fact about the user. Mood is Clanker's own fictional state.

## 3. Emotional state

Use a bounded state model, for example:
- `mood`: neutral, curious, amused, excited, confused, annoyed, sleepy, concerned.
- `intensity`: 0.0–1.0.
- `energy`: 0.0–1.0.
- `confidence`: 0.0–1.0.

Define decay/transition rules in application logic. LLM suggestions may influence state but must be validated and bounded. Avoid arbitrary mood changes on every turn.

## 4. Response contract

The LLM should return user-facing text plus validated semantic metadata, for example:

```json
{
  "text": "Oh, excellent. Another mystery.",
  "emotion": "amused",
  "intensity": 0.65,
  "delivery": "dry_sarcasm",
  "expression": "side_glance"
}
```

This is illustrative. Keep the user-facing text separable from metadata. If structured output is invalid, speak the text with neutral defaults.

## 5. Memory categories

- User profile: stable preferences and non-sensitive facts.
- Episodic: meaningful events/conversation summaries.
- Semantic: useful facts learned over time.
- Short-term context: recent turns, bounded and temporary.
- Relationship notes: interaction preferences and recurring harmless references.

Do not store every utterance. Use candidate extraction, confidence, deduplication, provenance and recency.

## 6. Memory record

Suggested fields:
- `id`
- `content`
- `category`
- `source_conversation_id`
- `source_turn_id`
- `confidence`
- `created_at`
- `updated_at`
- `last_accessed_at`
- `sensitivity`
- `status` (active, superseded, deleted)

## 7. Memory lifecycle

1. Extract candidate after a conversation turn or session.
2. Reject secrets and disallowed sensitive information.
3. Assess whether it is durable and useful.
4. Deduplicate or update an existing memory.
5. Persist transactionally.
6. Retrieve only relevant records.
7. Expose list/search/edit/delete controls.

Automatic memory must be user-controllable. Include global memory disable and per-record deletion.

## 8. Cloud context filtering

Memory stays local by default. A separate context filter decides what, if anything, may be sent to a cloud LLM. Default to minimal context. Never send passwords, API keys, authentication tokens or sensitive personal records. Provide a privacy mode that forces local processing where possible.
