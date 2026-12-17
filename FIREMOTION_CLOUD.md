# FireMotion cloud adapter status

This document describes the earlier provider-backed experiment. It is **not the active FireMotion generation path**.

Current FireMotion uses a brokered P2P compute pool. See [P2P_ARCHITECTURE.md](P2P_ARCHITECTURE.md) and [worker/README.md](worker/README.md).

The Android app no longer calls the Replicate Kimodo, Uthana, or hosted Wan animation routes. FireMotion v1 currently supports the official NVIDIA Kimodo-SOMA-RP-v1.2 model running locally on a volunteer worker and returning BVH. No Replicate token is required for this P2P path.

The older backend adapter file is retained as legacy code for reference but is not exposed by the active FireMotion API. Do not configure cloud provider tokens for FireMotion. Image/video endpoints elsewhere in FireMind remain separate services and are not part of this P2P animation worker.
