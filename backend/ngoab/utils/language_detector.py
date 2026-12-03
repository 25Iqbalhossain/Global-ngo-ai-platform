"""
Language detection + locale-aware message registry.

Three reply styles are supported:

  "bangla"    - Bangla script            -> reply in Bangla script
  "english"   - English                  -> reply in English
  "banglish"  - Bangla in Latin letters  -> reply in Bangla (Bangla script)

plus two mixed codes kept for backward compatibility:

  "mixed-bn"  - Bangla script dominant, some English words -> Bangla
  "mixed-en"  - English dominant, some Bangla script words -> English

Every user-facing fallback / guardrail string lives in ``_MESSAGES`` so no
other module hardcodes English (or Bangla) text.
"""
from __future__ import annotations

import re

from ngoab.utils.banglish import looks_like_banglish
from ngoab.utils.text_utils import count_bangla, count_latin

PORTAL_URL = "https://e-service.ngoab.gov.bd"

# ---------------------------------------------------------------------------
# Technical terms that must NEVER be translated - kept verbatim in any language
# ---------------------------------------------------------------------------
_TECHNICAL_TERMS: frozenset[str] = frozenset({
    "otp", "api", "pdf", "excel", "email", "password", "login", "logout", "captcha",
    "ngoab", "dg", "dir", "ad", "ao", "uda", "nid", "vat", "bkash",
    "fd-1", "fd-2", "fd-6", "fd-7", "fd-8", "fd-9", "fd-9.1",
})

# ---------------------------------------------------------------------------
# Topic lists shown in "I can help with ..." messages. They come from
# app/config/knowledge_base.json so you can describe new documents without
# touching code; the built-in text below is only a safety net.
# ---------------------------------------------------------------------------
_DEFAULT_TOPICS = {
    "english": "NGO registration and renewal, project proposals, emergency relief, foreign nationals, fees and payment, certificates, the Foreign Donations (Voluntary Activities) Regulation Act, the NGOAB system requirements and the admin panels",
    "bangla": "এনজিও নিবন্ধন ও নবায়ন, প্রকল্প প্রস্তাব, জরুরি ত্রাণ, বিদেশি নাগরিক নিয়োগ, ফি ও পেমেন্ট, সনদপত্র, বৈদেশিক অনুদান নিয়ন্ত্রণ আইন, NGOAB সিস্টেমের রিকোয়্যারমেন্ট ও অ্যাডমিন প্যানেল",
    "banglish": "NGO registration o nobayon, prokolpo prostab, joruri tran, bideshi nagorik niyog, fee o payment, sonodpotro, Foreign Donations Regulation Act, NGOAB system requirement o admin panel",
}


def _load_knowledge_base() -> dict:
    import json
    from pathlib import Path

    try:
        from ngoab.config.settings import settings

        raw = Path(settings.knowledge_base_config_path)
        candidates = [raw] if raw.is_absolute() else [Path.cwd() / raw, Path(__file__).resolve().parents[2] / raw]
        for path in candidates:
            if path.exists():
                return json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # pragma: no cover - config problems must never break chat
        pass
    return {}


_KB = _load_knowledge_base()
_TOPICS = {**_DEFAULT_TOPICS, **{k: v for k, v in (_KB.get("topics") or {}).items() if isinstance(v, str) and v.strip()}}
_TOPICS_EN, _TOPICS_BN, _TOPICS_BL = _TOPICS["english"], _TOPICS["bangla"], _TOPICS["banglish"]
PORTAL_URL = str(_KB.get("portal_url") or PORTAL_URL)

