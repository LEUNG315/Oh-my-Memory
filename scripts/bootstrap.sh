#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON_BIN="${PYTHON_BIN:-python3}"
VENV_DIR="${ROOT_DIR}/.venv"
PIP_BIN="${VENV_DIR}/bin/pip"
RUNTIME_ROOT="${ROOT_DIR}/runtime_data"
STORE_ROOT="${RUNTIME_ROOT}/store"
ENV_FILE="${ROOT_DIR}/config/omm.env"
HOST_SITE_PACKAGES="$("${PYTHON_BIN}" - <<'PY'
import site
paths = []
for getter in (getattr(site, "getsitepackages", None), getattr(site, "getusersitepackages", None)):
    if getter is None:
        continue
    value = getter()
    if isinstance(value, str):
        value = [value]
    for item in value:
        if item and item not in paths:
            paths.append(item)
print(":".join(paths))
PY
)"

"${PYTHON_BIN}" -m venv "${VENV_DIR}"
PYTHONPATH="${HOST_SITE_PACKAGES}${PYTHONPATH:+:${PYTHONPATH}}" \
  "${PIP_BIN}" install --no-build-isolation -e "${ROOT_DIR}"

mkdir -p "${ROOT_DIR}/config" "${STORE_ROOT}"
mkdir -p \
  "${RUNTIME_ROOT}/tools" \
  "${RUNTIME_ROOT}/skills" \
  "${RUNTIME_ROOT}/mcp" \
  "${RUNTIME_ROOT}/knowledge" \
  "${RUNTIME_ROOT}/memory" \
  "${RUNTIME_ROOT}/user_logs" \
  "${RUNTIME_ROOT}/engine"

for canonical_file in turns.jsonl facts.jsonl rules.jsonl artifacts.jsonl; do
  if [[ ! -f "${STORE_ROOT}/${canonical_file}" ]]; then
    : > "${STORE_ROOT}/${canonical_file}"
  fi
done

if [[ ! -f "${ENV_FILE}" ]]; then
  cp "${ROOT_DIR}/config/omm.env.example" "${ENV_FILE}"
fi

python3 - <<'PY' "${ENV_FILE}" "${RUNTIME_ROOT}" "${ROOT_DIR}"
from pathlib import Path
import sys

env_path = Path(sys.argv[1])
runtime_root = sys.argv[2]
root_dir = sys.argv[3]
lines = env_path.read_text(encoding='utf-8').splitlines()
updated = []
for line in lines:
    if line.startswith('OMM_RUNTIME_ROOT='):
        updated.append(f'OMM_RUNTIME_ROOT={runtime_root}')
    elif line.startswith('OMM_HOST_BACKEND_WORKDIR='):
        updated.append(f'OMM_HOST_BACKEND_WORKDIR={root_dir}')
    else:
        updated.append(line)
env_path.write_text('\n'.join(updated) + '\n', encoding='utf-8')
PY

echo "oh-my-memory bootstrap complete."
