# FireMind — external safety model policy

> **STATUS: ALL SIX CLOUD SAFETY MODEL SLOTS ARE DISABLED. NO PROMPTS ARE SENT TO THIRD-PARTY MODERATION MODELS.**

The project requirement mentions six cloud safety models. They are intentionally not connected yet because each provider would receive some representation of the user's message or answer. This is a separate disclosure and processing operation, not a harmless local check.

Before enabling any provider, the project owner must document and approve, for each one:
- provider and exact model/version;
- legal entity and subprocessor list;
- processing and storage countries;
- data categories sent (full text, excerpts, redacted features, or scores);
- whether prompts or outputs are retained, logged or used for training;
- deletion behavior and incident process;
- contractual data-processing terms and transfer mechanisms;
- legal basis, user notice and any required consent;
- security review and a test proving the provider does not receive unnecessary context.

The user's privacy requirement says the developer must not read conversations and that no unnecessary external party should receive them. Sending every prompt to six independent providers would expand the trust boundary and could expose sensitive content to six additional systems. Therefore, the default is disabled. Local filters run first; cloud review must remain off until the project owner has made an informed, documented decision and legal review is complete.

No provider credentials belong in the Android APK, Git history, or public repository. Providers must be called from the server with short-lived or rotated secrets. Provider failures must fail closed if cloud validation is made a required part of the production safety design.

A provider slot in code or a checklist does not mean a model is connected or a contract is in place.
