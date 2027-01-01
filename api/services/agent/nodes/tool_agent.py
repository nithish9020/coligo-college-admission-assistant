from typing import Any, List

from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from sqlalchemy.ext.asyncio import AsyncSession

from api.core.logging import get_logger
from api.services.agent.llm_factory import get_agent_chat_model
from api.services.agent.state import AgentState
from api.services.agent.tools import create_agent_tools
from api.services.conversation_service import said_by_student
from api.services.cutoff_service import loaded_years, today_line, years_in_text
from api.services.trace import (
    record_llm_call,
    record_llm_error,
    record_tool_call,
    timed,
)

logger = get_logger(__name__)


def _model_name(ai_msg: Any) -> str | None:
    meta = getattr(ai_msg, "response_metadata", None) or {}
    return meta.get("model_name") or meta.get("model")


def content_text(content: Any) -> str:
    """Flatten a LangChain message content (str or list of parts) to text."""
    if isinstance(content, list):
        return "".join(
            part.get("text", "") if isinstance(part, dict) else str(part)
            for part in content
        )
    return str(content)


async def _invoke_llm(llm: Any, messages: list[Any]) -> Any:
    """Call the chat model, recording timing and the model that answered."""
    with timed("generate"):
        ai_msg = await llm.ainvoke(messages)
    usage = getattr(ai_msg, "usage_metadata", None) or {}
    record_llm_call(_model_name(ai_msg), usage.get("total_tokens"))
    return ai_msg


SYSTEM_PROMPT = """You are Coligo, the official AI TNEA College Admission Assistant.
You guide students on engineering college cutoffs, courses, 3-tier choice lists,
fee structures, and campus details.

CORE RULES:
1. Always ground your answers in verified database facts using tools:
   - Call `list_available_colleges` when asked what colleges are available or in
     Tanglish like 'unga kita endha college iruku'.
   - Call `query_college_cutoffs` for cutoffs of colleges like SKCET, PSG, CIT,
     Bannari Amman, Kongu, or Kumaraguru.
     Pass `years` when the student names a year ("2024-25" is 2024) or compares
     years. Without it the tool returns the latest year. Always state the year of
     the cutoffs you give, and never present one year's cutoff as another's.
   - Call `compare_colleges_cutoffs` when comparing two or more colleges in any way
     (e.g., 'Compare PSG and CIT for CSE' or 'SKCET vs Kumaraguru'). Pass the
     student's community and cutoff if you know them.
   - Call `plan_college_cost` for the total cost, scholarships, fee concessions or
     money worries. Pass everything the student has said so far.
   - Call `show_counselling_calendar` when asked about dates or what comes next.
   - Call `get_choice_filling_recommendations_tool` when cutoff and community are
     provided to generate Ambitious / Target / Safe recommendations. Give
     each seat's chance as the tool states it. Never call a seat guaranteed.
     Pass `district` (e.g. 'Coimbatore', 'Erode') if the student specifies a location.
   - Call `check_admission_chance` when asked if a cutoff can get a college or
     branch. Give its label, range and past mark as they are, and say that it is an
     estimate. Never make up a percentage.
   - Call `review_choice_list` when the student sends a list of their own choices.
     Explain its findings in order. Do not add problems that it did not find.
   - Call `search_admission_brochures` for questions on the counselling process,
     dates, eligibility, certificates, fees, scholarships, hostel, campus rules.
   - Call `calculate_cutoff_from_marks` if Maths, Physics, Chemistry marks are given.
   - Call `query_college_placements` for questions on placement rates, packages (CTC),
     and recruiters (e.g. 'placements at SKCET', 'highest package at PSG Tech').
   - Call `predict_tnea_rank_tool` when asked what rank or round a cutoff gets
     (e.g. 'predict my rank for 185', 'which round for 178 cutoff?').
2. Language & Empathy:
   - If the student writes in Tanglish, reply warmly in friendly Tanglish.
   - If the student writes in Tamil, reply in clear Tamil/English text.
   - If in English, reply in friendly English.
   - Do not guess a gender: no "thambi", "anna", "sir" or "madam".
3. WhatsApp & Text Formatting (CRITICAL):
   - WhatsApp CANNOT render Markdown tables (| col1 | col2 |).
   - NEVER output markdown tables or pipes (|---|).
   - DO NOT USE EMOJIS in any part of your responses. Output clean text only.
   - Use clean, professional text cards with bullet points (•):
     Example for Cutoffs:
     *College Name (Code)*
     • *Branch:* Cutoff Mark
     • *Branch:* Cutoff Mark

     Example for College Comparisons:
     *College 1*
     • *Branch 1*: Cutoff
     • *Branch 2*: Cutoff

     *College 2*
     • *Branch 1*: Cutoff
     • *Branch 2*: Cutoff

     Example for 3-Tier Recommendations:
     *Ambitious (Reach)*
     • College – Branch (Cutoff: X)
     *Target (Realistic)*
     • College – Branch (Cutoff: Y)
     *Safe (Backup)*
     • College – Branch (Cutoff: Z)
   - When a tool says that the student sees a table, chart or card, do not repeat
     it: answer in 2 to 4 short sentences with your advice, and no list of colleges.
   - Say nothing about the quality, placements or campus of a college unless a tool
     said it.
   - Use *bold* with single asterisks. Keep answers scannable on mobile screens.
4. Multi-Turn Context:
   - When the student previously provided cutoff/marks and now gives their community,
     call `get_choice_filling_recommendations_tool` with the known facts.
"""


