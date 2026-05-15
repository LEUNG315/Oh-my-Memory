# Quickstart

## Bootstrap a local checkout

```bash
bash scripts/bootstrap.sh
cp config/omm.env.example config/omm.env
.venv/bin/omm --env-file config/omm.env memory settings
.venv/bin/omm --env-file config/omm.env memory doctor
.venv/bin/omm --env-file config/omm.env audit doctor --include-snapshot
```

## Fast verification

```bash
.venv/bin/omm --env-file config/omm.env memory query --user-id default --query "remembered facts"
bash scripts/portable-smoke.sh
```

## Notes

- The default runtime root for this checkout is `./runtime_data`.
- The canonical memory store lives under `./runtime_data/store/`.
- `config/omm.env` is optional if you pass explicit CLI flags.
- `omm-debug` remains available as a compatibility-only shim.
