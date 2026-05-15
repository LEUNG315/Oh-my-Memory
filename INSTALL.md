# OMM 2.2.0 Portable Install Guide

This tarball is a portable source-tree bundle for **OMM 2.2.0**.

## 1. Requirements

- Linux/macOS shell environment with `bash`
- `python3` available on `PATH`
- Python version **3.11+**

Check Python version:

```bash
python3 --version
```

## 2. Unpack

```bash
tar -xzf omm-2.2.0-portable.tar.gz
cd omm-2.2.0
```

If your tarball filename differs, replace it with the actual filename.

## 3. Bootstrap the portable runtime

```bash
bash scripts/bootstrap_portable.sh
```

This will:

- create `config/omm.env` if missing
- prepare `runtime_data/`
- initialize the canonical store under `runtime_data/store/`
- rewrite runtime paths to match the unpacked location

## 4. Run a quick smoke check

```bash
bash scripts/portable-smoke.sh
```

## 5. Run OMM directly from the unpacked tree

```bash
bash scripts/portable-omm.sh --env-file config/omm.env memory doctor
bash scripts/portable-omm.sh --env-file config/omm.env memory settings
bash scripts/portable-omm.sh --env-file config/omm.env agent skills list
```

## 6. Optional: migrate existing runtime data

If you want this machine to continue from another OMM 2.1 environment, copy the needed data into:

- `runtime_data/store/`
- other required `runtime_data/` subdirectories

Then rerun:

```bash
bash scripts/portable-smoke.sh
```

## 7. Notes

- `omm` is the primary CLI surface.
- `omm-debug` exists only as a compatibility shim.
- The portable helper uses the local source tree and does not require an installed wheel.
- For operator-focused usage, also see `docs/portable-bundle.md` and `docs/operator-quickstart.md`.
