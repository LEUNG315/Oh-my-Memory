# Runtime data template

This directory is the sanitized runtime template shipped with the standalone OMM 2.1 checkout.

- `store/` is the canonical structured store
- `memory/` holds daily memory markdown
- `user_logs/` holds operator-visible audit entries
- `engine/` holds local engine state

`scripts/bootstrap.sh` and `scripts/bootstrap_portable.sh` keep these directories initialized for local use.
