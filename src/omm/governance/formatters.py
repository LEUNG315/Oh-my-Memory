from __future__ import annotations

from omm.contracts import (
    ClarificationEntryDelta,
    DailyEntryDelta,
    KnowledgeEntryDelta,
    ProjectSummaryDelta,
    TaskPlanDelta,
    UserLogDelta,
    WeeklySummaryDelta,
    WorkUnitDelta,
)

from .validation import normalize_markdown_value, validate_time_text


def format_daily_entry(entry: DailyEntryDelta, *, time_text: str) -> str:
    validated_time = validate_time_text(time_text)
    return "\n".join(
        [
            f"- Time: `{validated_time}`",
            f"  Focus: {normalize_markdown_value(entry.focus)}",
            f"  Operations: {normalize_markdown_value(entry.operations)}",
            f"  Decisions: {normalize_markdown_value(entry.decisions)}",
            f"  Artifacts: {normalize_markdown_value(entry.artifacts)}",
            f"  Unresolved / next: {normalize_markdown_value(entry.next)}",
        ]
    )


def format_user_log_entry(entry: UserLogDelta, *, time_text: str) -> str:
    validated_time = validate_time_text(time_text)
    lines = [
        f"- 时间: `{validated_time}`",
        f"  请求: {normalize_markdown_value(entry.request)}",
        f"  结果: {normalize_markdown_value(entry.outcome)}",
        f"  操作: {normalize_markdown_value(entry.operations)}",
        f"  变更: {normalize_markdown_value(entry.changes)}",
        f"  验证: {normalize_markdown_value(entry.verification)}",
        f"  交付物: {normalize_markdown_value(entry.deliverables)}",
        f"  剩余 / 备注: {normalize_markdown_value(entry.remaining)}",
    ]
    if entry.session_id:
        lines.append(f"  会话: `{entry.session_id}`")
    if entry.turn_id:
        lines.append(f"  回合: `{entry.turn_id}`")
    if entry.full_user_message or entry.full_assistant_message:
        lines.extend(
            [
                "  完整对话:",
                "    用户:",
                *_indented_dialogue(entry.full_user_message),
                "    助手:",
                *_indented_dialogue(entry.full_assistant_message),
            ]
        )
    return "\n".join(lines)


def _indented_dialogue(value: str) -> list[str]:
    text = normalize_markdown_value(value)
    return [f"      {line}" for line in text.splitlines()] or ["      none"]


def format_task_plan(entry: TaskPlanDelta) -> str:
    lines = [
        f"# Plan: {normalize_markdown_value(entry.title)}",
        "",
        "Managed by `oh-my-memory` as an active execution plan.",
        "",
        f"- Plan ID: `{entry.plan_id}`",
        f"- Status: `{entry.status}`",
        f"- Goal: {normalize_markdown_value(entry.goal)}",
        f"- Summary: {normalize_markdown_value(entry.summary)}",
        f"- Current Work Unit: `{entry.current_work_unit_id or 'none'}`",
    ]
    if entry.work_units:
        lines.extend(["", "## Work Units", ""])
        for work_unit in entry.work_units:
            lines.extend(
                [
                    f"### {normalize_markdown_value(work_unit.title)}",
                    f"- Work Unit ID: `{work_unit.work_unit_id}`",
                    f"- Status: `{work_unit.status}`",
                    f"- Summary: {normalize_markdown_value(work_unit.summary)}",
                    f"- Notes: {normalize_markdown_value(work_unit.notes)}",
                ]
            )
            if work_unit.artifacts:
                lines.append("- Artifacts:")
                lines.extend(f"  - {normalize_markdown_value(item)}" for item in work_unit.artifacts)
            lines.append("")
        if lines[-1] == "":
            lines.pop()
    lines.append("")
    return "\n".join(lines)


def format_work_unit(entry: WorkUnitDelta) -> str:
    lines = [
        f"# Work Unit: {normalize_markdown_value(entry.title)}",
        "",
        "Managed by `oh-my-memory` as the smallest mergeable execution checkpoint.",
        "",
        f"- Work Unit ID: `{entry.work_unit_id}`",
        f"- Plan ID: `{entry.plan_id or 'none'}`",
        f"- Status: `{entry.status}`",
        f"- Summary: {normalize_markdown_value(entry.summary)}",
        f"- Notes: {normalize_markdown_value(entry.notes)}",
    ]
    if entry.artifacts:
        lines.extend(["", "## Artifacts", ""])
        lines.extend(f"- {normalize_markdown_value(item)}" for item in entry.artifacts)
    lines.append("")
    return "\n".join(lines)