# ---------------------------------------------------------------------------
# Locale message registry.  Keys x languages (bangla / english / banglish).
# {topics} and {url} are filled by get_fallback_message().
# ---------------------------------------------------------------------------
_MESSAGES: dict[str, dict[str, str]] = {
    # The question is about NGOAB, but the manual has nothing on this exact point.
    "no_info": {
        "bangla": (
            "দুঃখিত, এই বিষয়ে আমার কাছে নির্ভরযোগ্য তথ্য নেই। "
            "আমি যা সাহায্য করতে পারি: {topics}।\n\n"
            "প্রশ্নটি একটু ভিন্নভাবে লিখে আবার চেষ্টা করুন, অথবা সরাসরি এনজিও বিষয়ক ব্যুরোর সাথে যোগাযোগ করুন।"
        ),
        "english": (
            "Sorry, I don't have reliable information on that. "
            "I can help with: {topics}.\n\n"
            "Please try rephrasing your question, or contact the NGO Affairs Bureau directly."
        ),
        "banglish": (
            "Dukkhito, ei bishoye amar kache nirbhorjoggo tothyo nei. "
            "Ami ei bishoye shahajjo korte pari: {topics}.\n\n"
            "Proshnota onnobhabe likhe abar chesta korun, othoba shorasori NGO Affairs Bureau-er shathe jogajog korun."
        ),
    },
    # Retrieval found nothing usable.
    "no_context": {
        "bangla": (
            "আপনার প্রশ্নের সাথে মিল আছে এমন কোনো তথ্য খুঁজে পাইনি। "
            "অনুগ্রহ করে ফরমের নাম (যেমন FD-1) বা বিষয়টি (যেমন নিবন্ধন ফি, পাসওয়ার্ড রিসেট) উল্লেখ করে আবার জিজ্ঞাসা করুন।"
        ),
        "english": (
            "I couldn't find anything that matches your question. "
            "Please mention the form (for example FD-1) or the topic (for example registration fee, password reset) and ask again."
        ),
        "banglish": (
            "Apnar proshner shathe mile emon kono tothyo khuje pai ni. "
            "Doya kore form-er nam (jemon FD-1) ba bishoy (jemon registration fee, password reset) likhe abar jiggesh korun."
        ),
    },
    # Not about the NGOAB portal at all.
    "out_of_domain": {
        "bangla": (
            "আমি শুধু এনজিও বিষয়ক ব্যুরোর (NGOAB) নলেজ বেস নিয়ে সাহায্য করতে পারি — পোর্টালের ব্যবহার নির্দেশিকা, আইন ও গেজেট এবং সিস্টেম স্পেসিফিকেশন। "
            "যেমন: {topics}। এই বিষয়গুলোর যেকোনোটি নিয়ে প্রশ্ন করুন।"
        ),
        "english": (
            "I can only help with the NGO Affairs Bureau (NGOAB) knowledge base: the portal user manuals, the laws and gazette notifications, and the system specification. For example: {topics}. "
            "Please ask me about any of these."
        ),
        "banglish": (
            "Ami shudhu NGO Affairs Bureau (NGOAB)-er knowledge base niye shahajjo korte pari: portal-er user manual, ain o gazette, ebong system specification. Jemon: {topics}. "
            "Ei bishoy gulor jekono ekta niye proshno korun."
        ),
    },
    # Same as no_info, but the retrieval found nearby sections worth suggesting.
    "no_info_related": {
        "bangla": (
            "এই প্রশ্নের সুনির্দিষ্ট উত্তর আমি পাইনি। আপনি হয়তো এই বিষয়গুলো জানতে চান:\n{related}\n\n"
            "এগুলোর যেকোনোটি নিয়ে জিজ্ঞাসা করুন, অথবা প্রশ্নটি অন্যভাবে লিখুন।"
        ),
        "english": (
            "I couldn't find a specific answer to that. You may be looking for:\n{related}\n\n"
            "Ask me about any of these, or try rephrasing your question."
        ),
        "banglish": (
            "Ei proshner shunirdishto uttor ami pai ni. Apni hoyto ei bishoy gulo jante chan:\n{related}\n\n"
            "Egulor jekono ekta niye jiggesh korun, othoba proshnota onnobhabe likhun."
        ),
    },
    "budget_exceeded": {
        "bangla": "প্রশ্নটি অনেক বড় হয়ে গেছে। অনুগ্রহ করে ছোট করে আবার লিখুন।",
        "english": "Your question is too long for me to process. Please shorten it and try again.",
        "banglish": "Proshnota onek boro hoye geche. Doya kore choto kore abar likhun.",
    },
    "no_history": {
        "bangla": "এই চ্যাটে এখনো আগের কোনো কথোপকথন নেই।",
        "english": "There is no earlier conversation in this chat yet.",
        "banglish": "Ei chat-e ekhono ager kono kothopokothon nei.",
    },
    # Unexpected server-side failure.
    "error": {
        "bangla": "দুঃখিত, উত্তর তৈরি করতে একটি সমস্যা হয়েছে। অনুগ্রহ করে কিছুক্ষণ পর আবার চেষ্টা করুন।",
        "english": "Sorry, something went wrong while preparing the answer. Please try again in a moment.",
        "banglish": "Dukkhito, uttor toiri korte ekta somossha hoyeche. Doya kore kichukkhon pore abar chesta korun.",
    },
    # OpenAI rate limit / outage.
    "providers_busy": {
        "bangla": "এই মুহূর্তে সহায়কটি অনেক ব্যস্ত। অনুগ্রহ করে কয়েক সেকেন্ড পর আবার চেষ্টা করুন।",
        "english": "The assistant is very busy right now. Please try again in a few seconds.",
        "banglish": "Ei muhurte shohayok onek busy. Doya kore kichu second pore abar chesta korun.",
    },
    "greeting": {
        "bangla": "আসসালামু আলাইকুম! আমি NGOAB সহায়ক। পোর্টালের ব্যবহার, ফরম পূরণ, ফি ও পেমেন্ট, সনদপত্র, আইন ও গেজেট বা সিস্টেম স্পেসিফিকেশন নিয়ে প্রশ্ন করতে পারেন।",
        "english": "Hello! I'm the NGOAB assistant. Ask me about the portal and its forms, fees and payment, certificates, the law and gazette, or the system specification.",
        "banglish": "Assalamu alaikum! Ami NGOAB shohayok. Portal-er babohar, form puron, fee o payment, sonodpotro, ain o gazette ba system specification niye proshno korte paren.",
    },
    "greeting_reply_salam": {
        "bangla": "ওয়া আলাইকুম আসসালাম! আমি NGOAB সহায়ক। আপনাকে কীভাবে সাহায্য করতে পারি?",
        "english": "Wa alaikum assalam! I'm the NGOAB assistant. How can I help you?",
        "banglish": "Wa alaikum assalam! Ami NGOAB shohayok. Apnake kibhabe shahajjo korte pari?",
    },
    "how_are_you": {
        "bangla": "আমি ভালো আছি, ধন্যবাদ! NGOAB পোর্টাল নিয়ে আপনাকে কীভাবে সাহায্য করতে পারি?",
        "english": "I'm doing well, thank you! How can I help you with the NGOAB portal?",
        "banglish": "Ami bhalo achi, dhonnobad! NGOAB portal niye apnake kibhabe shahajjo korte pari?",
    },
    "thanks": {
        "bangla": "আপনাকেও ধন্যবাদ! আর কোনো প্রশ্ন থাকলে জিজ্ঞাসা করুন।",
        "english": "You're welcome! Feel free to ask if you have any other questions.",
        "banglish": "Apnakeo dhonnobad! Aro kono proshno thakle jiggesh korun.",
    },
    "bye": {
        "bangla": "ধন্যবাদ! প্রয়োজনে আবার প্রশ্ন করবেন। ভালো থাকবেন।",
        "english": "Thank you! Come back any time you need help. Take care.",
        "banglish": "Dhonnobad! Proyojone abar proshno korben. Bhalo thakben.",
    },
    "identity": {
        "bangla": (
            "আমি NGOAB নলেজ অ্যাসিস্ট্যান্ট। আমাকে যে অফিসিয়াল ডকুমেন্ট দেওয়া হয়েছে (পোর্টালের ব্যবহার নির্দেশিকা, আইন ও গেজেট, সিস্টেম স্পেসিফিকেশন) শুধু সেগুলো থেকেই উত্তর দিই: {topics}। "
            "বাংলা, English এবং Banglish — যেকোনোটিতে প্রশ্ন করতে পারেন।"
        ),
        "english": (
            "I'm the NGOAB Knowledge Assistant. I answer only from the official documents I have been given (portal user manuals, laws and gazette notifications, system specification): {topics}. "
            "You can ask in Bangla, English or Banglish."
        ),
        "banglish": (
            "Ami NGOAB Knowledge Assistant. Amake ja official document deya hoyeche (portal-er user manual, ain o gazette, system specification), shudhu segulo theke-i uttor dei: {topics}. "
            "Bangla, English ba Banglish — jekono bhashay proshno korte paren."
        ),
    },
    "empty_query": {
        "bangla": "আপনার প্রশ্নটি লিখুন, আমি সাহায্য করার চেষ্টা করব।",
        "english": "Please type your question and I'll do my best to help.",
        "banglish": "Apnar proshnota likhun, ami shahajjo korar chesta korbo.",
    },
    "web_disabled": {
        "bangla": "আমি এখন লিংক খুলে তথ্য পড়তে পারি না। প্রশ্নটি লিখে জিজ্ঞাসা করুন।",
        "english": "I can't open links right now. Please type your question instead.",
        "banglish": "Ami ekhon link khule tothyo porte pari na. Proshnota likhe jiggesh korun.",
    },
}


