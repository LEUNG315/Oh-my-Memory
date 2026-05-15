# Usage

## Public interface

The standalone package exposes:

- primary CLI: `omm`
- compatibility-only CLI: `omm-debug`

For Python consumers, the stable schema surface is `omm.contracts`.

## Core commands

```bash
.venv/bin/omm --env-file config/omm.env memory settings
.venv/bin/omm --env-file config/omm.env memory doctor
.venv/bin/omm --env-file config/omm.env memory query --user-id default --query "remembered facts"
.venv/bin/omm --env-file config/omm.env audit doctor --include-snapshot
.venv/bin/omm --env-file config/omm.env agent respond --user-id default --query "continue"
.venv/bin/omm --env-file config/omm.env agent skills list
.venv/bin/omm --env-file config/omm.env agent skills doctor
.venv/bin/omm --env-file config/omm.env agent mcp doctor
```

## OMX / Codex sync

```bash
.venv/bin/omm --runtime-root ./runtime_data bridge omx doctor --sessions-root ~/.codex/sessions
.venv/bin/omm --runtime-root ./runtime_data bridge omx sync --sessions-root ~/.codex/sessions
.venv/bin/omm --runtime-root ./runtime_data bridge omx watch --sessions-root ~/.codex/sessions
```

## Release verification

```bash
bash scripts/installed_smoke.sh
bash scripts/portable-smoke.sh
bash scripts/verify_release_artifacts.sh
```


## OMX hook provider

```bash
.venv/bin/omm --runtime-root ./runtime_data provider omx healthcheck
.venv/bin/omm --runtime-root ./runtime_data provider omx pre-context --user-id default --query "继续昨天的 OMM/OMX 集成" --session-id omx-session-1
.venv/bin/omm --runtime-root ./runtime_data provider omx pre-execution-rules --query "实现新的 provider" --task-type coding --session-id omx-session-1 --project-path /tmp/project
.venv/bin/omm --runtime-root ./runtime_data provider omx session-resume --session-id omx-session-1
.venv/bin/omm --runtime-root ./runtime_data provider omx post-turn-commit --session-id omx-session-1 --turn-id turn-1 --user-message "继续集成" --assistant-message "已完成 provider MVP" --project-path /tmp/project
```

See also: `docs/2.2-omx-hook-provider.md`.
