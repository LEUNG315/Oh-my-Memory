# OMM 2.1 package layout

This standalone export keeps the package surface grouped by function.

## Stable operator-facing areas

- `omm.memory`
  - memory records
  - file-backed store
  - ingest/query facade
  - runtime-data bridge helpers
- `omm.runtime`
  - settings
  - heartbeat / planning / response orchestration
  - `runtime.agent` single-agent runtime surface
  - `runtime.services` CLI-facing service assembly
  - decay and env loading
- `omm.bridge`
  - OMX / Codex turn ingestion and sync boundary
- `omm.audit`
  - transcript, session, and decay audit helpers
- `omm.compat`
  - env aliases and compatibility shims
- `omm.debug`
  - `omm-debug` compatibility-only CLI
- `omm.contracts`
  - shared schemas and delta payloads

## Internal support areas

- `omm.governance` — runtime markdown/json read-write helpers
- `omm.host` — context building, prompting, tool policy, host backend glue
- `omm.engine` — local retrieval adapter
- `omm.adapters` — commit/orchestration adapters

## Runtime data layout

- `runtime_data/store/` — canonical structured store
- `runtime_data/memory/` — daily memory markdown
- `runtime_data/user_logs/` — user-visible audit logs
- `runtime_data/engine/` — local engine snapshots/state
- `runtime_data/skills/` — skill metadata/index

## Read/write ownership map

- memory-native reads
  - fact view
  - rule review view
  - active plan/work-unit records
  - skill registry
  - MCP registry
- audit-derived reads
  - session manifest
  - session recovery view
  - transcript log
  - user log
  - weekly summary source dates
  - decay audit log
- governance-owned writes
  - state patch
  - daily entry
  - fact/rule materialization
  - clarification / task-plan / work-unit records
  - knowledge / experience / weekly / project / skill candidate promotion
- audit-owned writes
  - transcript entry
  - session manifest
  - user log entry
  - decay audit log

Host note:
- `omm.host.response_orchestrator` and `omm.host.tool_mediator` are compatibility facades only; single-agent runtime ownership now lives under `omm.runtime.agent`.

## Rule of thumb

If a surface is required to run the standalone package today, it belongs in the root package map above. Historical planning material should stay outside the live release checkout.
