from __future__ import annotations

import argparse
import json
from typing import Any, Sequence

from omm.runtime import generate_response
from omm.runtime.env import settings_from_sources
from omm.runtime.services.agent import (
    build_agent_doctor_payload,
    build_agent_mcp_doctor_payload,
    build_agent_mcp_list_payload,
    build_agent_mcp_show_payload,
    build_agent_session_payload,
    build_agent_skills_doctor_payload,
    build_agent_skills_list_payload,
    build_agent_skills_show_payload,
)
from omm.runtime.services.audit import build_audit_decay_payload, build_audit_doctor_payload, build_audit_rules_payload
from omm.runtime.services.bridge_omx import build_bridge_omx_doctor_payload, run_bridge_omx_command
from omm.runtime.services.memory import build_memory_doctor_payload, build_memory_query_payload, build_memory_settings_payload
from omm.runtime.services.omx_provider import run_omx_provider_command


_PROFILE_MAP = {
    "memory_only": "governed_memory",
    "omx_bridge": "governed_memory",
    "single_agent": "bounded_coder",
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="omm", description="Primary OMM 2.2 command surface")
    parser.add_argument("--runtime-root", default=None)
    parser.add_argument("--env-file", default=None)
    parser.add_argument("--profile", choices=sorted(_PROFILE_MAP), default=None)
    subparsers = parser.add_subparsers(dest="domain", required=True)

    memory = subparsers.add_parser("memory", help="Memory-oriented commands")
    memory_sub = memory.add_subparsers(dest="memory_command", required=True)
    memory_sub.add_parser("settings", help="Show resolved settings")
    memory_sub.add_parser("doctor", help="Check memory runtime health")
    memory_query = memory_sub.add_parser("query", help="Query memory")
    memory_query.add_argument("--user-id", required=True)
    memory_query.add_argument("--query", required=True)
    memory_query.add_argument("--session-id")
    memory_query.add_argument("--force-engine", action="store_true")

    bridge = subparsers.add_parser("bridge", help="Bridge commands")
    bridge_sub = bridge.add_subparsers(dest="bridge_domain", required=True)
    bridge_omx = bridge_sub.add_parser("omx", help="OMX bridge")
    bridge_omx_sub = bridge_omx.add_subparsers(dest="bridge_omx_command", required=True)
    omx_sync = bridge_omx_sub.add_parser("sync", help="Sync turns from OMX/Codex sessions")
    omx_sync.add_argument("--sessions-root", default=None)
    omx_sync.add_argument("--cursor-file", default=None)
    omx_sync.add_argument("--limit", type=int, default=None)
    omx_sync.add_argument("--since", default=None)
    omx_sync.add_argument("--user-id", default="default")
    omx_watch = bridge_omx_sub.add_parser("watch", help="Watch OMX/Codex sessions")
    omx_watch.add_argument("--interval-seconds", type=float, default=3.0)
    omx_watch.add_argument("--sessions-root", default=None)
    omx_watch.add_argument("--cursor-file", default=None)
    omx_watch.add_argument("--since", default=None)
    omx_watch.add_argument("--limit", type=int, default=None)
    omx_watch.add_argument("--user-id", default="default")
    omx_watch.add_argument("--max-iterations", type=int, default=None)
    omx_ingest = bridge_omx_sub.add_parser("ingest", help="Ingest one OMX turn")
    omx_ingest.add_argument("--session-id", required=True)
    omx_ingest.add_argument("--turn-id", required=True)
    omx_ingest.add_argument("--user-message", required=True)
    omx_ingest.add_argument("--assistant-message", required=True)
    omx_ingest.add_argument("--date-text", default=None)
    omx_ingest.add_argument("--time-text", default=None)
    omx_ingest.add_argument("--project-path", default="")
    omx_ingest.add_argument("--source-path", default="")
    omx_ingest.add_argument("--timezone", default="UTC")
    omx_ingest.add_argument("--timestamp", default="")
    omx_ingest.add_argument("--user-id", default="default")
    omx_ingest.add_argument("--cursor-file", default=None)
    omx_doctor = bridge_omx_sub.add_parser("doctor", help="Check OMX bridge runtime health")
    omx_doctor.add_argument("--sessions-root", default=None)
    omx_doctor.add_argument("--cursor-file", default=None)

    provider = subparsers.add_parser("provider", help="Provider integration commands")
    provider_sub = provider.add_subparsers(dest="provider_domain", required=True)
    provider_omx = provider_sub.add_parser("omx", help="OMX hook provider")
    provider_omx_sub = provider_omx.add_subparsers(dest="provider_omx_command", required=True)
    provider_health = provider_omx_sub.add_parser("healthcheck", help="Check OMX provider health")
    provider_health.add_argument("--sessions-root", default=None)
    provider_health.add_argument("--cursor-file", default=None)
    provider_pre_context = provider_omx_sub.add_parser("pre-context", help="Build structured pre-turn memory context")
    provider_pre_context.add_argument("--user-id", default="default")
    provider_pre_context.add_argument("--query", required=True)
    provider_pre_context.add_argument("--session-id", default=None)
    provider_pre_context.add_argument("--project-path", default="")
    provider_pre_context.add_argument("--top-k", type=int, default=6)
    provider_pre_exec = provider_omx_sub.add_parser("pre-execution-rules", help="Build narrowed execution constraints")
    provider_pre_exec.add_argument("--query", required=True)
    provider_pre_exec.add_argument("--task-type", default="coding")
    provider_pre_exec.add_argument("--session-id", default=None)
    provider_pre_exec.add_argument("--project-path", default="")
    provider_pre_exec.add_argument("--top-k", type=int, default=4)
    provider_resume = provider_omx_sub.add_parser("session-resume", help="Recover session summary for OMX")
    provider_resume.add_argument("--session-id", required=True)
    provider_commit = provider_omx_sub.add_parser("post-turn-commit", help="Commit one OMX turn directly into OMM memory")
    provider_commit.add_argument("--session-id", required=True)
    provider_commit.add_argument("--turn-id", required=True)
    provider_commit.add_argument("--user-message", required=True)
    provider_commit.add_argument("--assistant-message", required=True)
    provider_commit.add_argument("--timestamp", default="")
    provider_commit.add_argument("--timezone", default="UTC")
    provider_commit.add_argument("--project-path", default="")
    provider_commit.add_argument("--source-path", default="")
    provider_commit.add_argument("--user-id", default="default")
    provider_commit.add_argument("--current-goal", default="")
    provider_commit.add_argument("--active-plan-id", default="")
    provider_commit.add_argument("--active-work-unit-id", default="")
    provider_commit.add_argument("--active-artifact", action="append", default=[])

    agent = subparsers.add_parser("agent", help="Single-agent runtime commands")
    agent_sub = agent.add_subparsers(dest="agent_command", required=True)
    agent_sub.add_parser("doctor", help="Check single-agent runtime health")
    agent_respond = agent_sub.add_parser("respond", help="Generate a response")
    agent_respond.add_argument("--user-id", required=True)
    agent_respond.add_argument("--query", required=True)
    agent_respond.add_argument("--session-id")
    agent_respond.add_argument("--force-engine", action="store_true")
    agent_respond.add_argument("--include-prompt", action="store_true")
    agent_respond.add_argument("--acknowledge-rules", action="store_true")
    agent_respond.add_argument("--approve-backend-mutation", action="store_true")
    agent_respond.add_argument("--backend-approval-note", default=None)
    session = agent_sub.add_parser("session", help="Session recovery helpers")
    session_sub = session.add_subparsers(dest="agent_session_command", required=True)
    session_show = session_sub.add_parser("show", help="Show session manifest/recovery")
    session_show.add_argument("--session-id", required=True)
    skills = agent_sub.add_parser("skills", help="Inspect runtime skills")
    skills.add_argument("action", choices=["list", "show", "doctor"])
    skills.add_argument("name", nargs="?")
    mcp = agent_sub.add_parser("mcp", help="Inspect runtime MCP resources")
    mcp.add_argument("action", choices=["list", "show", "doctor"])
    mcp.add_argument("name", nargs="?")
    mcp.add_argument("--server", default=None)
    mcp.add_argument("--resource", default=None)
    backend = agent_sub.add_parser("backend", help="Backend helpers")
    backend_sub = backend.add_subparsers(dest="agent_backend_command", required=True)
    backend_sub.add_parser("verify", help="Verify configured backend")

    audit = subparsers.add_parser("audit", help="Audit and decay commands")
    audit_sub = audit.add_subparsers(dest="audit_command", required=True)
    audit_doctor = audit_sub.add_parser("doctor", help="Check audit and governance runtime health")
    audit_doctor.add_argument("--include-snapshot", action="store_true")
    rules = audit_sub.add_parser("rules", help="Show rule review state")
    rules_sub = rules.add_subparsers(dest="audit_rules_command", required=True)
    rules_show = rules_sub.add_parser("show", help="Show rules")
    rules_show.add_argument("--limit", type=int, default=5)
    rules_show.add_argument("--date-text", default=None)
    decay = audit_sub.add_parser("decay", help="Run decay review")
    decay_sub = decay.add_subparsers(dest="audit_decay_command", required=True)
    decay_run = decay_sub.add_parser("run", help="Run decay")
    decay_run.add_argument("--date-text", required=True)
    decay_run.add_argument("--limit", type=int, default=20)
    decay_run.add_argument("--apply", action="store_true")

    compat = subparsers.add_parser("compat", help="Compatibility-only shims")
    compat_sub = compat.add_subparsers(dest="compat_command", required=True)
    compat_debug = compat_sub.add_parser("debug", help="Pass through to compatibility-only omm-debug")
    compat_debug.add_argument("args", nargs=argparse.REMAINDER)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    _validate_args(parser, args)
    if args.domain == "compat":
        from omm.compat.cli import main as compat_debug_main

        return compat_debug_main(list(args.args))
    settings = _build_settings(args)
    if args.domain == "memory" and args.memory_command == "settings":
        payload = build_memory_settings_payload(settings, env_file=args.env_file)
        return _emit_json("memory.settings", payload)
    if args.domain == "memory" and args.memory_command == "doctor":
        payload = build_memory_doctor_payload(settings, env_file=args.env_file)
        return _emit_json("memory.doctor", payload, ok=payload.get("ok", False))
    if args.domain == "memory" and args.memory_command == "query":
        payload = build_memory_query_payload(
            settings,
            user_id=args.user_id,
            query=args.query,
            session_id=args.session_id,
            force_engine=args.force_engine,
        )
        return _emit_json("memory.query", payload)
    if args.domain == "bridge" and args.bridge_domain == "omx":
        if args.bridge_omx_command == "doctor":
            payload = build_bridge_omx_doctor_payload(
                settings,
                sessions_root=args.sessions_root,
                cursor_file=args.cursor_file,
            )
            return _emit_json("bridge.omx.doctor", payload, ok=payload.get("ok", False))
        payload = run_bridge_omx_command(settings, args)
        return _emit_json(f"bridge.omx.{args.bridge_omx_command}", payload, ok=payload.get("ok", False))
    if args.domain == "provider" and args.provider_domain == "omx":
        payload = run_omx_provider_command(settings, args)
        ok = payload.get("ok", True) if isinstance(payload, dict) else True
        return _emit_json(f"provider.omx.{args.provider_omx_command}", payload, ok=ok)
    if args.domain == "agent" and args.agent_command == "skills":
        if args.action == "list":
            payload = build_agent_skills_list_payload(settings)
            return _emit_json("agent.skills.list", payload)
        if args.action == "show":
            payload = build_agent_skills_show_payload(settings, args.name)
            return _emit_json("agent.skills.show", payload, ok=payload.get("ok", False))
        payload = build_agent_skills_doctor_payload(settings)
        return _emit_json("agent.skills.doctor", payload, ok=payload.get("ok", False))
    if args.domain == "agent" and args.agent_command == "mcp":
        if args.action == "list":
            payload = build_agent_mcp_list_payload(settings, server=args.server, resource=args.resource)
            return _emit_json("agent.mcp.list", payload)
        if args.action == "show":
            payload = build_agent_mcp_show_payload(settings, args.name)
            return _emit_json("agent.mcp.show", payload, ok=payload.get("ok", False))
        payload = build_agent_mcp_doctor_payload(settings)
        return _emit_json("agent.mcp.doctor", payload, ok=payload.get("ok", False))
    if args.domain == "agent" and args.agent_command == "doctor":
        payload = build_agent_doctor_payload(settings, env_file=args.env_file)
        return _emit_json("agent.doctor", payload, ok=payload.get("ok", False))
    if args.domain == "agent" and args.agent_command == "respond":
        payload = generate_response(
            settings,
            user_id=args.user_id,
            query=args.query,
            session_id=args.session_id,
            force_engine=args.force_engine,
            include_prompt=args.include_prompt,
            acknowledge_rules=args.acknowledge_rules,
            approve_backend_mutation=args.approve_backend_mutation,
            backend_approval_note=args.backend_approval_note or "",
        ).to_dict()
        return _emit_json("agent.respond", payload)
    if args.domain == "agent" and args.agent_command == "session" and args.agent_session_command == "show":
        payload = build_agent_session_payload(settings, args.session_id)
        return _emit_json("agent.session.show", payload)
    if args.domain == "agent" and args.agent_command == "backend" and args.agent_backend_command == "verify":
        payload = build_agent_doctor_payload(settings, env_file=args.env_file)["backend"]
        return _emit_json("agent.backend.verify", payload, ok=payload.get("ok", False))
    if args.domain == "audit" and args.audit_command == "doctor":
        payload = build_audit_doctor_payload(settings, include_snapshot=args.include_snapshot, env_file=args.env_file)
        return _emit_json("audit.doctor", payload, ok=payload.get("ok", False))
    if args.domain == "audit" and args.audit_command == "rules" and args.audit_rules_command == "show":
        payload = build_audit_rules_payload(settings, limit=args.limit, date_text=args.date_text)
        return _emit_json("audit.rules.show", payload)
    if args.domain == "audit" and args.audit_command == "decay" and args.audit_decay_command == "run":
        payload = build_audit_decay_payload(settings, date_text=args.date_text, limit=args.limit, apply=args.apply)
        return _emit_json("audit.decay.run", payload, ok=payload.get("ok", False))
    raise ValueError(f"Unsupported command selection: {args}")


def _build_settings(args: argparse.Namespace):
    return settings_from_sources(
        runtime_root=args.runtime_root,
        operator_profile=_PROFILE_MAP.get(args.profile) if args.profile else None,
        env_file=args.env_file,
    )


def _emit_json(command: str, payload: Any, *, ok: bool | None = None) -> int:
    if isinstance(payload, dict):
        normalized = dict(payload)
    else:
        normalized = {"value": payload}
    normalized["_omm"] = {
        "command": command,
        "ok": bool(ok if ok is not None else normalized.get("ok", True)),
    }
    print(json.dumps(normalized, ensure_ascii=False, indent=2))
    return 0 if normalized["_omm"]["ok"] else 1


def _validate_args(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    if args.domain == "agent" and args.agent_command == "skills" and args.action == "show" and not args.name:
        parser.error("agent skills show requires <name>")
    if args.domain == "agent" and args.agent_command == "mcp" and args.action == "show" and not args.name:
        parser.error("agent mcp show requires <server>")


if __name__ == "__main__":
    raise SystemExit(main())
