#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
USE_MODULES="${OMM_USE_MODULES:-0}"
PYTHON_BIN="${PYTHON_BIN:-python3}"
VALIDATION_PYTHON_BIN="${PYTHON_BIN}"

find_on_path() {
  local name="$1"
  if command -v "${name}" >/dev/null 2>&1; then
    command -v "${name}"
    return 0
  fi
  return 1
}

if [[ "${USE_MODULES}" == "1" ]]; then
  export PYTHONPATH="${ROOT_DIR}/src${PYTHONPATH:+:${PYTHONPATH}}"
  OMM_CMD=("${PYTHON_BIN}" -m omm.cli)
  DEBUG_CMD=("${PYTHON_BIN}" -m omm.debug.cli)
else
  OMM_BIN="${OMM_BIN:-}"
  if [[ -z "${OMM_BIN}" ]]; then
    if [[ -x "${ROOT_DIR}/.venv/bin/omm" ]]; then
      OMM_BIN="${ROOT_DIR}/.venv/bin/omm"
    elif OMM_PATH="$(find_on_path omm)"; then
      OMM_BIN="${OMM_PATH}"
    else
      echo "oh-my-memory installed smoke: missing omm; install the package, set OMM_BIN, or set OMM_USE_MODULES=1 for source-tree mode" >&2
      exit 1
    fi
  fi
  DEBUG_BIN="${OMM_DEBUG_BIN:-}"
  if [[ -z "${DEBUG_BIN}" ]]; then
    if [[ -x "${ROOT_DIR}/.venv/bin/omm-debug" ]]; then
      DEBUG_BIN="${ROOT_DIR}/.venv/bin/omm-debug"
    elif DEBUG_PATH="$(find_on_path omm-debug)"; then
      DEBUG_BIN="${DEBUG_PATH}"
    else
      echo "oh-my-memory installed smoke: missing omm-debug; install the package, set OMM_DEBUG_BIN, or set OMM_USE_MODULES=1 for source-tree mode" >&2
      exit 1
    fi
  fi
  OMM_CMD=("${OMM_BIN}")
  DEBUG_CMD=("${DEBUG_BIN}")
  if [[ "${PYTHON_BIN}" == "python3" ]]; then
    OMM_DIR="$(cd "$(dirname "${OMM_BIN}")" && pwd)"
    if [[ -x "${OMM_DIR}/python3" ]]; then
      VALIDATION_PYTHON_BIN="${OMM_DIR}/python3"
    fi
  fi
fi

MEMORY_DOCTOR_PATH="$(mktemp)"
SKILLS_DOCTOR_PATH="$(mktemp)"
SMOKE_JSON_PATH="$(mktemp)"
cleanup() {
  rm -f "${MEMORY_DOCTOR_PATH}" "${SKILLS_DOCTOR_PATH}" "${SMOKE_JSON_PATH}"
}
trap cleanup EXIT

"${OMM_CMD[@]}" --help >/dev/null
"${OMM_CMD[@]}" --runtime-root "${ROOT_DIR}/runtime_data" memory settings >/dev/null
"${OMM_CMD[@]}" --runtime-root "${ROOT_DIR}/runtime_data" memory doctor >"${MEMORY_DOCTOR_PATH}"
"${OMM_CMD[@]}" --runtime-root "${ROOT_DIR}/runtime_data" agent skills doctor >"${SKILLS_DOCTOR_PATH}"
"${DEBUG_CMD[@]}" --help >/dev/null
"${DEBUG_CMD[@]}" --runtime-mode governance_only run-smoke >"${SMOKE_JSON_PATH}"

"${VALIDATION_PYTHON_BIN}" - <<'PY' "${ROOT_DIR}" "${MEMORY_DOCTOR_PATH}" "${SKILLS_DOCTOR_PATH}" "${SMOKE_JSON_PATH}"
from __future__ import annotations

import json
import sys
from pathlib import Path

root = Path(sys.argv[1])
memory_payload = json.loads(Path(sys.argv[2]).read_text(encoding='utf-8'))
skills_payload = json.loads(Path(sys.argv[3]).read_text(encoding='utf-8'))
smoke_payload = json.loads(Path(sys.argv[4]).read_text(encoding='utf-8'))
assert memory_payload["ok"] is True
assert memory_payload["_omm"]["command"] == "memory.doctor"
assert memory_payload["health"]["query_ready"] is True
assert skills_payload["ok"] is True
assert skills_payload["_omm"]["command"] == "agent.skills.doctor"
assert smoke_payload["ok"] is True
assert smoke_payload["prompt_has_schema"] is True
print("oh-my-memory installed smoke: ok")
PY
