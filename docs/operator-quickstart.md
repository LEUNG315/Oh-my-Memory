# Operator quickstart

Use the source-tree helper for ad hoc operator checks:

```bash
bash scripts/portable-omm.sh --env-file config/omm.env memory doctor
bash scripts/portable-omm.sh --env-file config/omm.env memory query --user-id u1 --session-id s1 --query "what do you remember about me?"
bash scripts/portable-omm.sh --env-file config/omm.env audit rules show --limit 5
```

If the environment has not been bootstrapped yet, run `bash scripts/bootstrap.sh` first.
