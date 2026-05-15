#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON_BIN="${PYTHON_BIN:-python3}"
DIST_DIR="${DIST_DIR:-${ROOT_DIR}/dist}"
TMP_ROOT="$(mktemp -d)"

cleanup() {
  rm -rf "${TMP_ROOT}"
}
trap cleanup EXIT

verify_wheel_metadata() {
  local artifact_path="$1"
  "${PYTHON_BIN}" - <<'PY' "${artifact_path}"
from __future__ import annotations

import sys
import zipfile
from pathlib import Path

wheel_path = Path(sys.argv[1])
required = {
    'omm/cli.py',
    'omm/runtime/agent/skills.py',
    'omm/runtime/agent/mcp.py',
    'omm/runtime/services/agent.py',
    'omm/runtime/services/memory.py',
    'omm/runtime/services/bridge_omx.py',
    'omm/runtime/services/audit.py',
}
with zipfile.ZipFile(wheel_path) as zf:
    names = set(zf.namelist())
    missing = sorted(required - names)
    if missing:
        raise SystemExit(f'missing wheel members: {missing}')
    metadata_name = next(name for name in names if name.endswith('.dist-info/METADATA'))
    entrypoints_name = next(name for name in names if name.endswith('.dist-info/entry_points.txt'))
    metadata = zf.read(metadata_name).decode('utf-8')
    entrypoints = zf.read(entrypoints_name).decode('utf-8')
    assert 'Name: omm' in metadata
    assert 'Version: 2.1.0' in metadata
    assert 'omm = omm.cli:main' in entrypoints
    assert 'omm-debug = omm.compat.cli:main' in entrypoints
print('oh-my-memory release artifact verify: wheel metadata ok')
PY
}

verify_sdist_metadata() {
  local artifact_path="$1"
  "${PYTHON_BIN}" - <<'PY' "${artifact_path}"
from __future__ import annotations

import sys
import tarfile
from pathlib import Path

sdist_path = Path(sys.argv[1])
required = {
    'docs/quickstart.md',
    'docs/usage.md',
    'runtime_data/skills/INDEX.md',
    'runtime_data/mcp/registry.json',
    'runtime_data/store/turns.jsonl',
    'scripts/portable-omm.sh',
    'scripts/verify_release_artifacts.sh',
}
with tarfile.open(sdist_path, 'r:gz') as tf:
    names = tf.getnames()
    root = names[0].split('/', 1)[0]
    normalized = {name[len(root) + 1:] for name in names if name.startswith(root + '/')}
    missing = sorted(required - normalized)
    if missing:
        raise SystemExit(f'missing sdist members: {missing}')
    pkg_info = tf.extractfile(f'{root}/PKG-INFO').read().decode('utf-8')
    assert 'Name: omm' in pkg_info
    assert 'Version: 2.1.0' in pkg_info
print('oh-my-memory release artifact verify: sdist metadata ok')
PY
}

verify_installed_artifact() {
  local artifact_path="$1"
  local label="$2"
  local venv_dir="${TMP_ROOT}/${label}-venv"
  local install_python="${venv_dir}/bin/python"

  "${PYTHON_BIN}" -m venv "${venv_dir}"
  OMM_BIN="${venv_dir}/bin/omm" \
  OMM_DEBUG_BIN="${venv_dir}/bin/omm-debug" \
  PYTHON_BIN="${install_python}" \
  "${install_python}" -m pip install "${artifact_path}" >/dev/null
  OMM_BIN="${venv_dir}/bin/omm" \
  OMM_DEBUG_BIN="${venv_dir}/bin/omm-debug" \
  PYTHON_BIN="${install_python}" \
  bash "${ROOT_DIR}/scripts/installed_smoke.sh" >/dev/null
  printf 'oh-my-memory release artifact verify: %s installed smoke ok\n' "${label}"
}

verify_sdist_artifact() {
  local artifact_path="$1"
  local extract_dir="${TMP_ROOT}/sdist-unpack"

  mkdir -p "${extract_dir}"
  tar -xzf "${artifact_path}" -C "${extract_dir}"
  local unpacked_root
  unpacked_root="$(find "${extract_dir}" -mindepth 1 -maxdepth 1 -type d | head -n 1)"
  if [[ -z "${unpacked_root}" ]]; then
    echo "oh-my-memory release artifact verify: failed to unpack sdist" >&2
    exit 1
  fi
  bash "${unpacked_root}/scripts/bootstrap.sh" >/dev/null
  bash "${unpacked_root}/scripts/portable-smoke.sh" >/dev/null
  printf 'oh-my-memory release artifact verify: %s installed smoke ok\n' "sdist"
}

rm -rf "${DIST_DIR}"
mkdir -p "${DIST_DIR}"
"${PYTHON_BIN}" - <<'PY' "${DIST_DIR}"
from pathlib import Path
from setuptools import build_meta
import sys
out = Path(sys.argv[1])
print(build_meta.build_wheel(str(out)))
print(build_meta.build_sdist(str(out)))
PY

WHEEL_PATH="$(find "${DIST_DIR}" -maxdepth 1 -type f -name '*.whl' | head -n 1)"
SDIST_PATH="$(find "${DIST_DIR}" -maxdepth 1 -type f -name '*.tar.gz' | head -n 1)"

if [[ -z "${WHEEL_PATH}" || -z "${SDIST_PATH}" ]]; then
  echo "oh-my-memory release artifact verify: missing built artifacts in ${DIST_DIR}" >&2
  exit 1
fi

verify_wheel_metadata "${WHEEL_PATH}"
verify_sdist_metadata "${SDIST_PATH}"
verify_installed_artifact "${WHEEL_PATH}" wheel
verify_sdist_artifact "${SDIST_PATH}"
