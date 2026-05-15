from __future__ import annotations

from omm.integrations.omx_provider import OmxHookProviderAdapter
from omm.runtime.settings import OmmSettings


def run_omx_provider_command(settings: OmmSettings, args) -> dict[str, object]:  # type: ignore[no-untyped-def]
    provider = OmxHookProviderAdapter(settings)
    if args.provider_omx_command == 'healthcheck':
        return provider.healthcheck(sessions_root=args.sessions_root, cursor_file=args.cursor_file)
    if args.provider_omx_command == 'pre-context':
        return provider.pre_context(
            user_id=args.user_id,
            query=args.query,
            session_id=args.session_id,
            project_path=args.project_path,
            top_k=args.top_k,
        )
    if args.provider_omx_command == 'pre-execution-rules':
        return provider.pre_execution_rules(
            query=args.query,
            task_type=args.task_type,
            session_id=args.session_id,
            project_path=args.project_path,
            top_k=args.top_k,
        )
    if args.provider_omx_command == 'session-resume':
        return provider.session_resume(session_id=args.session_id)
    if args.provider_omx_command == 'post-turn-commit':
        return provider.post_turn_commit(
            session_id=args.session_id,
            turn_id=args.turn_id,
            user_message=args.user_message,
            assistant_message=args.assistant_message,
            timestamp=args.timestamp,
            timezone=args.timezone,
            project_path=args.project_path,
            source_path=args.source_path,
            user_id=args.user_id,
            current_goal=args.current_goal,
            active_plan_id=args.active_plan_id,
            active_work_unit_id=args.active_work_unit_id,
            active_artifacts=args.active_artifact,
        )
    raise ValueError(f'Unsupported OMX provider command: {args.provider_omx_command}')


__all__ = ['run_omx_provider_command']
