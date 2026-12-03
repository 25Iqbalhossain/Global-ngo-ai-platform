"""
Banglish (Bangla written with English/Latin letters) detection.

Banglish has no standard spelling ("kivabe", "kibhabe", "kibabe" ...), so we do
NOT try to parse it. We only decide *whether a Latin-script message is Banglish*
by counting words that are clearly romanised Bangla function words / verbs and
that are not ordinary English words.

  * STRONG markers  - unmistakably romanised Bangla (ki, koto, korbo, lagbe ...)
  * WEAK markers    - romanised Bangla that is also a plausible English token
                      (er, ta, den, age ...). They only count half.

The same skeleton() helper is reused by the query expander to match spelling
variants of domain words (nibondhon / nibandhon / nibondon ...).
"""
from __future__ import annotations

import re

from ngoab.utils.text_utils import BANGLISH_QUESTION_WORDS, tokenize

STRONG_MARKERS: frozenset[str] = frozenset(
    """
    ki kii kibhabe kivabe kibabe kivhabe kibhave kemne kemon kemone koto kotota kothay kothaye kothai
    keno kenoo kon kono konta konti kobe kokhon kotodin kotokhon kara kake kar kothakar
    korbo korte korar kori korun koren korechi korsi korlam korle korbe korben korina korchi
    kora kore korey hoyeche hoyese hoyechilo hoy hobe hole hoye holo hocche hochhe hoyna hoyni hoini
    lagbe lage laglo lagche lagena
    ache achhe ase asi achi achen achho nai nei nay
    ami amar amake amader apni apnar apnake apnader tumi tomar tomake tui
    dao dite diye dilam dibo diben dibe dicchi dicche
    bolen bolun bolo bole bolte bolbo boli bolchi
    jante jani janen janan jananor jaante chai chaichi chaite chan chaichhi
    dekhte dekhbo dekhaben dekhan dekha dekhi dekhay dekhabe
    pabo pabe paben pari parbo parben parle parchi parsi parina parbona parlam
    jabe jete jachhe jacche jaoa jawa
    ei eta ota oi ekhane okhane ekhon tarpor tarpore shuru suru shesh sesh
    ekta ekti duita dui duto
    naki noy abar
    theke jonno jonne sathe shathe moddhe madhdhome maddhome bhitore
    bhul vul bhule vule gechi geche gelo giyechi
    somoy shomoy somossha shomosya shomoshya somasya somadhan shomadhan shahajjo sahajjo sahayyo
    bujhi bujhte bujhlam bhalo valo kharap thik thikmoto
    niye niyom niyomaboli
    dhaap dhap dhapa dhape dhaapey
    tahole tahle tahale kintu ebong othoba
    khub onek beshi besi aro aaro
    nibondhon nibandhon nibondon nibondhan nibonddhon nibondhoner nibondhone
    abedon abedone abedoner aboden
    sonod sonodpotro sanad songstha shongstha prokolpo prokalpo
    joma jama dakhil daakhil dolil kagoj kagojpotro songjukti sonjukti sangjukti
    jachai jachhai yachai poriccod porishodh porisod pariccod
    nobayon nabayon nobayan nabayan
    taka tk
    """.split()
)

WEAK_MARKERS: frozenset[str] = frozenset(
    """
    ta ti er ke te den din age pore char tin ar ba na bol mone shob sob kom
    """.split()
)

# Plain English function words: a high share of these means "English".
ENGLISH_FUNCTION_WORDS: frozenset[str] = frozenset(
    """
    a an the is are was were be been am do does did have has had i me my we our you your he she it its
    they them their this that these those what which who whom when where why how can could should would
    will shall may might must to of in on at for from by with about as into than then so if or and but
    not no yes please tell show give need want know there here also just
    """.split()
)

_LATIN_WORD_RE = re.compile(r"[A-Za-z]+")


def latin_words(text: str) -> list[str]:
    return [w.lower() for w in _LATIN_WORD_RE.findall(text or "")]


def banglish_score(text: str) -> tuple[float, int, int]:
    """Return (weighted marker score, latin token count, english-function-word count)."""
    words = latin_words(text)
    if not words:
        return 0.0, 0, 0
    strong = sum(1 for w in words if w in STRONG_MARKERS)
    weak = sum(1 for w in words if w in WEAK_MARKERS and w not in STRONG_MARKERS)
    eng = sum(1 for w in words if w in ENGLISH_FUNCTION_WORDS)
    return strong + 0.5 * weak, len(words), eng


def looks_like_banglish(text: str) -> bool:
    """True when a (mostly Latin-script) message is romanised Bangla."""
    score, n_words, n_eng = banglish_score(text)
    if n_words == 0 or score < 1.0:
        return False
    if (score / n_words) < 0.2 and score < 2.0:
        return False
    # An English sentence that happens to contain one Banglish-looking token.
    if n_eng / n_words > 0.5 and score < 2.0:
        return False
    return True


# ---------------------------------------------------------------------------
# Spelling-variant "skeleton" for fuzzy matching romanised Bangla words.
# nibondhon / nibandhon / nibondon / nibondhan  ->  "nibondon"
# kivabe / kibabe / kibhabe / kivhabe            ->  "kibobe"
# ---------------------------------------------------------------------------
_DIGRAPHS = (("bh", "b"), ("dh", "d"), ("th", "t"), ("kh", "k"), ("gh", "g"),
             ("ph", "f"), ("sh", "s"), ("jh", "j"), ("ch", "c"), ("ng", "n"))


def skeleton(word: str) -> str:
    s = (word or "").lower()
    s = re.sub(r"[^a-z0-9]", "", s)
    if not s:
        return ""
    s = s.replace("v", "b").replace("w", "o").replace("z", "j").replace("q", "k")
    s = re.sub(r"(.)\1+", r"\1", s)  # collapse doubled letters (oo, ee, tt ...)
    for a, b in _DIGRAPHS:
        s = s.replace(a, b)
    s = s.replace("h", "")
    s = s.replace("a", "o")
    s = re.sub(r"(.)\1+", r"\1", s)
    return s


def tokens_for_matching(text: str) -> list[str]:
    return [t for t in tokenize(text) if t.isascii()]


def strip_banglish_question_words(text: str) -> str:
    """Remove romanised question words from a Banglish query for retrieval.

        "ngo ki?"                -> "ngo?"
        "registration fee koto?" -> "registration fee?"

    "ki / koto / kothay ..." carry no topic information, but they are noise for
    the embedding model and for BM25 (the knowledge base is Bangla / English).
    Only touches text that looks like Banglish; English queries are returned
    unchanged. Never returns an empty query: if nothing meaningful would be
    left, the original text is returned.
    """
    if not text or not looks_like_banglish(text):
        return text
    out = _LATIN_WORD_RE.sub(
        lambda m: "" if m.group(0).lower() in BANGLISH_QUESTION_WORDS else m.group(0), text
    )
    out = re.sub(r"\s+", " ", out).strip()
    out = re.sub(r"\s+([?!.,])", r"\1", out)
    return out if re.search(r"\w", out) else text