def format_clarification_entry(entry: ClarificationEntryDelta) -> str:
    lines = [
        f"# Clarification: {normalize_markdown_value(entry.query)}",
        "",
        "Managed by `oh-my-memory` as a persisted clarification and concretization record.",
        "",
        f"- Entry ID: `{entry.entry_id}`",
        f"- Mode: `{entry.mode}`",
        f"- Status: `{entry.status}`",
        f"- Summary: {normalize_markdown_value(entry.summary)}",
        f"- Concretized Goal: {normalize_markdown_value(entry.concretized_goal)}",
        f"- Recommended Option: `{entry.recommended_option_id or 'none'}`",
        f"- Selected Option: `{entry.selected_option_id or 'none'}`",
        f"- Plan ID: `{entry.plan_id or 'none'}`",
        f"- Work Unit ID: `{entry.work_unit_id or 'none'}`",
    ]
    if entry.ambiguity_reasons:
        lines.extend(["", "## Ambiguity Reasons", ""])
        lines.extend(f"- {normalize_markdown_value(item)}" for item in entry.ambiguity_reasons)
    if entry.options:
        lines.extend(["", "## Options", ""])
        for option in entry.options:
            lines.extend(
                [
                    f"### {normalize_markdown_value(option.title)}",
                    f"- Option ID: `{option.option_id}`",
                    f"- Goal: {normalize_markdown_value(option.concretized_goal)}",
                    f"- Rationale: {normalize_markdown_value(option.rationale)}",
                ]
            )
    if entry.notes:
        lines.extend(["", "## Notes", ""])
        lines.extend(f"- {normalize_markdown_value(item)}" for item in entry.notes)
    lines.append("")
    return "\n".join(lines)


def format_knowledge_entry(entry: KnowledgeEntryDelta, *, heading: str, intro: str) -> str:
    lines = [
        f"# {heading}: {normalize_markdown_value(entry.title)}",
        "",
        intro,
        "",
        f"- Entry ID: `{entry.entry_id}`",
        f"- Summary: {normalize_markdown_value(entry.summary)}",
        f"- Confidence: {normalize_markdown_value(entry.confidence)}",
    ]
    if entry.tags:
        lines.extend(["", "## Tags", ""])
        lines.extend(f"- {normalize_markdown_value(item)}" for item in entry.tags)
    if entry.sources:
        lines.extend(["", "## Sources", ""])
        lines.extend(f"- {normalize_markdown_value(item)}" for item in entry.sources)
    if entry.details:
        lines.extend(["", "## Details", "", normalize_markdown_value(entry.details)])
    lines.append("")
    return "\n".join(lines)


def format_weekly_summary(entry: WeeklySummaryDelta) -> str:
    lines = [
        f"# Week {entry.week}",
        "",
        "Managed by `oh-my-memory` as a compressed 7-day governance rollup.",
        "",
        "## Summary",
        "",
        normalize_markdown_value(entry.summary),
    ]
    if entry.key_points:
        lines.extend(["", "## Key Points", ""])
        lines.extend(f"- {normalize_markdown_value(item)}" for item in entry.key_points)
    if entry.next_steps:
        lines.extend(["", "## Next Steps", ""])
        lines.extend(f"- {normalize_markdown_value(item)}" for item in entry.next_steps)
    if entry.source_dates:
        lines.extend(["", "## Source Daily Files", ""])
        lines.extend(f"- {date_text}" for date_text in entry.source_dates)
    lines.append("")
    return "\n".join(lines)


def format_project_summary(entry: ProjectSummaryDelta) -> str:
    lines = [
        f"# Project: {normalize_markdown_value(entry.project)}",
        "",
        "Managed by `oh-my-memory` as a project-level governance summary.",
        "",
        "## Summary",
        "",
        normalize_markdown_value(entry.summary),
    ]
    if entry.tags:
        lines.extend(["", "## Tags", ""])
        lines.extend(f"- {normalize_markdown_value(item)}" for item in entry.tags)
    if entry.key_points:
        lines.extend(["", "## Key Points", ""])
        lines.extend(f"- {normalize_markdown_value(item)}" for item in entry.key_points)
    if entry.next_steps:
        lines.extend(["", "## Next Steps", ""])
        lines.extend(f"- {normalize_markdown_value(item)}" for item in entry.next_steps)
    lines.append("")
    return "\n".join(lines)
