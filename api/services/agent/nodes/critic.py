"""Numeric grounding critic for the LangGraph TNEA admission assistant.

Verifies every number in the agent's answer against the tool outputs and any
retrieved chunks (plus the student's question, recent history and the
calculated cutoff), then applies NUMERIC_VERIFIER_ACTION:
  off        -> no check
  disclaimer -> append a "verify with TNEA portal" note (historical behaviour)
  retry      -> regenerate once listing the unsupported numbers; if that still
                fails, reply that the figure could not be verified.
"""

from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from api.core.logging import get_logger
from api.services.agent.state import AgentState
from api.services.cutoff_service import today_line
from api.services.numeric_verifier import RETRY_INSTRUCTION, apply_numeric_verifier

logger = get_logger(__name__)


def build_grounding_context(state: AgentState) -> str:
    """Tool outputs + retrieved chunk texts + conversation history."""
    parts: list[str] = list(state.get("tool_outputs") or [])
    parts.extend(
        c.get("text_content", "") for c in (state.get("retrieved_chunks") or [])
    )
    history = state.get("history_text") or ""
    if history:
        parts.append(history)
    return "\n\n".join(p for p in parts if p)


async def critic_node(state: AgentState) -> dict[str, Any]:
    """Verify numeric accuracy of the synthesized response."""
    response_text = state.get("response_text", "")
    cutoff = state.get("calculated_cutoff")
    raw_message = state.get("raw_message", "")
    context_text = build_grounding_context(state)

    async def _regenerate(ungrounded: list[str]) -> str:
        from api.services.agent.llm_factory import get_agent_chat_model
        from api.services.agent.nodes.tool_agent import (
            SYSTEM_PROMPT,
            _invoke_llm,
            content_text,
        )

        messages: list[Any] = [
            SystemMessage(content=today_line() + SYSTEM_PROMPT),
            SystemMessage(
                content="Verified tool outputs (the only allowed source of "
                f"numbers):\n{context_text or '(none)'}"
            ),
            HumanMessage(content=raw_message),
            AIMessage(content=response_text),
            HumanMessage(
                content=RETRY_INSTRUCTION.format(numbers=", ".join(ungrounded))
            ),
        ]
        ai_msg = await _invoke_llm(get_agent_chat_model(), messages)
        return content_text(ai_msg.content).strip()

    final_text, ok, ungrounded, action = await apply_numeric_verifier(
        response_text,
        context_text,
        cutoff,
        raw_message,
        regenerate=_regenerate,
    )
    if not ok:
        logger.warning(
            "critic_node_hallucination_detected",
            cutoff=cutoff,
            query=raw_message,
            ungrounded_numbers=ungrounded,
            action=action,
        )
    else:
        logger.info("critic_node_numeric_verification_passed", action=action)
    return {"response_text": final_text, "is_verified": ok}