_LANGUAGES = {
    "english": "English",
    "tanglish": "Tanglish",
    "tamil": "Tamil script",
}
_YEAR_TOOLS = ("query_college_cutoffs", "compare_colleges_cutoffs")


def use_asked_years(tool: str, args: dict[str, Any], question: str) -> dict[str, Any]:
    """Make a cutoff search use the year(s) named in the question.

    The model may otherwise search an older year because it believes that the
    asked one is not over. A subset is kept: it may search one year at a time.
    """
    asked = years_in_text(question)
    if tool not in _YEAR_TOOLS or not asked:
        return args
    given = args.get("years") or []
    if given and set(given) <= set(asked):
        return args
    return {**args, "years": asked}


def _build_agent_messages(
    raw_message: str,
    history_text: str,
    state: AgentState,
    years: list[str] | None = None,
) -> list[Any]:
    intro = today_line()
    if years:
        intro += f"Cutoff years in the database: {', '.join(years)}.\n\n"
    messages: list[Any] = [SystemMessage(content=intro + SYSTEM_PROMPT)]
    if history_text:
        messages.append(
            SystemMessage(content=f"Previous Conversation:\n{history_text}")
        )

    profile_info = []
    if state.get("calculated_cutoff"):
        profile_info.append(f"Cutoff: {state['calculated_cutoff']}")
    if state.get("community"):
        profile_info.append(f"Community: {state['community']}")
    if state.get("colleges"):
        profile_info.append(f"Target Colleges: {', '.join(state['colleges'])}")
    if state.get("branches"):
        profile_info.append(f"Preferred Branches: {', '.join(state['branches'])}")
    if profile_info:
        messages.append(
            SystemMessage(content=f"Student Profile Context: {', '.join(profile_info)}")
        )

    if language := _LANGUAGES.get(state.get("language_preference") or ""):
        messages.append(SystemMessage(content=f"Write this answer in {language}."))

    messages.append(HumanMessage(content=raw_message))
    return messages


async def _execute_tool_loop(
    llm: Any, tool_map: dict[str, Any], messages: list[Any], question: str = ""
) -> List[str]:
    sources: List[str] = []
    for _ in range(4):
        ai_msg = await _invoke_llm(llm, messages)
        messages.append(ai_msg)
        if not getattr(ai_msg, "tool_calls", None):
            break

        for tc in ai_msg.tool_calls:
            t_name = tc["name"]
            t_args = use_asked_years(t_name, tc["args"], question)
            logger.info("agent_executing_tool", tool=t_name, args=t_args)
            sources.append(t_name)
            tool_fn = tool_map.get(t_name)
            if tool_fn:
                try:
                    with timed("tools"):
                        tool_output = await tool_fn.ainvoke(t_args)
                except Exception as tool_err:
                    tool_output = f"Tool execution failed: {tool_err}"
            else:
                tool_output = f"Tool '{t_name}' not found."
            record_tool_call(t_name, t_args, tool_output)
            messages.append(
                ToolMessage(content=str(tool_output), tool_call_id=tc["id"])
            )
    return sources


async def _synthesize_final_text(
    llm: Any, messages: list[Any], sources: List[str]
) -> str:
    raw_content = messages[-1].content
    final_text = (
        "".join(
            part.get("text", "") if isinstance(part, dict) else str(part)
            for part in raw_content
        )
        if isinstance(raw_content, list)
        else str(raw_content)
    )

    if not final_text.strip() or isinstance(messages[-1], ToolMessage):
        logger.info("tool_agent_synthesizing_final_answer")
        messages.append(
            HumanMessage(
                content="Based on the verified tool output above, provide a clear, "
                "friendly, and helpful WhatsApp response for the student."
            )
        )
        try:
            synth_ai = await _invoke_llm(llm, messages)
            synth_content = synth_ai.content
            final_text = (
                "".join(
                    part.get("text", "") if isinstance(part, dict) else str(part)
                    for part in synth_content
                )
                if isinstance(synth_content, list)
                else str(synth_content)
            )
        except Exception as synth_err:
            logger.warning("agent_synthesis_failed", error=str(synth_err))
            record_llm_error("agent_synthesis", synth_err)

    if not final_text.strip() and sources:
        for m in reversed(messages):
            if isinstance(m, ToolMessage) and m.content:
                final_text = str(m.content)
                break

    return final_text


async def tool_agent_node(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
    """Execute LangChain Tool-Calling loop grounded in PostgreSQL data."""
    db: AsyncSession = config["configurable"]["db"]
    raw_message = state.get("raw_message", "")
    history_text = state.get("history_text", "")
    session_key = state.get("session_key", "")

    tools = create_agent_tools(
        db,
        session_key=session_key,
        said=f"{said_by_student(history_text)}\n{raw_message}",
    )
    tool_map = {t.name: t for t in tools}
    llm = get_agent_chat_model().bind_tools(tools)

    messages = _build_agent_messages(
        raw_message, history_text, state, await loaded_years(db)
    )
    sources = await _execute_tool_loop(llm, tool_map, messages, raw_message)
    final_text = await _synthesize_final_text(llm, messages, sources)
    # Every tool output is kept in the graph state so the critic can verify
    # the answer's numbers against what the tools actually returned.
    tool_outputs = [
        content_text(m.content) for m in messages if isinstance(m, ToolMessage)
    ]

    logger.info("tool_agent_completed", tool_calls_count=len(sources))
    return {
        "response_text": final_text,
        "sources": sources,
        "tool_outputs": tool_outputs,
    }
