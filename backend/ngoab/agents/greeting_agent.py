"""
GreetingAgent - instant, deterministic small-talk replies (no LLM call).

Greetings, thanks, goodbyes, "how are you" and "who are you / what can you do"
are answered from the localized message registry in language_detector.py in
~0 ms, in the user's own style (Bangla script, English or Banglish).

A message is treated as small talk ONLY if the whole message is small talk.
"assalamu alaikum, login korte parchi na" is a real question and goes to the
normal RAG pipeline.
"""
from __future__ import annotations

import re

from ngoab.utils.language_detector import detect_language, get_fallback_message, reply_style

_PUNCT = re.compile(r"[\s!?.,।:;'\"“”‘’()\-_~*]+")


def _norm(text: str) -> str:
    text = (text or "").lower().strip()
    text = _PUNCT.sub(" ", text).strip()
    return re.sub(r"\s+", " ", text)


_SALAM = re.compile(
    r"^(assalamu ?alaikum|assalamu ?alaykum|assalamualaikum|assalam ?o ?alaikum|assalam ?alaikum|asslamualaikum|"
    r"salam|salaam|slm|assalamu ?alaikum wa ?rahmatullah|"
    r"আসসালামু আলাইকুম|আসসালামুআলাইকুম|আসসালামু ?আলাইকুম|সালাম|আস্সালামু আলাইকুম)( (sir|madam|vai|bhai|apu|ভাই|স্যার))?$"
)
_WALAIKUM = re.compile(r"^(wa ?alaikum ?(as)?salam|walaikum ?(as)?salam|ওয়া ?আলাইকুম ?(আস)?সালাম|ওয়ালাইকুম ?(আস)?সালাম)$")
_HELLO = re.compile(
    r"^(hi|hello|hey|hii+|hiii+|helo|hallo|hlw|hola|yo|namaste|good (morning|afternoon|evening|day)|"
    r"hi there|hello there|hey there|হাই|হ্যালো|হেলো|হ্যালো|হে|নমস্কার|শুভ সকাল|শুভ সন্ধ্যা|শুভ দুপুর|"
    r"shuvo shokal|shubho shokal)$"
)
_HOW_ARE_YOU = re.compile(
    r"^((hi|hello|hey|salam|assalamu alaikum)( there)? )?"
    r"(how are you( doing)?|how r u|how are u|kemon acho|kemon achen|kemon aso|kemon asen|kmn acho|kmn achen|"
    r"ki obostha|ki khobor|kemon achis|কেমন আছ(ো|েন)?|কি অবস্থা|কী অবস্থা|কী খবর|কি খবর|কেমন আছিস)$"
)
_THANKS = re.compile(
    r"^((ok(ay)?|okk|accha|achha|ji|thik ache|ঠিক আছে|আচ্ছা|ওকে) )?"
    r"(thanks|thank you|thank u|thanks a lot|thanks a ton|thx|ty|many thanks|thank you so much|thank you very much|"
    r"dhonnobad|dhonyobad|dhonnyobad|dhonnobaad|dhanyabad|dhonobad|onek dhonnobad|shukriya|shukria|"
    r"ধন্যবাদ|অনেক ধন্যবাদ|শুকরিয়া|থ্যাংকস|থ্যাঙ্ক ইউ|ধন্যবাদ আপনাকে)( (sir|madam|vai|bhai|ভাই|স্যার))?$"
)
_BYE = re.compile(
    r"^(bye|bye bye|goodbye|good bye|see you|see ya|take care|allah hafez|allahhafez|khoda hafez|khuda hafez|"
    r"ar kichu lagbe na|that's all|thats all|that is all|আল্লাহ হাফেজ|খোদা হাফেজ|বিদায়|বাই|আবার দেখা হবে)$"
)
_IDENTITY = re.compile(
    r"^(who are you|who r u|what are you|what is your name|your name|what can you do|what do you do|how can you help( me)?|"
    r"how do you work|can you help me|help|help me|"
    r"tumi ke|apni ke|tomar nam ki|apnar nam ki|tumi ki korte paro|apni ki korte paren|apni ki ki korte paren|"
    r"ki ki korte paro|ki ki korte paren|ki ki shahajjo korte paren|ki ki shahajjo korte paro|"
    r"ami ki ki jiggesh korte pari|ami ki jiggesh korte pari|apni kivabe shahajjo korben|"
    r"তুমি কে|আপনি কে|তোমার নাম কী|আপনার নাম কী|আপনার নাম কি|তুমি কী করতে পারো|আপনি কী করতে পারেন|আপনি কি করতে পারেন|"
    r"আপনি কীভাবে সাহায্য করতে পারেন|সাহায্য|সাহায্য করুন|হেল্প)$"
)


def classify_smalltalk(query: str) -> str | None:
    """Return a message-registry key if the WHOLE message is small talk, else None."""
    q = _norm(query)
    if not q or len(q) > 60:
        return None
    if _WALAIKUM.match(q):
        return "greeting_reply_salam"
    if _SALAM.match(q):
        return "greeting_reply_salam"
    if _HOW_ARE_YOU.match(q):
        return "how_are_you"
    if _THANKS.match(q):
        return "thanks"
    if _BYE.match(q):
        return "bye"
    if _IDENTITY.match(q):
        return "identity"
    if _HELLO.match(q):
        return "greeting"
    return None


def smalltalk_reply(query: str, lang: str | None = None) -> str | None:
    key = classify_smalltalk(query)
    if key is None:
        return None
    lang = lang or detect_language(query)
    # "assalamu alaikum" is Latin letters but not English: answer in Banglish.
    if key == "greeting_reply_salam" and reply_style(lang) == "english" and query.isascii():
        lang = "banglish"
    return get_fallback_message(lang, key)


class GreetingAgent:
    """Kept as a class (and async) so the orchestrator wiring is unchanged."""

    def __init__(self, llm=None):
        self.llm = llm  # not used; kept for constructor compatibility

    async def handle(self, query: str, session_id: str | None = None, lang: str | None = None) -> str | None:
        return smalltalk_reply(query, lang)
