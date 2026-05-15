# Portable bundle notes

A source-tree tarball of this checkout can be unpacked on another machine and used directly.

## Minimal flow

```bash
tar -xzf omm-2.1.0.tar.gz
cd omm-2.1.0
bash scripts/bootstrap_portable.sh
bash scripts/portable-smoke.sh
```

Use `bash scripts/portable-debug.sh ...` when you want to run the CLI without relying on an installed entry point.
