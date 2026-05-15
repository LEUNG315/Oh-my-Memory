# Contract

## Supported external surfaces

- `omm`
- `omm-debug` (compatibility-only)
- `omm.memory`
- `omm.contracts`

## Compatibility stance

- OMM 2.1 uses `runtime_data/store/` as the canonical structured store.
- OMM 1.x behavior is retained only as compatibility fallback where still required by the runtime.
- Internal orchestration modules are implementation details and may change without notice.
