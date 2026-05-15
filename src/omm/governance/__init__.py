"""Governance-layer readers, writers, and path helpers for the oh-my-memory runtime."""

from __future__ import annotations

from importlib import import_module


_EXPORTS: dict[str, tuple[str, str]] = {
    "RuntimePaths": ("omm.governance.paths", "RuntimePaths"),
    "GovernanceReader": ("omm.governance.readers", "GovernanceReader"),
    "GovernanceWriter": ("omm.governance.writers", "GovernanceWriter"),
    "format_clarification_entry": ("omm.governance.formatters", "format_clarification_entry"),
    "format_daily_entry": ("omm.governance.formatters", "format_daily_entry"),
    "format_user_log_entry": ("omm.governance.formatters", "format_user_log_entry"),
}

__all__ = list(_EXPORTS)


def __getattr__(name: str):
    try:
        module_name, attr_name = _EXPORTS[name]
    except KeyError as exc:  # pragma: no cover
        raise AttributeError(name) from exc
    value = getattr(import_module(module_name), attr_name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
