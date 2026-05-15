# oh-my-memory 2.2

This directory is the standalone **OMM 2.2** source checkout with structured OMX hook-provider support.

## Package stance

- version: `2.2.0`
- primary runtime path: `omm.memory`
- canonical runtime store: `runtime_data/store/`
- OMM 1.x status: archived compatibility fallback only

## What is included

- installable Python package under `src/`
- primary `omm` CLI
- `omm-debug` compatibility-only shim
- bootstrap / portable bootstrap / smoke scripts under `scripts/`
- a sanitized runtime template under `runtime_data/`
- concise operator docs under `docs/`
- structured OMX hook provider surface under `omm provider omx ...` and `src/omm/integrations/omx_provider.py`

## What is intentionally excluded

- live memory logs
- live user logs
- live transcripts
- local virtualenv / caches

## Current local layout

- checkout root: `./`
- runtime root: `./runtime_data`
- canonical store: `./runtime_data/store/`

## Package layout

- `src/omm/memory/`
  - canonical memory kernel: records, store, ingest facade, runtime-data helpers
- `src/omm/runtime/`
  - settings, orchestration, planning, response, decay, heartbeat
- `src/omm/bridge/`
  - OMX / Codex bridge boundary
- `src/omm/audit/`
  - audit/session/transcript support
- `src/omm/compat/`
  - legacy env / CLI shims
- `src/omm/contracts/`
  - shared payload / delta schemas

Internal support modules stay in:

- `src/omm/governance/`
- `src/omm/host/`
- `src/omm/engine/`
- `src/omm/adapters/`

## Quick start

```bash
bash scripts/bootstrap.sh
cp config/omm.env.example config/omm.env
.venv/bin/omm --env-file config/omm.env memory settings
.venv/bin/omm --env-file config/omm.env memory doctor
```

For operator details, see:

- `docs/quickstart.md`
- `docs/usage.md`
- `docs/package-layout.md`
- `docs/2.1-engineering-implementation-plan.md`
- `docs/2.2-omx-hook-provider.md`
