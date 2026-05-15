from __future__ import annotations

from typing import Any

from omm.memory import ContextRequest, build_file_backed_memory, default_memory_runtime_root
from omm.memory.runtime_data import (
    build_memory_rule_review_view,
    build_memory_session_recovery_view,
    read_memory_relevant_active_rule_records,
)
from omm.runtime.settings import OmmSettings
from omm.runtime.services.provider_packets import (
    build_healthcheck_packet,
    build_memory_context_packet,
    build_rule_packet,
    build_session_resume_packet,
)
from omm.runtime.services.turn_commit import commit_omx_turn
from omm.runtime.services.memory import build_memory_doctor_payload
from omm.runtime.services.bridge_omx import build_bridge_omx_doctor_payload


class OmxHookProviderAdapter:
    def __init__(self, settings: OmmSettings) -> None:
        self.settings = settings
        self.memory_root = default_memory_runtime_root(settings.runtime_root)
        self.memory = build_file_backed_memory(self.memory_root)

    def healthcheck(self, *, sessions_root: str | None = None, cursor_file: str | None = None) -> dict[str, Any]:
        memory = build_memory_doctor_payload(self.settings, env_file=None)
        bridge = build_bridge_omx_doctor_payload(
            self.settings,
            sessions_root=sessions_root,
            cursor_file=cursor_file,
        )
        warnings: list[str] = []
        if not bridge.get('sessions_root_exists', False):
            warnings.append('codex/omx sessions root missing; direct provider hooks still work but legacy sync doctor is degraded')
        return build_healthcheck_packet(
            ok=bool(memory.get('ok')),
            runtime_root=str(self.settings.runtime_root),
            memory_root=str(self.memory_root),
            supported_hooks=[
                'pre_context',
                'pre_execution_rules',
                'session_resume',
                'post_turn_commit',
                'healthcheck',
            ],
            memory=memory,
            bridge=bridge,
            warnings=warnings,
        )

    def pre_context(
        self,
        *,
        user_id: str,
        query: str,
        session_id: str | None = None,
        project_path: str = '',
        top_k: int = 6,
    ) -> dict[str, Any]:
        context = self.memory.context(
            ContextRequest(
                query=query,
                session_id=session_id or '',
                project_path=project_path,
                top_k=max(1, int(top_k)),
                metadata={'user_id': _trim(user_id) or 'default'},
            )
        )
        session_recovery = build_memory_session_recovery_view(self.settings.runtime_root, session_id)
        facts = [
            {
                'fact_id': item.fact_id,
                'statement': item.statement,
                'scope': item.scope,
                'status': item.status,
            }
            for item in context.facts[: max(1, min(int(top_k), 8))]
        ]
        rules = [
            {
                'rule_id': item.rule_id,
                'statement': item.statement,
                'severity': _rule_severity(item.enforcement_mode),
                'enforcement_mode': item.enforcement_mode,
                'status': item.status,
            }
            for item in context.rules[: max(1, min(int(top_k), 8))]
        ]
        selected_evidence = [
            {
                'excerpt': item.content[:280],
                'source_type': item.source_type,
                'score': item.score,
                'source': item.source.to_dict() if item.source else None,
            }
            for item in context.evidence[: max(1, min(int(top_k), 6))]
        ]
        return build_memory_context_packet(
            query=query,
            memory_summary=context.summary or _build_memory_summary(context),
            facts=facts,
            rules=rules,
            selected_evidence=selected_evidence,
            session_recovery=session_recovery,
            hints={
                'inject_as': 'developer_context_overlay',
                'priority': 'high',
                'source': 'omm.integrations.omx_provider',
            },
            metadata={
                'user_id': _trim(user_id) or 'default',
                'project_path': _trim(project_path),
                'session_id': _trim(session_id),
                'top_k': max(1, int(top_k)),
                'fact_count': len(facts),
                'rule_count': len(rules),
                'evidence_count': len(selected_evidence),
                'artifact_count': len(context.artifacts),
                'recent_turn_count': len(context.recent_turns),
            },
        )

    def pre_execution_rules(
        self,
        *,
        query: str,
        task_type: str = 'coding',
        session_id: str | None = None,
        project_path: str = '',
        top_k: int = 4,
    ) -> dict[str, Any]:
        session_recovery = build_memory_session_recovery_view(self.settings.runtime_root, session_id)
        rules = read_memory_relevant_active_rule_records(
            self.settings.runtime_root,
            query=query,
            task_type=task_type,
            limit=max(1, int(top_k)),
        )
        review = build_memory_rule_review_view(self.settings.runtime_root, limit=max(3, int(top_k)))
        constraints = [item.statement for item in rules]
        if session_recovery and session_recovery.get('current_goal'):
            constraints.append(f"Keep execution aligned with current goal: {session_recovery['current_goal']}")
        if session_recovery and session_recovery.get('active_artifacts'):
            joined = ', '.join(str(item) for item in session_recovery['active_artifacts'][:3])
            constraints.append(f'Preserve continuity with active artifacts: {joined}')
        risk_flags: list[str] = []
        if session_recovery and session_recovery.get('request_scoped_approval_expired'):
            risk_flags.append('request_scoped_backend_approval_expired')
        if int(review.get('summary', {}).get('pending_confirmation_count', 0)) > 0:
            risk_flags.append('governance_candidates_pending_confirmation')
        if not constraints:
            risk_flags.append('memory_context_sparse')
        if _trim(task_type) in {'coding', 'execution'} and not _trim(project_path):
            risk_flags.append('project_path_missing')
        verification_hints = [
            'validate_omm_pre_context_hook_fired',
            'validate_omm_post_turn_commit_writes_current_turn',
            'validate_session_resume_fields_match_latest_commit',
        ]
        if _trim(task_type) == 'coding':
            verification_hints.append('run_repo_tests_typechecks_and_static_analysis_after_changes')
        return build_rule_packet(
            query=query,
            task_type=task_type,
            constraints=constraints[:6],
            risk_flags=risk_flags,
            verification_hints=verification_hints,
            session_recovery=session_recovery,
            metadata={
                'project_path': _trim(project_path),
                'session_id': _trim(session_id),
                'rule_ids': [item.rule_id for item in rules],
                'review_summary': dict(review.get('summary', {})),
            },
        )

    def session_resume(self, *, session_id: str) -> dict[str, Any]:
        session_recovery = build_memory_session_recovery_view(self.settings.runtime_root, session_id)
        return build_session_resume_packet(
            session_id=session_id,
            resume_ready=bool(session_recovery and session_recovery.get('resume_ready')),
            session_recovery=session_recovery,
            metadata={
                'runtime_root': str(self.settings.runtime_root),
                'memory_root': str(self.memory_root),
            },
        )

    def post_turn_commit(
        self,
        *,
        session_id: str,
        turn_id: str,
        user_message: str,
        assistant_message: str,
        timestamp: str = '',
        timezone: str = 'UTC',
        project_path: str = '',
        source_path: str = '',
        user_id: str = 'default',
        current_goal: str = '',
        active_plan_id: str = '',
        active_work_unit_id: str = '',
        active_artifacts: list[str] | tuple[str, ...] | None = None,
    ) -> dict[str, Any]:
        return commit_omx_turn(
            self.settings,
            session_id=session_id,
            turn_id=turn_id,
            user_message=user_message,
            assistant_message=assistant_message,
            timestamp=timestamp,
            timezone=timezone,
            project_path=project_path,
            source_path=source_path,
            user_id=user_id,
            current_goal=current_goal,
            active_plan_id=active_plan_id,
            active_work_unit_id=active_work_unit_id,
            active_artifacts=active_artifacts,
        )


def _build_memory_summary(context: Any) -> str:
    parts: list[str] = []
    if getattr(context, 'facts', None):
        parts.append(f"{len(context.facts)} facts")
    if getattr(context, 'rules', None):
        parts.append(f"{len(context.rules)} rules")
    if getattr(context, 'artifacts', None):
        parts.append(f"{len(context.artifacts)} artifacts")
    if getattr(context, 'recent_turns', None):
        parts.append(f"{len(context.recent_turns)} recent turns")
    return 'Memory context includes ' + ', '.join(parts) if parts else 'No matching structured memory context was found.'


def _rule_severity(enforcement_mode: str) -> str:
    normalized = _trim(enforcement_mode).lower()
    if normalized in {'hard', 'deny', 'required'}:
        return 'hard'
    if normalized in {'warn', 'warning'}:
        return 'warn'
    return 'info'


def _trim(value: Any) -> str:
    return str(value).strip() if value is not None else ''


__all__ = ['OmxHookProviderAdapter']