_VALID_LANGS = ("bangla", "english", "banglish", "mixed-en", "mixed-bn")


def detect_language(text: str, session_language: str | None = None) -> str:
    """
    Classify a user message.

    Returns one of:
      "bangla"    - Bangla script dominates
      "mixed-bn"  - Bangla script is the larger share but English is present
      "mixed-en"  - English is the larger share but Bangla script is present
      "banglish"  - Latin letters only, and it reads as romanised Bangla
      "english"   - plain English

    session_language:
        Language of the previous turn. Very short messages ("kobe?", "why?",
        "FD1?") carry too little signal, so they inherit it.
    """
    if not text or not isinstance(text, str):
        return "english"

    bn = count_bangla(text)
    en = count_latin(text)
    total = bn + en

    if total < 5:
        if session_language in _VALID_LANGS:
            return session_language  # type: ignore[return-value]
        if bn:
            return "bangla"
        if en and looks_like_banglish(text):
            return "banglish"
        return "english"

    bn_ratio = bn / total
    en_ratio = en / total

    if bn_ratio >= 0.15 and en_ratio >= 0.15:
        # A Bangla question that merely contains English words (FD-1, submit,
        # login ...) should still be answered in Bangla, so Bangla wins from 30%.
        return "mixed-bn" if bn_ratio >= 0.30 else "mixed-en"

    if bn > en:
        return "bangla"

    # Latin letters only (apart from a few Bangla characters, if any).
    if looks_like_banglish(text):
        return "banglish"
    return "english"


