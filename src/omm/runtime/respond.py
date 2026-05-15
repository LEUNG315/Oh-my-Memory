"""Compatibility facade for the runtime.agent response surface."""

from .agent.response import (
    ResponseProvider,
    generate_response,
    materialize_and_commit_response_transcript,
    materialize_response_transcript,
    prepare_response_context,
)

__all__ = [
    "generate_response",
    "materialize_and_commit_response_transcript",
    "materialize_response_transcript",
    "prepare_response_context",
    "ResponseProvider",
]
