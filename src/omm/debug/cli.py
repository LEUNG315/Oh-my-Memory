from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import tempfile
from datetime import date, datetime
from pathlib import Path
from typing import Any, Sequence

from omm.bridge.omx import ingest_omx_turn, sync_from_omx, watch_omx_turns
from omm.host import HostBackendPurpose, HostBackendRequest, HostPolicyViolationError, build_memory_delta_prompt
from omm.runtime import (
    OmmSettings,
    EngineRetrievalMode,
    HostBackendExecutionMode,
    HostBackendMode,
    HostBackendProfile,
    OperatorProfile,
    HostToolPermissionMode,
    HostBackendSandboxMode,
    RuntimeMode,
    build_runtime_paths,
    build_engine_adapter,
    build_governance_reader,
    build_governance_writer,
    build_host_backend,
    clarify_or_plan,
    generate_response,
    materialize_clarification_entry,
    materialize_response_transcript,
    materialize_and_commit_response_transcript,
    normalize_host_memory_delta,
    orchestrate_heartbeat,
    prepare_plan,
    prepare_reasoning_context,
    run_decay,
    settings_from_sources,
)
from omm.memory.runtime_data import (
    build_memory_fact_view,
    build_memory_rule_review_view,
    default_memory_runtime_root,
)
from omm.runtime.agent.session import build_session_recovery_view, read_session_manifest
from omm.runtime.services import (
    build_agent_doctor_payload,
    build_agent_session_payload,
    build_audit_decay_payload,
    build_audit_doctor_payload,
    build_audit_rules_payload,
    build_memory_query_payload,
)


def _build_settings(
    args: argparse.Namespace,
    *,
    require_runtime_root: bool = True,
    override_runtime_root: str | Path | None = None,
) -> OmmSettings:
    return settings_from_sources(
        runtime_root=override_runtime_root if override_runtime_root is not None else args.runtime_root,
        operator_profile=args.operator_profile,
        runtime_mode=args.runtime_mode,
        host_backend_profile=args.host_backend_profile,
        host_backend_mode=args.host_backend_mode,
        host_backend_binary=args.host_backend_binary,
        host_backend_model=args.host_backend_model,
        host_backend_workdir=args.host_backend_workdir,
        host_backend_execution_mode=args.host_backend_execution_mode,
        host_backend_sandbox_mode=args.host_backend_sandbox_mode,
        host_backend_permission_mode=args.host_backend_permission_mode,
        host_backend_allowed_tools=args.host_backend_allowed_tools,
        host_backend_allowed_paths=args.host_backend_allowed_paths,
        host_backend_denied_tools=args.host_backend_denied_tools,
        host_backend_denied_commands=args.host_backend_denied_commands,
        host_backend_path_rules=args.host_backend_path_rules,
        host_backend_allow_dangerous_sandbox=(
            args.host_backend_allow_dangerous_sandbox
            if getattr(args, "host_backend_allow_dangerous_sandbox", None) is not None
            else None
        ),
        host_backend_reasoning_effort=args.host_backend_reasoning_effort,
        host_backend_timeout_seconds=args.host_backend_timeout_seconds,
        max_engine_hits=args.max_engine_hits,
        engine_retrieval_mode=args.engine_retrieval_mode,
        engine_semantic_recall_limit=args.engine_semantic_recall_limit,
        env_file=args.env_file,
        allow_missing_runtime_root=not require_runtime_root and override_runtime_root is None,
    )


def _load_json_value(value: str | None, *, file_value: str | None = None) -> dict[str, Any] | str:
    if file_value:
        return Path(file_value).read_text(encoding="utf-8")
    if value is None:
        raise ValueError("proposal JSON input is required")
    return value


def _add_acknowledge_rules_flag(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--acknowledge-rules",
        action="store_true",
        help="Explicitly acknowledge matched acknowledgement-mode active rules for this command",
    )


