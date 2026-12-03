"""Banglish -> analytics vocabulary bridge.

The Report Composer's parser understands Bangla script and English well, but its lexicon has almost no
romanised Bangla ("desh onujayi bideshi bisheshoggo kotojon" -> every word unknown). Banglish is a
supported input language of the platform, so the Analytics agent maps romanised statistical vocabulary
to English terms Composer already knows BEFORE parsing. This is a dictionary lookup, not a model: it is
deterministic, auditable, and unknown words pass through untouched (place names, NGO names, numbers).
The rewritten text is reported back to the user (`interpreted_as`) so nothing is silently changed.
"""
from __future__ import annotations

import re

# canonical English  <-  romanised variants
_GROUPS: dict[str, tuple[str, ...]] = {
    "how many": ("kotojon", "koyjon", "koyjn", "kotogulo", "koyti", "koyta", "koita", "koiti", "kotota", "kototi", "koto jon", "kotojn"),
    "total": ("mot", "moth", "sorbomot", "shorbomot", "somogro", "sob", "shob", "sokol"),
    "average": ("gor", "gode", "goro", "gorporta", "gorpor"),
    "highest": ("sorbocco", "shorbocco", "sorbochcho", "sorbocch", "beshi", "besi"),
    "lowest": ("sorbonimno", "shorbonimno", "kom"),
    "percentage": ("shotokora", "shotangsho", "shatangsho", "percent"),
    "number of": ("songkha", "shongkha", "sonkha", "songkhya", "shonkha"),
    "by": ("onujayi", "anujayi", "onusare", "anusare", "onushare", "anushare", "onujai", "bhittik", "vittik", "wari", "prati", "protiti", "protibar"),
    "country": ("desh", "deshe", "desher", "deshgulo"),
    "year": ("bochor", "bosor", "bochhor", "bocchor", "bochorwari", "bosorwari", "sal", "saal"),
    "month": ("mash", "maash", "mas", "maas"),
    "district": ("jela", "zila", "jila", "jelar", "zilar"),
    "division": ("bibhag", "bivag", "bibag", "vibhag", "bibhager"),
    "upazila": ("upojela", "upozila", "upazila", "upojila"),
    "sector": ("khat", "khaat", "sektor"),
    "foreign": ("bideshi", "bidesi", "bideshee", "bidheshi", "bidesh", "bideshiyo"),
    "experts": ("bisheshoggo", "biseshoggo", "bisheshojno", "bisheshoggyo", "bisheshoggoder", "expertra"),
    "project": ("prokolpo", "prokolpogulo", "prokolper", "projects"),
    "donation": ("onudan", "anudan", "onudaner", "donation"),
    "donor": ("donor", "danota", "dataa", "dataa-sonstha", "datasonstha", "daata"),
    "NGO": ("ngo", "engio", "enjio", "ngor", "engior", "ngogulo", "ngoder", "ngos"),
    "relief": ("tran", "ran", "rilif", "traner"),
    "registered": ("nibondhito", "nibondhon", "nibandhito", "nibondhonkrito"),
    "renewal": ("nobayon", "nobayan", "nobaion"),
    "list": ("talika", "talikha", "talikar"),
    "report": ("protibedon", "protibedhon", "protibedan"),
    "summary": ("sarongsho", "sarsongkhep", "sharangsho", "sarmormo", "sarsongkhepo"),
    "management": ("babosthapona", "bebosthapona", "babostha", "bebostha"),
    "top": ("shirsho", "shirshyo", "shersho"),
    "this year": ("ei bochor", "ei bosor", "ebar"),
    "last year": ("gato bochor", "gato bosor", "gotobochor", "gotobosor"),
    "this month": ("ei maash", "ei mash", "ei mas"),
    "last month": ("gato maash", "gato mash", "gato mas"),
    "in": ("e", "te", "r", "ey"),
}
_DROP = frozenset({"ki", "kii", "kon", "er", "ke", "ta", "ti", "gulo", "ache", "achhe", "hoyeche", "hoiche", "dekhao", "dekhan", "dao", "den", "bolo", "bolun"})
# romanised words that are ambiguous in plain English text; only mapped when clearly Banglish context
_AMBIGUOUS = frozenset({"e", "te", "r", "ey", "kom", "sob", "mas", "sal", "ran", "beshi", "besi", "gor", "mot"})

_MAP: dict[tuple[str, ...], str] = {}
for _canon, _variants in _GROUPS.items():
    for _v in _variants:
        _MAP[tuple(_v.split())] = _canon
_MAX_PHRASE = max(len(k) for k in _MAP)
_TOKEN = re.compile(r"[^\W_]+(?:[-'][^\W_]+)*|[^\w\s]", re.UNICODE)


def bridge_banglish(text: str) -> str:
    """Rewrite romanised Bangla statistical terms to English; leave everything else as is."""
    tokens = _TOKEN.findall(text or "")
    low = [t.lower() for t in tokens]
    # Ambiguous short words ("e", "kom", "mot") are only rewritten if the sentence contains unambiguous Banglish.
    strong = any((tuple(low[i:i + n]) in _MAP and tuple(low[i:i + n])[0] not in _AMBIGUOUS)
                 for i in range(len(low)) for n in range(1, _MAX_PHRASE + 1) if i + n <= len(low))
    if not strong:
        return text
    out: list[str] = []
    i = 0
    while i < len(tokens):
        for n in range(min(_MAX_PHRASE, len(tokens) - i), 0, -1):
            key = tuple(low[i:i + n])
            canon = _MAP.get(key)
            if canon is not None:
                if not out or out[-1] != canon:
                    out.append(canon)
                i += n
                break
        else:
            if low[i] not in _DROP:
                out.append(tokens[i])
            i += 1
    return re.sub(r"\s+([?.,!])", r"\1", " ".join(out)).strip()
