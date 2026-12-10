from __future__ import annotations

import logging

from src.rag import ChatRequest, get_default_engine

logger = logging.getLogger(__name__)


def answer(question: str) -> str:
    """Answer a visitor question about Lime Connect using the hybrid RAG engine."""
    try:
        request = ChatRequest(question=question)
        response = get_default_engine().ask(request)
        return response.answer
    except Exception:  # noqa: BLE001 - safe top-level boundary for external eval harness
        logger.exception("Unhandled error while answering question")
        return (
            "I am temporarily unable to answer your question due to an internal error. "
            "Please try again in a moment."
        )
