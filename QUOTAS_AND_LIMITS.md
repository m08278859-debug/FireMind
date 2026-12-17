# FireMind quota and limits

## Limits

| Feature | Limit per app installation |
|---|---:|
| Deep reasoning | 45 |
| Image generation | 59 |
| Video generation | 59 |
| FireMotion P2P animation generation | 20 |

Counters are lifetime counters for the current app installation and do not reset automatically. The API returns the counts from GET /v1/usage.

## Identity and privacy

The Android app generates a random UUIDv4 and stores it in app preferences. It sends the value in X-FireMind-Install-ID. The API validates the format and stores only an HMAC-SHA256 pseudonym derived with the server-only FIREMIND_ID_PEPPER. Raw IDs and chat content are not written to the quota database.

A stable pseudonym remains linkable over time and may be personal data under applicable law. Disclose it in the privacy notice, protect the database, and define a retention policy before public deployment.

This is per-installation accounting only. Without registration, verified device attestation, or another reliable identity, it cannot guarantee one quota per human. Reinstalling the app or clearing its data can create a new installation ID; a modified client can also spoof one. Do not describe this as abuse-proof per-person limiting.

## Server configuration

Set a random, unique FIREMIND_ID_PEPPER of at least 32 characters in the server .env. Never put it in the APK or commit it to Git. Docker Compose stores /data/usage.sqlite3 in the named firemind-data volume. Back up this volume securely if usage counters must survive host replacement.

## Reservation API for future server-side features

Generation endpoints must call reserve_feature(client_hash, feature, db_path) only after authentication and request validation, before invoking a paid/expensive provider. On successful generation, call settle_reservation(..., success=True). On failure before a result is delivered, call settle_reservation(..., success=False) to refund the reserved slot. Never expose these helpers as an unauthenticated client-controlled "consume" endpoint.

The backend already provides:
- atomic quota reservations that prevent concurrent requests from exceeding a feature limit;
- idempotent settlement of an already settled reservation;
- a per-installation throttle of 30 chat requests per rolling minute;
- persistent SQLite storage with write-ahead logging.

## Current availability

The current release has a FireMotion P2P animation route with a limit of 20 successful jobs per app installation. A quota slot is reserved when a job is queued, consumed when the requesting client receives a completed result, and refunded when the job reports a failure. The route requires a compatible volunteer Kimodo worker to be online and the server-side P2P/release switches to be enabled. It is not proof that a worker is currently online or that a professional-quality clip can be generated. Deep reasoning remains disabled. Image/video routes remain separate provider-backed services and are gated by the production review.