def reply_style(lang: str) -> str:
    """Collapse any language code to the reply style: bangla / english.

    Banglish input (Bangla typed in English letters) is answered in Bangla script.
    """
    if lang in ("banglish", "bangla", "mixed-bn"):
        return "bangla"
    return "english"


def get_language_label(lang: str) -> str:
    """Instruction label injected into the QA prompt ({detected_language})."""
    return {
        "bangla": "Bangla - reply in Bangla script",
        "mixed-bn": "Bangla with some English words - reply in Bangla script",
        "english": "English - reply in English",
        "mixed-en": "English with some Bangla words - reply in English",
        "banglish": (
            "Banglish (Bangla written in English letters) - reply in Bangla script"
        ),
    }.get(lang, "the same language and script as the question")


def get_fallback_message(lang: str, key: str) -> str:
    """Return the localized message for ``key`` in the user's reply style."""
    bucket = _MESSAGES.get(key, {})
    style = reply_style(lang)
    topics = {"bangla": _TOPICS_BN, "english": _TOPICS_EN}[style]
    text = bucket.get(style) or bucket.get("english", "")
    return text.replace("{topics}", topics).replace("{url}", PORTAL_URL)


_QUESTION_NOISE_BN = (
    "কি", "কী", "কত", "কেন", "কিভাবে", "কীভাবে", "কোথায়", "কখন", "কোন", "কোনো", "বলুন", "বলো",
    "জানতে চাই", "সম্পর্কে", "বিষয়ে", "করতে", "করব", "করবো", "করা", "হয়", "হবে", "আছে", "আমি", "আমার", "দিন", "দেন",
)
_QUESTION_NOISE_EN = (
    "what", "how", "when", "where", "why", "who", "which", "is", "are", "does", "do", "can", "could", "should",
    "the", "a", "an", "please", "tell", "me", "about", "explain", "give", "show", "i", "my", "to", "of",
)


def extract_query_topic(query: str) -> str:
    """Short topic phrase of a query (<= 60 chars), question words removed."""
    if not query or not isinstance(query, str):
        return ""
    words = query.strip().strip("?!।.,").split()
    kept = [
        w for w in words
        if w.strip("?!।.,").lower() not in _QUESTION_NOISE_EN and w.strip("?!।.,") not in _QUESTION_NOISE_BN
    ]
    topic = " ".join(kept).strip() or query.strip()
    return topic[:60].strip()


def get_no_info_message(lang: str, query: str = "") -> str:
    """Kept for backward compatibility; now the same polished no_info text."""
    return get_fallback_message(lang, "no_info")
