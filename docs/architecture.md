# Architecture

OMM 2.1 is organized around a small set of runtime roles:

- `omm.memory` — canonical memory kernel and store access
- `omm.runtime` — settings and orchestration entrypoints
- `omm.integrations` — OMX / Codex sync helpers
- `omm.debug` — operator CLI
- `omm.contracts` — shared deltas and report payloads

Internal support remains split across governance, host, engine, and adapters so the live package keeps feature boundaries readable without promising those internal modules as stable external APIs.
