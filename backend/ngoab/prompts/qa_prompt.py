"""
QA prompt (the per-request ``user`` message) for the ReasoningAgent.

Rules that never change (grounding, language policy, style, Banglish spelling)
live in system_prompt.py so OpenAI can cache them. This message only carries
what changes per request: the detected reply style, short style reminder,
conversation memory, the retrieved knowledge-base excerpts and the question.

Reply styles
------------
  bangla   -> Bangla script
  english  -> English
  banglish -> Banglish (Bangla in English letters)   <- NOT Bangla script
"""

from ngoab.prompts.system_prompt import NOT_IN_MANUAL_TOKEN, OUT_OF_SCOPE_TOKEN

_STYLE_REMINDERS = {
    "bangla": (
        "Reply in natural, simple Bangla script. Keep button/menu names exactly as in the excerpts, in quotes."
    ),
    "english": (
        "Reply in plain English. Keep button/menu names exactly as in the excerpts, in quotes."
    ),
    "banglish": (
        "Reply in BANGLISH: Bangla written with English letters, casual chat style "
        "(example: \"Apni dashboard theke 'নিবন্ধন করুন' button-e click korun\"). "
        "Do NOT write sentences in Bangla script and do NOT write plain English sentences. "
        "Only button/menu names may stay in Bangla script inside quotes. Use English digits."
    ),
}


def _style_from_label(label: str) -> str:
    """Reply style named by a language label.

    Labels look like "English with some Bangla words - reply in English": the
    reply style is what comes after "reply in", NOT the first language
    mentioned.
    """
    low = (label or "").lower()
    tail = low.split("reply in", 1)[-1]
    if "banglish" in tail:
        return "banglish"
    if "bangla" in tail:
        return "bangla"
    if "english" in tail:
        return "english"
    return ""


def _clean_block(value: str) -> str:
    value = (value or "").strip()
    return "" if value.lower() in {"", "none"} else value


_HISTORY_NOTE = "(Only to understand references like 'it' or 'that'. Never a source of facts.)"

QA_PROMPT_TEMPLATE = """Detected query language: {detected_language}
{style_reminder}

{history_block}Knowledge base excerpts:
{context}

Question: {question}

Answer from the excerpts only. If the excerpts are related to the question but incomplete, answer with what they do say (the closest provision, step or definition) and add one short sentence saying what is missing. Output exactly {not_in_manual} only when the excerpts are unrelated to the question. If the question has nothing to do with the knowledge base, output exactly {out_of_scope}.
Answer:"""

_STRICT_EXTRA = """
VERBATIM MODE: this question asks for a fee, amount, date, number, deadline, file size or other exact value. Copy it character for character from the excerpts, keep the full official name of the fee/form/document (for example "Registration Renewal Fee" must never become "Registration Fee"), and never estimate. If the exact value is not in the excerpts, output exactly {not_in_manual}.
"""


def _history_block(conversation_summary: str, user_facts: str, recent_turns: str) -> str:
    parts: list[str] = []
    summary = _clean_block(conversation_summary)
    facts = _clean_block(user_facts)
    turns = _clean_block(recent_turns)
    if summary:
        parts.append(f"Earlier in this chat: {summary}")
    if facts:
        parts.append(f"About the user:\n{facts}")
    if turns:
        parts.append(f"Recent turns:\n{turns}")
    if not parts:
        return ""
    return "Conversation memory " + _HISTORY_NOTE + "\n" + "\n\n".join(parts) + "\n\n"


def _build(
    template: str,
    context: str,
    question: str,
    conversation_summary: str,
    user_facts: str,
    recent_turns: str,
    detected_language: str,
    extra: str = "",
) -> str:
    style = _style_from_label(detected_language)
    reminder = _STYLE_REMINDERS.get(style, "Reply in the same language and script the user used.")
    prompt = template.format(
        detected_language=detected_language,
        style_reminder=reminder,
        history_block=_history_block(conversation_summary, user_facts, recent_turns),
        context=context,
        question=question,
        not_in_manual=NOT_IN_MANUAL_TOKEN,
        out_of_scope=OUT_OF_SCOPE_TOKEN,
    )
    if extra:
        prompt = prompt.replace("Answer:", extra.strip().format(not_in_manual=NOT_IN_MANUAL_TOKEN) + "\nAnswer:")
    return prompt


def build_qa_prompt(
    context: str,
    question: str,
    conversation_summary: str = "None",
    user_facts: str = "None",
    recent_turns: str = "None",
    fallback_token: str = "",          # kept for backward compatibility (unused)
    no_info_message: str = "",         # kept for backward compatibility (unused)
    detected_language: str = "the same language and script as the question",
) -> str:
    """Standard QA prompt."""
    return _build(
        QA_PROMPT_TEMPLATE,
        context=context,
        question=question,
        conversation_summary=conversation_summary,
        user_facts=user_facts,
        recent_turns=recent_turns,
        detected_language=detected_language,
    )


def build_strict_qa_prompt(
    context: str,
    question: str,
    conversation_summary: str = "None",
    user_facts: str = "None",
    recent_turns: str = "None",
    fallback_token: str = "",
    no_info_message: str = "",
    detected_language: str = "the same language and script as the question",
) -> str:
    """Verbatim-extraction prompt for fee / date / number questions."""
    return _build(
        QA_PROMPT_TEMPLATE,
        context=context,
        question=question,
        conversation_summary=conversation_summary,
        user_facts=user_facts,
        recent_turns=recent_turns,
        detected_language=detected_language,
        extra=_STRICT_EXTRA,
    )
