# FireMind quota and limits

## Limits

| Feature | Limit per app installation |
|---|---:|
| Deep reasoning | 45 |
| Standalone image generation | Disabled |
| Standalone hosted video generation | Disabled |
| FireMotion rendering | 20 |

FireMotion's 20-render quota is a local server-side resource limit, not a paid-provider credit balance. It protects the server from excessive CPU/render use. Counters are lifetime counters for the current app installation and do not reset automatically. Each finished video may be up to 1 hour; each job has a maximum 30-hour deadline starting when it enters the queue.

## Identity and privacy

The Android app generates a random UUIDv4 and stores it in app preferences. It sends the value in X-FireMind-Install-ID. The API validates the format and stores only an HMAC-SHA256 pseudonym derived with the server-only FIREMIND_ID_PEPPER. Raw IDs and chat content are not written to the quota database.

A stable pseudonym remains linkable over time and may be personal data under applicable law. Disclose it in the privacy notice, protect the database, and define a retention policy before public deployment.

This is per-installation accounting only. Without registration, verified device attestation, or another reliable identity, it cannot guarantee one quota per human. Reinstalling the app or clearing its data can create a new installation ID; a modified client can also spoof one. Do not describe this as abuse-proof per-person limiting.

## Server configuration

Set a random, unique FIREMIND_ID_PEPPER of at least 32 characters in the server .env. Never put it in the APK or commit it to Git. Docker Compose stores /data/usage.sqlite3 in the named firemind-data volume. Back up this volume securely if usage counters must survive host replacement.

## Reservation API

FireMotion calls reserve_feature only after authentication, request validation, prompt filtering and renderer availability checks. Successful rendering commits the reservation. Failed rendering refunds it. A persistent SQLite queue allows one Blender job to render at a time; up to two active jobs may be queued per installation. Jobs and outputs are stored in /data/firemotion on the firemind-data Docker volume. The job prompt is stored while queued/running, then cleared on completion/failure; pseudonymous installation ownership and job metadata remain for accounting. The Android app polls status and downloads results by authenticated streaming, without Base64 or whole-file RAM buffering. Completed files are deleted after 7 days.

The backend includes atomic reservations, idempotent settlement, per-installation rate limits and persistent SQLite usage storage. These are abuse controls, not guaranteed per-person limits.

## Current availability

FireMotion is available only when Blender and ffprobe are installed on the self-hosted backend and the production release gate is open. Image/video provider generation and deep reasoning are not active. A displayed quota is not evidence that an unconnected feature can generate output.