def _add_backend_approval_flags(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--approve-backend-mutation",
        action="store_true",
        help="Allow mutating backend activity for this request when host backend permission mode is default",
    )
    parser.add_argument(
        "--backend-approval-note",
        default=None,
        help="Optional operator note recorded with the one-request backend mutation approval",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="omm-debug", description="Compatibility-only CLI shim for the new `omm` command surface")
    parser.add_argument(
        "--runtime-root",
        default=None,
        help="Path to the oh-my-memory runtime root that stores governance files and local engine data",
    )
    parser.add_argument("--env-file", default=None, help="Optional env file with OMM_* settings")
    parser.add_argument(
        "--runtime-mode",
        default=None,
        choices=[mode.value for mode in RuntimeMode],
    )
    parser.add_argument(
        "--operator-profile",
        default=None,
        choices=[mode.value for mode in OperatorProfile],
        help="Optional named profile that bundles runtime, retrieval, backend, and audit posture defaults",
    )
    parser.add_argument(
        "--host-backend-profile",
        default=None,
        choices=[mode.value for mode in HostBackendProfile],
        help="Optional preset for common host-backend configurations",
    )
    parser.add_argument(
        "--host-backend-mode",
        default=None,
        choices=[mode.value for mode in HostBackendMode],
    )
    parser.add_argument("--host-backend-binary", default=None, help="Host backend binary")
    parser.add_argument("--host-backend-model", default=None, help="Optional host backend model name")
    parser.add_argument("--host-backend-workdir", default=None, help="Optional host backend working directory")
    parser.add_argument(
        "--host-backend-execution-mode",
        default=None,
        choices=[mode.value for mode in HostBackendExecutionMode],
        help="Whether the host backend stays text-only or may use Codex tools",
    )
    parser.add_argument(
        "--host-backend-sandbox-mode",
        default=None,
        choices=[mode.value for mode in HostBackendSandboxMode],
        help="Sandbox mode passed to the host backend",
    )
    parser.add_argument(
        "--host-backend-permission-mode",
        default=None,
        choices=[mode.value for mode in HostToolPermissionMode],
        help="Permission mode layered on top of tool policy enforcement",
    )
    parser.add_argument(
        "--host-backend-allowed-tool",
        action="append",
        dest="host_backend_allowed_tools",
        default=None,
        help="Repeatable tool allowlist entry for tool-capable host backends",
    )
    parser.add_argument(
        "--host-backend-allowed-path",
        action="append",
        dest="host_backend_allowed_paths",
        default=None,
        help="Repeatable path allowlist entry for tool-capable host backends",
    )
    parser.add_argument(
        "--host-backend-denied-tool",
        action="append",
        dest="host_backend_denied_tools",
        default=None,
        help="Repeatable tool denylist entry for host policy constraints",
    )
    parser.add_argument(
        "--host-backend-denied-command",
        action="append",
        dest="host_backend_denied_commands",
        default=None,
        help="Repeatable shell-glob deny pattern for backend command execution audit/prompt constraints",
    )
    parser.add_argument(
        "--host-backend-path-rule",
        action="append",
        dest="host_backend_path_rules",
        default=None,
        help="Repeatable path rule in allow:GLOB or deny:GLOB form",
    )
    parser.add_argument(
        "--host-backend-allow-dangerous-sandbox",
        action="store_true",
        default=None,
        help="Explicitly allow danger-full-access sandbox mode for the host backend",
    )
    parser.add_argument(
        "--host-backend-reasoning-effort",
        default=None,
        help="Host backend reasoning effort",
    )
    parser.add_argument(
        "--host-backend-timeout-seconds",
        default=None,
        type=int,
        help="Host backend timeout in seconds",
    )
    parser.add_argument(
        "--max-engine-hits",
        default=None,
        type=int,
        help="Optional override for max engine hits",
    )
    parser.add_argument(
        "--engine-retrieval-mode",
        default=None,
        choices=[mode.value for mode in EngineRetrievalMode],
        help="Engine retrieval mode: lexical or hybrid candidate recall",
    )
    parser.add_argument(
        "--engine-semantic-recall-limit",
        default=None,
        type=int,
        help="Maximum number of semantic-recall candidates considered in hybrid mode",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("show-settings", help="Show resolved runtime settings after env/default resolution")

    doctor = subparsers.add_parser("doctor", help="Report governance/runtime readiness and optional engine health")
    doctor.add_argument("--include-snapshot", action="store_true")

    subparsers.add_parser(
        "verify-host-backend",
        help="Run bounded host-backend readiness probes for the currently selected host-backend profile/configuration",
    )

    show_rules = subparsers.add_parser(
        "show-rules",
        help="Inspect bounded rule-review state, including candidates, conflicts, and effective active rules",
    )
    show_rules.add_argument("--limit", type=int, default=5)
    show_rules.add_argument("--date-text", default=None)

    show_session_manifest = subparsers.add_parser(
        "show-session-manifest",
        help="Inspect compact per-session recovery state materialized under transcripts/sessions/",
    )
    show_session_manifest.add_argument("--session-id", required=True)

    extract_environment_facts = subparsers.add_parser(
        "extract-environment-facts",
        help="Extract a whitelist of validated environment facts and optionally promote them into governed fact records",
    )
    extract_environment_facts.add_argument("--date-text", default=None)
    extract_environment_facts.add_argument(
        "--commit",
        action="store_true",
        help="Persist the extracted environment facts under knowledge/facts/",
    )

    prepare_context = subparsers.add_parser("prepare-context", help="Prepare bounded reasoning context")
    prepare_context.add_argument("--user-id", required=True)
    prepare_context.add_argument("--query")
    prepare_context.add_argument("--session-id")
    prepare_context.add_argument("--include-engine", action="store_true")
    _add_acknowledge_rules_flag(prepare_context)

    query_memory = subparsers.add_parser(
        "query-memory",
        help="Query the bounded memory surface and return a retrieval-focused summary instead of the full reasoning context",
    )
    query_memory.add_argument("--user-id", required=True)
    query_memory.add_argument("--query", required=True)
    query_memory.add_argument("--session-id")
    query_memory.add_argument("--force-engine", action="store_true")
    _add_acknowledge_rules_flag(query_memory)

    prepare_plan_cmd = subparsers.add_parser("prepare-plan", help="Prepare a minimal deterministic task plan")
    prepare_plan_cmd.add_argument("--user-id", required=True)
    prepare_plan_cmd.add_argument("--query", required=True)
    prepare_plan_cmd.add_argument("--session-id")
    prepare_plan_cmd.add_argument("--plan-id")
    prepare_plan_cmd.add_argument("--title")
    prepare_plan_cmd.add_argument("--goal")
    prepare_plan_cmd.add_argument("--work-unit-id")
    prepare_plan_cmd.add_argument("--work-unit-title")
    _add_acknowledge_rules_flag(prepare_plan_cmd)

    clarify_or_plan_cmd = subparsers.add_parser(
        "clarify-or-plan",
        help="Decide whether a request is clear enough for execution or should be concretized first",
    )
    clarify_or_plan_cmd.add_argument("--user-id", required=True)
    clarify_or_plan_cmd.add_argument("--query", required=True)
    clarify_or_plan_cmd.add_argument("--session-id")
    _add_acknowledge_rules_flag(clarify_or_plan_cmd)

    materialize_clarification_cmd = subparsers.add_parser(
        "materialize-clarification",
        help="Turn a clarification result into a persisted clarification-entry payload",
    )
    materialize_clarification_cmd.add_argument("--user-id", required=True)
    materialize_clarification_cmd.add_argument("--query", required=True)
    materialize_clarification_cmd.add_argument("--session-id")
    materialize_clarification_cmd.add_argument("--entry-id")
    materialize_clarification_cmd.add_argument("--selected-option-id")
    _add_acknowledge_rules_flag(materialize_clarification_cmd)

    materialize_response_transcript_cmd = subparsers.add_parser(
        "materialize-response-transcript",
        help="Generate a response and materialize a transcript entry with bounded response audit metadata",
    )
    materialize_response_transcript_cmd.add_argument("--user-id", required=True)
    materialize_response_transcript_cmd.add_argument("--query", required=True)
    materialize_response_transcript_cmd.add_argument("--session-id")
    materialize_response_transcript_cmd.add_argument("--turn-id", required=True)
    materialize_response_transcript_cmd.add_argument("--user-message")
    materialize_response_transcript_cmd.add_argument("--plan-id")
    materialize_response_transcript_cmd.add_argument("--work-unit-id")
    materialize_response_transcript_cmd.add_argument(
        "--commit",
        action="store_true",
        help="Append the materialized transcript entry into transcripts/ immediately",
    )
    materialize_response_transcript_cmd.add_argument("--request-id")
    materialize_response_transcript_cmd.add_argument("--date-text")
    materialize_response_transcript_cmd.add_argument("--time-text")
    materialize_response_transcript_cmd.add_argument("--force-engine", action="store_true")
    materialize_response_transcript_cmd.add_argument("--include-prompt", action="store_true")
    _add_acknowledge_rules_flag(materialize_response_transcript_cmd)
    _add_backend_approval_flags(materialize_response_transcript_cmd)

    build_prompt = subparsers.add_parser("build-prompt", help="Prepare context and print the memory-delta prompt")
    build_prompt.add_argument("--request-id", required=True)
    build_prompt.add_argument("--user-id", required=True)
    build_prompt.add_argument("--session-id", required=True)
    build_prompt.add_argument("--user-message", required=True)
    build_prompt.add_argument("--assistant-message", required=True)
    build_prompt.add_argument("--force-engine", action="store_true")

    normalize_delta = subparsers.add_parser("normalize-delta", help="Normalize host output into MemoryDelta")
    normalize_delta.add_argument("--request-id", required=True)
    normalize_delta.add_argument("--user-id", required=True)
    normalize_delta.add_argument("--session-id", required=True)
    normalize_delta.add_argument("--user-message", default="")
    normalize_delta.add_argument("--assistant-message", default="")
    normalize_delta.add_argument("--fallback-store-turn", action="store_true")
    normalize_delta.add_argument("--proposal-json")
    normalize_delta.add_argument("--proposal-file")

    run_heartbeat = subparsers.add_parser("run-heartbeat", help="Run full orchestrated heartbeat with a provided proposal")
    run_heartbeat.add_argument("--request-id", required=True)
    run_heartbeat.add_argument("--user-id", required=True)
    run_heartbeat.add_argument("--session-id", required=True)
    run_heartbeat.add_argument("--user-message", required=True)
    run_heartbeat.add_argument("--assistant-message", required=True)
    run_heartbeat.add_argument("--date-text", required=True)
    run_heartbeat.add_argument("--time-text", required=True)
    run_heartbeat.add_argument("--force-engine", action="store_true")
    run_heartbeat.add_argument("--fallback-store-turn", action="store_true")
    run_heartbeat.add_argument("--proposal-json")
    run_heartbeat.add_argument("--proposal-file")

    ingest_omx_turn_cmd = subparsers.add_parser(
        "ingest-omx-turn",
        help="Normalize one OMX/Codex turn and write it into governed daily memory and user logs",
    )
    ingest_omx_turn_cmd.add_argument("--session-id", required=True)
    ingest_omx_turn_cmd.add_argument("--turn-id", required=True)
    ingest_omx_turn_cmd.add_argument("--user-message", required=True)
    ingest_omx_turn_cmd.add_argument("--assistant-message", required=True)
    ingest_omx_turn_cmd.add_argument("--date-text", default=None)
    ingest_omx_turn_cmd.add_argument("--time-text", default=None)
    ingest_omx_turn_cmd.add_argument("--project-path", default="")
    ingest_omx_turn_cmd.add_argument("--source-path", default="")
    ingest_omx_turn_cmd.add_argument("--timezone", default="UTC")
    ingest_omx_turn_cmd.add_argument("--timestamp", default="")
    ingest_omx_turn_cmd.add_argument("--user-id", default="default")
    ingest_omx_turn_cmd.add_argument("--cursor-file", default=None)

    sync_from_omx_cmd = subparsers.add_parser(
        "sync-from-omx",
        help="Scan Codex session artifacts, ingest unseen turns, and update the OMM sync cursor",
    )
    sync_from_omx_cmd.add_argument("--sessions-root", default=None)
    sync_from_omx_cmd.add_argument("--cursor-file", default=None)
    sync_from_omx_cmd.add_argument("--limit", type=int, default=None)
    sync_from_omx_cmd.add_argument("--once", action="store_true", help="Compatibility flag; sync-from-omx always runs once")
    sync_from_omx_cmd.add_argument("--since", default=None)
    sync_from_omx_cmd.add_argument("--user-id", default="default")

    watch_omx_turns_cmd = subparsers.add_parser(
        "watch-omx-turns",
        help="Continuously poll Codex session artifacts and auto-ingest new completed turns",
    )
    watch_omx_turns_cmd.add_argument("--interval-seconds", type=float, default=3.0)
    watch_omx_turns_cmd.add_argument("--sessions-root", default=None)
    watch_omx_turns_cmd.add_argument("--cursor-file", default=None)
    watch_omx_turns_cmd.add_argument("--since", default=None)
    watch_omx_turns_cmd.add_argument("--limit", type=int, default=None)
    watch_omx_turns_cmd.add_argument("--user-id", default="default")
    watch_omx_turns_cmd.add_argument("--max-iterations", type=int, default=None)

    run_decay_cmd = subparsers.add_parser(
        "run-decay",
        help="Review or archive aged daily-memory files; archived files no longer participate in normal reads",
    )
    run_decay_cmd.add_argument("--date-text", required=True)
    run_decay_cmd.add_argument("--limit", type=int, default=20)
    run_decay_cmd.add_argument(
        "--apply",
        action="store_true",
        help="Archive eligible daily-memory files instead of returning review output only",
    )

    generate_response_cmd = subparsers.add_parser(
        "generate-response",
        help="Generate a memory-aware response using the built-in backend or fallback path",
    )
    generate_response_cmd.add_argument("--user-id", required=True)
    generate_response_cmd.add_argument("--query", required=True)
    generate_response_cmd.add_argument("--session-id")
    generate_response_cmd.add_argument("--force-engine", action="store_true")
    generate_response_cmd.add_argument("--include-prompt", action="store_true")
    _add_acknowledge_rules_flag(generate_response_cmd)
    _add_backend_approval_flags(generate_response_cmd)

    run_smoke = subparsers.add_parser(
        "run-smoke",
        help="Run a temporary local smoke flow against a generated oh-my-memory runtime root",
    )
    run_smoke.add_argument("--keep-temp-root", action="store_true")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "show-settings":
        settings = _build_settings(args)
        payload = settings.to_dict()
        payload["env_file"] = args.env_file
        payload["operator_profile_summary"] = settings.describe_operator_profile()
        payload["host_backend_policy"] = _build_host_backend_policy_summary(settings)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    if args.command == "run-smoke":
        result = _run_smoke(args)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    settings = _build_settings(args)

    if args.command == "doctor":
        report = build_audit_doctor_payload(settings, include_snapshot=args.include_snapshot, env_file=args.env_file)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report.get("ok", False) else 1

    if args.command == "verify-host-backend":
        payload = build_agent_doctor_payload(settings, env_file=args.env_file)["backend"]
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0 if payload.get("ok", False) else 1

    if args.command == "show-rules":
        payload = build_audit_rules_payload(settings, limit=args.limit, date_text=args.date_text)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    if args.command == "show-session-manifest":
        payload = build_agent_session_payload(settings, args.session_id)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    if args.command == "extract-environment-facts":
        payload = _run_extract_environment_facts(
            settings,
            date_text=args.date_text,
            commit=args.commit,
        )
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    if args.command == "run-decay":
        payload = build_audit_decay_payload(
            settings,
            date_text=args.date_text,
            apply=args.apply,
            limit=args.limit,
        )
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0 if payload.get("ok", False) else 1

    if args.command == "prepare-context":
        result = prepare_reasoning_context(
            settings,
            user_id=args.user_id,
            query=args.query,
            session_id=args.session_id,
            include_engine=args.include_engine if args.include_engine else None,
            acknowledge_rules=args.acknowledge_rules,
        )
        print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
        return 0

    if args.command == "query-memory":
        payload = build_memory_query_payload(
            settings,
            user_id=args.user_id,
            query=args.query,
            session_id=args.session_id,
            force_engine=args.force_engine,
        )
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    if args.command == "prepare-plan":
        result = prepare_plan(
            settings,
            user_id=args.user_id,
            query=args.query,
            session_id=args.session_id,
            plan_id=args.plan_id,
            title=args.title,
            goal=args.goal,
            work_unit_id=args.work_unit_id,
            work_unit_title=args.work_unit_title,
            acknowledge_rules=args.acknowledge_rules,
        )
        print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
        return 0

    if args.command == "clarify-or-plan":
        result = clarify_or_plan(
            settings,
            user_id=args.user_id,
            query=args.query,
            session_id=args.session_id,
            acknowledge_rules=args.acknowledge_rules,
        )
        print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
        return 0

    if args.command == "materialize-clarification":
        result = materialize_clarification_entry(
            settings,
            user_id=args.user_id,
            query=args.query,
            session_id=args.session_id,
            entry_id=args.entry_id,
            selected_option_id=args.selected_option_id,
            acknowledge_rules=args.acknowledge_rules,
        )
        print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
        return 0

    if args.command == "materialize-response-transcript":
        committed = False
        transcript_path: str | None = None
        payload: dict[str, Any]
        if args.commit:
            now = datetime.now()
            date_text = args.date_text or now.strftime("%Y-%m-%d")
            time_text = args.time_text or now.strftime("%H:%M")
            response_result, transcript_entry, session_manifest, committed_path, committed_manifest_path = materialize_and_commit_response_transcript(
                settings,
                turn_id=args.turn_id,
                user_id=args.user_id,
                query=args.query,
                request_id=args.request_id,
                session_id=args.session_id,
                date_text=date_text,
                time_text=time_text,
                force_engine=args.force_engine,
                include_prompt=args.include_prompt,
                user_message=args.user_message,
                plan_id=args.plan_id or "",
                work_unit_id=args.work_unit_id or "",
                acknowledge_rules=args.acknowledge_rules,
                approve_backend_mutation=args.approve_backend_mutation,
                backend_approval_note=args.backend_approval_note or "",
            )
            committed = True
            transcript_path = str(committed_path)
            payload = {
                "response_result": response_result.to_dict(),
                "transcript_entry": transcript_entry.to_dict(),
                "session_manifest": session_manifest.to_dict() if session_manifest is not None else None,
                "transcript_committed": committed,
                "transcript_path": transcript_path,
                "session_manifest_path": str(committed_manifest_path) if committed_manifest_path is not None else None,
                "request_id": args.request_id or args.turn_id,
                "date_text": date_text,
                "time_text": time_text,
            }
        else:
            response_result, transcript_entry, session_manifest = materialize_response_transcript(
                settings,
                turn_id=args.turn_id,
                user_id=args.user_id,
                query=args.query,
                session_id=args.session_id,
                force_engine=args.force_engine,
                include_prompt=args.include_prompt,
                user_message=args.user_message,
                plan_id=args.plan_id or "",
                work_unit_id=args.work_unit_id or "",
                acknowledge_rules=args.acknowledge_rules,
                approve_backend_mutation=args.approve_backend_mutation,
                backend_approval_note=args.backend_approval_note or "",
            )
            payload = {
                "response_result": response_result.to_dict(),
                "transcript_entry": transcript_entry.to_dict(),
                "session_manifest": session_manifest.to_dict() if session_manifest is not None else None,
                "transcript_committed": committed,
                "transcript_path": transcript_path,
                "session_manifest_path": None,
            }
        print(
            json.dumps(
                payload,
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    if args.command == "build-prompt":
        context = prepare_reasoning_context(
            settings,
            user_id=args.user_id,
            query=args.user_message,
            session_id=args.session_id,
            include_engine=True if args.force_engine else None,
        )
        prompt = build_memory_delta_prompt(
            context,
            request_id=args.request_id,
            session_id=args.session_id,
            user_id=args.user_id,
            user_message=args.user_message,
            assistant_message=args.assistant_message,
        )
        print(prompt)
        return 0

    if args.command == "normalize-delta":
        proposal = _load_json_value(args.proposal_json, file_value=args.proposal_file)
        delta = normalize_host_memory_delta(
            proposal,
            request_id=args.request_id,
            session_id=args.session_id,
            user_id=args.user_id,
            user_message=args.user_message,
            assistant_message=args.assistant_message,
            fallback_store_turn=args.fallback_store_turn,
        )
        print(json.dumps(delta.to_dict(), ensure_ascii=False, indent=2))
        return 0

    if args.command == "run-heartbeat":
        proposal = _load_json_value(args.proposal_json, file_value=args.proposal_file)

        def proposal_provider(prompt: str, context: Any, decision: Any) -> str:
            return proposal

        result = orchestrate_heartbeat(
            settings,
            request_id=args.request_id,
            user_id=args.user_id,
            session_id=args.session_id,
            user_message=args.user_message,
            assistant_message=args.assistant_message,
            proposal_provider=proposal_provider,
            date_text=args.date_text,
            time_text=args.time_text,
            force_engine=args.force_engine,
            fallback_store_turn=args.fallback_store_turn,
        )
        print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
        return 0

    if args.command == "ingest-omx-turn":
        payload = ingest_omx_turn(
            settings,
            session_id=args.session_id,
            turn_id=args.turn_id,
            user_message=args.user_message,
            assistant_message=args.assistant_message,
            date_text=args.date_text,
            time_text=args.time_text,
            project_path=args.project_path,
            source_path=args.source_path,
            timezone=args.timezone,
            timestamp=args.timestamp,
            user_id=args.user_id,
            cursor_file=args.cursor_file,
        )
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0 if payload["ok"] else 1

    if args.command == "sync-from-omx":
        payload = sync_from_omx(
            settings,
            sessions_root=args.sessions_root,
            cursor_file=args.cursor_file,
            limit=args.limit,
            since=args.since,
            user_id=args.user_id,
        )
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0 if payload["ok"] else 1

    if args.command == "watch-omx-turns":
        payload = watch_omx_turns(
            settings,
            interval_seconds=args.interval_seconds,
            sessions_root=args.sessions_root,
            cursor_file=args.cursor_file,
            since=args.since,
            limit=args.limit,
            user_id=args.user_id,
            max_iterations=args.max_iterations,
        )
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0 if payload["ok"] else 1

    if args.command == "generate-response":
        result = generate_response(
            settings,
            user_id=args.user_id,
            query=args.query,
            session_id=args.session_id,
            force_engine=args.force_engine,
            include_prompt=args.include_prompt,
            acknowledge_rules=args.acknowledge_rules,
            approve_backend_mutation=args.approve_backend_mutation,
            backend_approval_note=args.backend_approval_note or "",
        )
        print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
        return 0

    parser.error(f"Unknown command: {args.command}")
    return 2


def _run_doctor(settings: OmmSettings, *, include_snapshot: bool, env_file: str | None) -> dict[str, Any]:
    paths = build_runtime_paths(settings)
    reader = build_governance_reader(settings)
    required_files = {
        "SOUL.md": paths.soul_path.exists(),
        "USER.md": paths.user_path.exists(),
        "STATE.json": paths.state_path.exists(),
        "MEMORY.md": paths.memory_path.exists(),
        "TOOLS.md": paths.tools_path.exists(),
        "HEARTBEAT.md": paths.heartbeat_path.exists(),
        "skills/INDEX.md": paths.skills_index_path.exists(),
    }
    optional_layers = {
        "tools/": paths.root.joinpath("tools").exists(),
        "memory/": paths.memory_dir.exists(),
        "user_logs/": paths.user_logs_dir.exists(),
        "planning/": paths.planning_dir.exists(),
        "transcripts/": paths.transcripts_dir.exists(),
        "clarifications/": paths.clarifications_dir.exists(),
        "knowledge/": paths.knowledge_dir.exists(),
        "weekly/": paths.weekly_dir.exists(),
        "projects/": paths.projects_dir.exists(),
        "engine/": paths.root.joinpath("engine").exists(),
    }
    engine_report: dict[str, Any] = {"ok": True, "provider": "disabled"}
    if settings.enable_engine:
        adapter = build_engine_adapter(settings)
        if adapter is None:
            engine_report = {"ok": False, "provider": "missing", "error": "engine is enabled but no adapter was built"}
        else:
            try:
                engine_report = adapter.doctor().to_dict()
            except Exception as exc:
                engine_report = {"ok": False, "provider": "error", "error": str(exc)}
    host_backend = build_host_backend(settings)
    payload: dict[str, Any] = {
        "settings": settings.to_dict(),
        "env_file": env_file,
        "operator_profile_summary": settings.describe_operator_profile(),
        "runtime_root_exists": settings.runtime_root.exists(),
        "required_governance_files": required_files,
        "optional_governance_layers": optional_layers,
        "engine": engine_report,
        "host_backend": {
            "configured": host_backend is not None,
            "name": getattr(host_backend, "name", "none"),
            "capabilities": host_backend.describe_capabilities().to_dict() if host_backend is not None else None,
            "policy": _build_host_backend_policy_summary(settings),
        },
        "rule_review_summary": _build_rule_review_payload(settings, limit=3)["summary"],
        "governance_ok": all(required_files.values()),
    }
    if include_snapshot:
        payload["governance_snapshot"] = reader.build_snapshot().to_dict()
    return payload


def _build_host_backend_policy_summary(settings: OmmSettings) -> dict[str, Any]:
    tool_policy_enforcement = "not_applicable"
    if settings.host_backend_mode == HostBackendMode.CODEX_EXEC and settings.host_backend_execution_mode == HostBackendExecutionMode.TOOL_CAPABLE:
        tool_policy_enforcement = "runtime_mediated_with_hard_config_gates"
    elif settings.host_backend_execution_mode == HostBackendExecutionMode.TOOL_CAPABLE:
        tool_policy_enforcement = "hard_config_gates"
    return {
        "operator_profile": settings.operator_profile.value,
        "profile": settings.host_backend_profile.value,
        "validation": "hard_gated_settings",
        "tool_policy_enforcement": tool_policy_enforcement,
        "constraint_surface": "builtin_static_policy",
        "permission_mode": settings.host_backend_permission_mode.value,
        "audit_posture": settings.describe_operator_profile()["effective"]["audit_posture"],
        "denied_tool_count": len(settings.host_backend_denied_tools),
        "denied_command_count": len(settings.host_backend_denied_commands),
        "path_rule_count": len(settings.host_backend_path_rules),
        "dangerous_sandbox_allowed": settings.host_backend_allow_dangerous_sandbox,
    }


def _run_verify_host_backend(settings: OmmSettings, *, env_file: str | None) -> dict[str, Any]:
    host_backend = build_host_backend(settings)
    checks: list[dict[str, Any]] = []
    payload: dict[str, Any] = {
        "ok": False,
        "env_file": env_file,
        "settings": settings.to_dict(),
        "operator_profile_summary": settings.describe_operator_profile(),
        "host_backend": {
            "configured": host_backend is not None,
            "name": getattr(host_backend, "name", "none"),
            "capabilities": host_backend.describe_capabilities().to_dict() if host_backend is not None else None,
            "policy": _build_host_backend_policy_summary(settings),
        },
        "checks": checks,
    }
    if host_backend is None:
        checks.append(
            {
                "name": "backend_configured",
                "ok": False,
                "details": "No host backend was built for the current runtime/profile settings.",
            }
        )
        return payload

    checks.append({"name": "backend_configured", "ok": True, "details": f"Built backend: {host_backend.name}."})

    if settings.host_backend_mode == HostBackendMode.CODEX_EXEC:
        binary_path = shutil.which(settings.host_backend_binary)
        if binary_path is None and Path(settings.host_backend_binary).expanduser().exists():
            binary_path = str(Path(settings.host_backend_binary).expanduser())
        checks.append(
            {
                "name": "binary_available",
                "ok": bool(binary_path),
                "details": binary_path or f"Unable to resolve host backend binary: {settings.host_backend_binary}",
            }
        )
        if not binary_path:
            return payload
        codex_preflight_checks = _build_codex_exec_preflight_checks(settings)
        checks.extend(codex_preflight_checks)
        if not all(bool(check.get("ok")) for check in codex_preflight_checks):
            return payload

    try:
        text_probe = host_backend.run(
            HostBackendRequest(
                prompt=(
                    "Reply with exactly HOST_BACKEND_OK and nothing else."
                    if settings.host_backend_mode == HostBackendMode.CODEX_EXEC
                    else "Provide any short non-empty readiness reply."
                ),
                purpose=HostBackendPurpose.RESPONSE,
                metadata={"query": "host backend verification probe"},
            )
        )
        text_probe_ok = (
            "HOST_BACKEND_OK" in text_probe.output_text
            if settings.host_backend_mode == HostBackendMode.CODEX_EXEC
            else bool(text_probe.output_text.strip())
        )
        checks.append(
            {
                "name": "text_response_probe",
                "ok": text_probe_ok,
                "details": text_probe.output_text,
            }
        )
    except Exception as exc:
        checks.append(
            {
                "name": "text_response_probe",
                "ok": False,
                "details": _classify_host_backend_probe_failure(exc, settings),
            }
        )
        return payload

    if settings.host_backend_execution_mode == HostBackendExecutionMode.TOOL_CAPABLE:
        try:
            tool_probe = host_backend.run(
                HostBackendRequest(
                    prompt=(
                        "Run pwd exactly once using the available tool path, then reply with exactly HOST_BACKEND_TOOL_OK."
                        if settings.host_backend_mode == HostBackendMode.CODEX_EXEC
                        else "Provide any short non-empty tool-capable readiness reply."
                    ),
                    purpose=HostBackendPurpose.RESPONSE,
                    metadata={"query": "host backend tool verification probe"},
                )
            )
            tool_probe_ok = (
                "HOST_BACKEND_TOOL_OK" in tool_probe.output_text
                and any(getattr(item, "item_type", "") == "command_execution" for item in tool_probe.activity)
                if settings.host_backend_mode == HostBackendMode.CODEX_EXEC
                else bool(tool_probe.output_text.strip())
            )
            checks.append(
                {
                    "name": "tool_probe",
                    "ok": tool_probe_ok,
                    "details": {
                        "response": tool_probe.output_text,
                        "activity_count": len(tool_probe.activity),
                    },
                }
            )
        except Exception as exc:
            checks.append(
                {
                    "name": "tool_probe",
                    "ok": False,
                    "details": _classify_host_backend_probe_failure(exc, settings),
                }
            )

    payload["ok"] = all(bool(check.get("ok")) for check in checks)
    return payload


def _build_codex_exec_preflight_checks(settings: OmmSettings) -> list[dict[str, Any]]:
    checks = [
        _check_path_access(
            "codex_home_writable",
            _resolve_codex_state_root(),
            require_write=True,
            label="Codex state root",
        )
    ]
    if settings.host_backend_workdir is not None:
        checks.append(
            _check_path_access(
                "host_backend_workdir_access",
                settings.host_backend_workdir,
                require_write=settings.host_backend_execution_mode == HostBackendExecutionMode.TOOL_CAPABLE,
                label="Host backend workdir",
            )
        )
    return checks


def _resolve_codex_state_root() -> Path:
    configured = os.environ.get("CODEX_HOME")
    if configured:
        return Path(configured).expanduser()
    return Path.home() / ".codex"


def _check_path_access(
    name: str,
    path: str | Path,
    *,
    require_write: bool,
    label: str,
) -> dict[str, Any]:
    target = Path(path).expanduser()
    requirement = "writable" if require_write else "readable"
    access_mode = os.X_OK | (os.W_OK if require_write else os.R_OK)
    details: dict[str, Any] = {
        "path": str(target),
        "requirement": requirement,
    }
    if target.exists():
        if not target.is_dir():
            details["message"] = f"{label} exists but is not a directory."
            return {"name": name, "ok": False, "details": details}
        ok = os.access(target, access_mode)
        details["message"] = (
            f"{label} is {requirement}."
            if ok
            else f"{label} exists but is not {requirement} in the current environment."
        )
        return {"name": name, "ok": ok, "details": details}

    parent = target.parent
    while not parent.exists() and parent != parent.parent:
        parent = parent.parent
    details["checked_parent"] = str(parent)
    if not parent.exists():
        details["message"] = f"Neither {label} nor any parent directory exists."
        return {"name": name, "ok": False, "details": details}
    if not parent.is_dir():
        details["message"] = f"Nearest existing parent for {label} is not a directory."
        return {"name": name, "ok": False, "details": details}
    ok = os.access(parent, access_mode)
    details["message"] = (
        f"{label} does not exist yet, but {parent} is {requirement} so it can be created."
        if ok
        else f"{label} does not exist and {parent} is not {requirement} in the current environment."
    )
    return {"name": name, "ok": ok, "details": details}


def _classify_host_backend_probe_failure(exc: Exception, settings: OmmSettings) -> dict[str, Any]:
    message = str(exc).strip()
    details: dict[str, Any] = {
        "kind": "probe_failed",
        "raw_message": message,
    }
    if isinstance(exc, HostPolicyViolationError):
        details.update(
            {
                "kind": "tool_policy_violation",
                "violations": [item.to_dict() for item in exc.policy_violations],
                "activity_count": len(exc.activity),
            }
        )
        return details
    if settings.host_backend_mode != HostBackendMode.CODEX_EXEC:
        return details
    lowered = message.lower()
    if "read-only file system" in lowered and (
        "failed to create session" in lowered or "thread/start" in lowered
    ):
        codex_root = _resolve_codex_state_root()
        details.update(
            {
                "kind": "codex_state_root_not_writable",
                "path": str(codex_root),
                "diagnosis": (
                    "Codex could not create a local session because its state root is not writable "
                    "in the current environment."
                ),
                "suggested_fix": (
                    f"Run `verify-host-backend` in a shell where {codex_root} is writable, "
                    "or set `CODEX_HOME` to a writable directory before invoking `omm-debug`."
                ),
            }
        )
        return details
    if "timed out" in lowered:
        details.update(
            {
                "kind": "probe_timeout",
                "diagnosis": "The backend did not finish the readiness probe before the configured timeout.",
                "suggested_fix": "Raise `OMM_HOST_BACKEND_TIMEOUT_SECONDS` or retry under a less loaded environment.",
            }
        )
    return details


def _run_extract_environment_facts(
    settings: OmmSettings,
    *,
    date_text: str | None,
    commit: bool,
) -> dict[str, Any]:
    resolved_date = _resolve_environment_fact_date(date_text)
    reader = build_governance_reader(settings)
    fact_records = reader.read_fact_records()
    extracted: list[Any] = []
    skipped: list[dict[str, Any]] = []

    runtime_root = settings.runtime_root.expanduser()
    if runtime_root.exists() and runtime_root.is_dir():
        extracted.append(
            _build_environment_fact_record(
                existing_records=fact_records,
                category="runtime_root",
                value=str(runtime_root),
                statement=f"The active oh-my-memory runtime root is {runtime_root}.",
                summary="Active oh-my-memory runtime root.",
                details=(
                    f"Resolved from the current operator/runtime settings with runtime_mode={settings.runtime_mode.value} "
                    f"and operator_profile={settings.operator_profile.value}."
                ),
                evidence=["The runtime root directory exists in the current environment."],
                source_refs=["show-settings"],
                valid_from=resolved_date,
            )
        )
    else:
        skipped.append(
            {
                "category": "runtime_root",
                "reason": "runtime_root_missing",
                "details": f"Runtime root does not exist as a directory: {runtime_root}",
            }
        )

    operator_profile_summary = settings.describe_operator_profile()
    operator_effective = operator_profile_summary["effective"]
    extracted.append(
        _build_environment_fact_record(
            existing_records=fact_records,
            category="operator_posture",
            value=json.dumps(operator_effective, ensure_ascii=False, sort_keys=True),
            statement=(
                "The current operator posture is "
                f"{settings.operator_profile.value} with runtime_mode={settings.runtime_mode.value}, "
                f"engine_retrieval_mode={settings.engine_retrieval_mode.value}, "
                f"host_backend_profile={settings.host_backend_profile.value}, and "
                f"audit_posture={operator_effective['audit_posture']}."
            ),
            summary="Active operator/runtime posture.",
            details=(
                f"Effective host_backend_permission_mode={settings.host_backend_permission_mode.value}; "
                f"max_engine_hits={settings.max_engine_hits}; "
                f"engine_semantic_recall_limit={settings.engine_semantic_recall_limit}."
            ),
            evidence=["The posture was resolved from the current CLI/env settings."],
            source_refs=["show-settings", "operator-profile"],
            valid_from=resolved_date,
        )
    )

    if settings.host_backend_mode == HostBackendMode.NONE:
        skipped.append(
            {
                "category": "host_backend",
                "reason": "host_backend_disabled",
                "details": "No host backend is configured in the current settings.",
            }
        )
    else:
        binary_path = shutil.which(settings.host_backend_binary)
        if binary_path is None:
            candidate = Path(settings.host_backend_binary).expanduser()
            if candidate.exists():
                binary_path = str(candidate)
        if binary_path:
            extracted.append(
                _build_environment_fact_record(
                    existing_records=fact_records,
                    category="host_backend_binary",
                    value=f"{settings.host_backend_mode.value}:{binary_path}",
                    statement=(
                        f"The validated host backend binary for {settings.host_backend_mode.value} is {binary_path}."
                    ),
                    summary="Validated host backend binary.",
                    details=(
                        f"execution_mode={settings.host_backend_execution_mode.value}; "
                        f"sandbox_mode={settings.host_backend_sandbox_mode.value}; "
                        f"model={settings.host_backend_model or 'default'}."
                    ),
                    evidence=["The configured backend binary resolved in the current environment."],
                    source_refs=["show-settings", "verify-host-backend"],
                    valid_from=resolved_date,
                )
            )
        else:
            skipped.append(
                {
                    "category": "host_backend_binary",
                    "reason": "binary_unresolved",
                    "details": f"Unable to resolve host backend binary: {settings.host_backend_binary}",
                }
            )

        if settings.host_backend_mode == HostBackendMode.CODEX_EXEC:
            codex_root = _resolve_codex_state_root()
            codex_check = _check_path_access(
                "codex_home_writable",
                codex_root,
                require_write=True,
                label="Codex state root",
            )
            if bool(codex_check.get("ok")):
                message = codex_check.get("details", {}).get("message", "Codex state root is writable.")
                extracted.append(
                    _build_environment_fact_record(
                        existing_records=fact_records,
                        category="codex_state_root",
                        value=str(codex_root),
                        statement=(
                            f"The codex_exec backend can use Codex state root {codex_root} in the current environment."
                        ),
                        summary="Validated Codex state root.",
                        details=str(message),
                        evidence=[str(message)],
                        source_refs=["verify-host-backend", "codex_exec"],
                        valid_from=resolved_date,
                    )
                )
            else:
                skipped.append(
                    {
                        "category": "codex_state_root",
                        "reason": "path_not_ready",
                        "details": codex_check.get("details", {}),
                    }
                )

        if settings.host_backend_workdir is not None:
            workdir_check = _check_path_access(
                "host_backend_workdir_access",
                settings.host_backend_workdir,
                require_write=settings.host_backend_execution_mode == HostBackendExecutionMode.TOOL_CAPABLE,
                label="Host backend workdir",
            )
            if bool(workdir_check.get("ok")):
                message = workdir_check.get("details", {}).get("message", "Host backend workdir is accessible.")
                extracted.append(
                    _build_environment_fact_record(
                        existing_records=fact_records,
                        category="host_backend_workdir",
                        value=str(settings.host_backend_workdir),
                        statement=(
                            f"The validated host backend workdir is {settings.host_backend_workdir}."
                        ),
                        summary="Validated host backend workdir.",
                        details=str(message),
                        evidence=[str(message)],
                        source_refs=["show-settings", "verify-host-backend"],
                        valid_from=resolved_date,
                    )
                )
            else:
                skipped.append(
                    {
                        "category": "host_backend_workdir",
                        "reason": "path_not_ready",
                        "details": workdir_check.get("details", {}),
                    }
                )
        else:
            skipped.append(
                {
                    "category": "host_backend_workdir",
                    "reason": "workdir_not_configured",
                    "details": "The current host backend settings do not define a workdir.",
                }
            )

    governance_files_changed: list[str] = []
    committed = False
    commit_skipped_reason: str | None = None
    if commit:
        if not runtime_root.exists() or not runtime_root.is_dir():
            commit_skipped_reason = f"Runtime root is not ready for governed writes: {runtime_root}"
        else:
            writer = build_governance_writer(settings)
            for record in extracted:
                for path in writer.upsert_fact_record(record):
                    path_text = str(path)
                    if path_text not in governance_files_changed:
                        governance_files_changed.append(path_text)
            committed = True
    return {
        "date_text": resolved_date,
        "commit_requested": commit,
        "committed": committed,
        "commit_skipped_reason": commit_skipped_reason,
        "summary": {
            "fact_count": len(extracted),
            "skipped_count": len(skipped),
            "categories": [record.source_refs[0].split("/", 1)[-1] for record in extracted],
        },
        "facts": [record.to_dict() for record in extracted],
        "skipped": skipped,
        "governance_files_changed": governance_files_changed,
    }


def _resolve_environment_fact_date(date_text: str | None) -> str:
    if date_text:
        datetime.strptime(date_text, "%Y-%m-%d")
        return date_text
    return date.today().isoformat()


def _build_environment_fact_record(
    *,
    existing_records: list[Any],
    category: str,
    value: str,
    statement: str,
    summary: str,
    details: str,
    evidence: list[str],
    source_refs: list[str],
    valid_from: str,
):
    from omm.contracts import FactRecordDelta

    marker = f"environment_fact/{category}"
    fact_id = _environment_fact_id(category=category, value=value)
    supersedes = sorted(
        record.fact_id
        for record in existing_records
        if getattr(record, "status", "") == "active"
        and record.fact_id != fact_id
        and marker in getattr(record, "source_refs", [])
    )
    combined_sources = [marker]
    for item in source_refs:
        if item not in combined_sources:
            combined_sources.append(item)
    return FactRecordDelta(
        fact_id=fact_id,
        statement=statement,
        scope="durable",
        status="active",
        summary=summary,
        details=details,
        source_refs=combined_sources,
        evidence=evidence,
        evidence_score=2,
        observation_count=1,
        supersedes=supersedes,
        valid_from=valid_from,
    )


def _environment_fact_id(*, category: str, value: str) -> str:
    digest = hashlib.sha1(f"{category}:{value}".encode("utf-8")).hexdigest()[:10]
    return f"env-{category}-{digest}"


def _build_query_memory_payload(
    context: Any,
    *,
    fact_view: dict[str, Any] | None = None,
) -> dict[str, Any]:
    request_metadata = (
        dict(context.request_metadata)
        if hasattr(context, "request_metadata") and isinstance(context.request_metadata, dict)
        else {}
    )
    snapshot = getattr(context, "governance_snapshot", None)
    engine_hits = [
        hit.to_dict() if hasattr(hit, "to_dict") else dict(hit)
        for hit in getattr(context, "engine_hits", [])
    ]
    governance_fragments = {
        "active_rules": _bounded_string_list(getattr(snapshot, "active_rule_fragments", [])),
        "rule_review": _bounded_string_list(getattr(snapshot, "rule_review_fragments", [])),
        "plans": _bounded_string_list(getattr(snapshot, "active_plan_fragments", [])),
        "facts": _bounded_string_list(getattr(snapshot, "fact_fragments", [])),
        "durable_memory": _bounded_string_list(getattr(snapshot, "durable_memory_fragments", [])),
        "skills": _bounded_string_list(getattr(snapshot, "skill_fragments", [])),
        "clarifications": _bounded_string_list(getattr(snapshot, "clarification_fragments", [])),
        "experience": _bounded_string_list(getattr(snapshot, "experience_fragments", [])),
        "academic": _bounded_string_list(getattr(snapshot, "academic_knowledge_fragments", [])),
        "daily": _bounded_string_list(getattr(snapshot, "recent_daily_entries", [])),
        "weekly": _bounded_string_list(getattr(snapshot, "recent_weekly_summaries", [])),
        "projects": _bounded_string_list(getattr(snapshot, "project_summaries", [])),
    }
    evidence_packages = [
        package.to_dict() if hasattr(package, "to_dict") else dict(package)
        for package in getattr(context, "evidence_packages", [])
    ]
    selected_evidence = [
        item.to_dict() if hasattr(item, "to_dict") else dict(item)
        for item in getattr(context, "selected_evidence", [])
    ]
    retrieval_plan = getattr(context, "retrieval_plan", None)
    retrieval_evaluation = getattr(context, "retrieval_evaluation", None)
    return {
        "query": str(request_metadata.get("query", "")).strip() or None,
        "user_id": str(request_metadata.get("user_id", "")).strip() or None,
        "session_id": str(request_metadata.get("session_id", "")).strip() or None,
        "session_recovery": (
            dict(request_metadata.get("session_recovery"))
            if isinstance(request_metadata.get("session_recovery"), dict)
            else None
        ),
        "retrieval_profile": str(request_metadata.get("retrieval_profile", "")).strip() or None,
        "governance_read_config": (
            dict(request_metadata.get("governance_read_config"))
            if isinstance(request_metadata.get("governance_read_config"), dict)
            else {}
        ),
        "retrieval_decision_reasons": _bounded_string_list(request_metadata.get("retrieval_decision_reasons", [])),
        "retrieval_queries": _bounded_string_list(request_metadata.get("retrieval_queries", [])),
        "used_engine_retrieval": bool(request_metadata.get("include_engine")),
        "engine_degraded": bool(request_metadata.get("engine_degraded", False)),
        "engine_error": str(request_metadata.get("engine_error", "")).strip() or None,
        "engine_hits": engine_hits,
        "engine_hit_count": len(engine_hits),
        "evidence_packages": evidence_packages,
        "evidence_package_count": len(evidence_packages),
        "selected_evidence": selected_evidence,
        "selected_evidence_count": len(selected_evidence),
        "retrieval_plan": retrieval_plan.to_dict() if hasattr(retrieval_plan, "to_dict") else retrieval_plan,
        "retrieval_evaluation": (
            retrieval_evaluation.to_dict() if hasattr(retrieval_evaluation, "to_dict") else retrieval_evaluation
        ),
        "fact_view": dict(fact_view or {}),
        "memory_store": (
            dict(request_metadata.get("memory_store"))
            if isinstance(request_metadata.get("memory_store"), dict)
            else {}
        ),
        "governance_fragment_counts": {key: len(value) for key, value in governance_fragments.items()},
        "governance_fragments": governance_fragments,
        "pre_execution_rule_check": (
            dict(request_metadata.get("pre_execution_rule_check"))
            if isinstance(request_metadata.get("pre_execution_rule_check"), dict)
            else {}
        ),
    }


def _build_fact_view_payload(settings: OmmSettings, *, query: str | None) -> dict[str, Any]:
    memory_root = default_memory_runtime_root(settings.runtime_root)
    if memory_root.exists():
        memory_view = build_memory_fact_view(settings.runtime_root, query=query, limit=5)
        if int(memory_view.get("summary", {}).get("fact_count", 0)) > 0:
            return memory_view
    reader = build_governance_reader(settings)
    return reader.build_fact_view(query=query)


def _build_rule_review_payload(settings: OmmSettings, *, limit: int, date_text: str | None = None) -> dict[str, Any]:
    memory_root = default_memory_runtime_root(settings.runtime_root)
    if memory_root.exists():
        memory_view = build_memory_rule_review_view(settings.runtime_root, limit=limit, date_text=date_text)
        summary = dict(memory_view.get("summary", {}))
        if any(int(value or 0) > 0 for value in summary.values()):
            return memory_view
    reader = build_governance_reader(settings)
    return reader.build_rule_review_view(limit=limit, date_text=date_text)


def _bounded_string_list(values: Any) -> list[str]:
    if not isinstance(values, (list, tuple)):
        return []
    return [str(item).strip() for item in values if str(item).strip()]


def _run_smoke(args: argparse.Namespace) -> dict[str, Any]:
    keep_temp_root = bool(args.keep_temp_root)
    tempdir: tempfile.TemporaryDirectory[str] | None = None
    if keep_temp_root:
        smoke_root = Path(tempfile.mkdtemp(prefix="oh-my-memory-smoke-"))
    else:
        tempdir = tempfile.TemporaryDirectory(prefix="oh-my-memory-smoke-")
        smoke_root = Path(tempdir.name)
    try:
        runtime_root = smoke_root / "runtime_data"
        _seed_runtime_root(runtime_root)
        settings = _build_settings(args, require_runtime_root=True, override_runtime_root=runtime_root)
        now = datetime.now()
        date_text = now.strftime("%Y-%m-%d")
        time_text = now.strftime("%H:%M")
        user_id = "u-smoke"
        session_id = "s-smoke"
        user_message = "continue implementation"
        assistant_message = "continuing implementation"
        context = prepare_reasoning_context(
            settings,
            user_id=user_id,
            query=user_message,
            session_id=session_id,
        )
        prompt = build_memory_delta_prompt(
            context,
            request_id="smoke-req-1",
            session_id=session_id,
            user_id=user_id,
            user_message=user_message,
            assistant_message=assistant_message,
        )
        response = generate_response(
            settings,
            user_id=user_id,
            query=user_message,
            session_id=session_id,
            include_prompt=True,
        )
        result = orchestrate_heartbeat(
            settings,
            request_id="smoke-req-1",
            user_id=user_id,
            session_id=session_id,
            user_message=user_message,
            assistant_message=assistant_message,
            proposal_provider=lambda prompt, context, decision: _smoke_proposal(user_message),
            date_text=date_text,
            time_text=time_text,
        )
        return {
            "ok": result.commit_report.ok,
            "smoke_root": str(smoke_root),
            "runtime_root": str(runtime_root),
            "context_user_id": context.request_metadata["user_id"],
            "prompt_has_schema": '"required_output_schema"' in prompt,
            "response": response.to_dict(),
            "commit_report": result.commit_report.to_dict(),
            "state": json.loads((runtime_root / "STATE.json").read_text(encoding="utf-8")),
        }
    finally:
        if tempdir is not None:
            tempdir.cleanup()


def _seed_runtime_root(runtime_root: Path) -> None:
    (runtime_root / "skills").mkdir(parents=True, exist_ok=True)
    (runtime_root / "memory").mkdir(parents=True, exist_ok=True)
    (runtime_root / "user_logs").mkdir(parents=True, exist_ok=True)
    (runtime_root / "planning" / "active" / "work_units").mkdir(parents=True, exist_ok=True)
    (runtime_root / "planning" / "archive").mkdir(parents=True, exist_ok=True)
    (runtime_root / "transcripts").mkdir(parents=True, exist_ok=True)
    (runtime_root / "clarifications").mkdir(parents=True, exist_ok=True)
    (runtime_root / "knowledge" / "academic").mkdir(parents=True, exist_ok=True)
    (runtime_root / "knowledge" / "experience").mkdir(parents=True, exist_ok=True)
    (runtime_root / "knowledge" / "candidates").mkdir(parents=True, exist_ok=True)
    (runtime_root / "knowledge" / "rule_candidates").mkdir(parents=True, exist_ok=True)
    (runtime_root / "knowledge" / "rules").mkdir(parents=True, exist_ok=True)
    (runtime_root / "weekly").mkdir(parents=True, exist_ok=True)
    (runtime_root / "projects").mkdir(parents=True, exist_ok=True)
    (runtime_root / "SOUL.md").write_text("grounded technical partner\n", encoding="utf-8")
    (runtime_root / "USER.md").write_text("prefers concise output\n", encoding="utf-8")
    (runtime_root / "STATE.json").write_text('{\n  "status": "working"\n}\n', encoding="utf-8")
    (runtime_root / "MEMORY.md").write_text("durable note\n", encoding="utf-8")
    (runtime_root / "TOOLS.md").write_text("local tool notes\n", encoding="utf-8")
    (runtime_root / "HEARTBEAT.md").write_text("event-driven heartbeat\n", encoding="utf-8")
    (runtime_root / "skills" / "INDEX.md").write_text("skills index\n", encoding="utf-8")
    (runtime_root / "knowledge" / "INDEX.md").write_text("# Knowledge Index\n", encoding="utf-8")


def _smoke_proposal(user_message: str) -> dict[str, Any]:
    return {
        "governance": {
            "state_patch": {"status": "smoke_complete"},
            "daily_entry": {
                "focus": "debug smoke",
                "operations": "run temporary smoke flow",
                "decisions": "debug cli remains installable",
                "artifacts": "/tmp/oh-my-memory-smoke",
                "next": "none",
            },
            "user_log_entry": {
                "request": user_message,
                "outcome": "oh-my-memory smoke completed successfully",
                "operations": "used omm-debug run-smoke",
                "changes": "wrote temporary governance files",
                "verification": "in-process smoke validation",
                "deliverables": "smoke summary json",
                "remaining": "none",
            },
        },
        "engine": {"store_turn": False},
    }


if __name__ == "__main__":
    raise SystemExit(main())
