"""Intent classification for the NGO agent.

Deliberately rule-based and deterministic (no LLM call): it must be free, fast (<5 ms), explainable and
testable. It combines two kinds of evidence:

  1. the REPORT COMPOSER'S OWN PARSER (`parse_only`, no database access). If the analytics engine can build
     a structured report spec out of the question (aggregate / group-by / kpi / overview) and understands
     most of the words, that is the strongest sign it is a statistical question;
  2. multilingual cue lexicons (English, Bangla script, Banglish) for statistics, web research and
     NGOAB-portal/knowledge questions.

The result is an IntentDecision with confidence and human-readable reasons, returned in every API response
(`routing`) so routing is never a black box. Wrong guesses are cheap because the orchestrator can chain
agents when one reports "I have nothing grounded" (see orchestrator.py).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable

from gateway.adapters.banglish_bridge import bridge_banglish
from ngoab.agents.greeting_agent import classify_smalltalk

INTENT_KNOWLEDGE = "knowledge"
INTENT_ANALYTICS = "analytics"
INTENT_WEB = "web"
INTENT_WEATHER = "weather"
INTENT_SMALLTALK = "smalltalk"

_URL = re.compile(r"https?://\S+", re.I)


def _rx(*patterns: str) -> re.Pattern:
    return re.compile("|".join(patterns), re.I | re.U)


# ---- statistics ------------------------------------------------------------------------------------------
_STAT = _rx(
    r"\bhow many\b", r"\bnumber of\b", r"\b(count|total|sum|average|avg|mean|median|percentage|percent|ratio)\b",
    r"\bby (year|month|country|district|division|upazila|sector|donor|ngo|project|region|gender|status|type)\b",
    r"\bper (year|month|country|district|division|sector)\b", r"\btop \d+\b",
    r"\b(highest|lowest|largest|smallest)\b", r"\b(trend|growth|distribution|breakdown|statistics|stats|kpi)\b",
    r"\bmanagement summary\b", r"\b(summary|overview|report) (of|on|for)\b", r"\bsummary report\b", r"\blist of\b",
    r"\bcompare\b",
    # Bangla script
    r"কতজন", r"কত জন", r"কতটি", r"কয়টি", r"কতগুলো", r"মোট", r"সংখ্যা", r"গড়", r"শতাংশ", r"অনুসারে", r"অনুযায়ী",
    r"ভিত্তিক", r"প্রতিবেদন", r"রিপোর্ট", r"তালিকা", r"পরিসংখ্যান", r"সারসংক্ষেপ", r"সারাংশ", r"শীর্ষ", r"সর্বোচ্চ",
    r"সর্বনিম্ন", r"বছরওয়ারি", r"জেলাওয়ারি", r"ব্যবস্থাপনা",
    # Banglish
    r"\b(kotojon|koyjon|kotogulo|koyti|koyta|onujayi|anujayi|onusare|onushare|talika|protibedon|shongkha|songkha|"
    r"sonkha|sarongsho|sharangsho|shirsho|sorbocco|shotokora|shotangsho|bochorwari|jelawari)\b",
)

# ---- NGOAB portal / legal knowledge --------------------------------------------------------------------
_KNOW = _rx(
    r"\bhow (do|can|should|to)\b", r"\b(process|procedure|steps?|requirements?|eligib\w*|apply|application)\b",
    r"\bdocuments? (needed|required)\b", r"\b(renew\w*|regist(er|ration)|fees?|form|fd-?\d+(\.\d)?|login|password|reset|"
    r"deadline|rules?|act|law|regulation|gazette|manual|portal|ngoab|certificate|constitution|policy|payment)\b",
    r"নিবন্ধন", r"নবায়ন", r"ফরম", r"\bফি\b", r"আবেদন", r"কীভাবে", r"কিভাবে", r"প্রক্রিয়া", r"ধাপ", r"আইন", r"বিধি",
    r"গেজেট", r"লগইন", r"পাসওয়ার্ড", r"সনদ", r"পোর্টাল", r"নীতিমালা",
    r"\b(kivabe|kibhabe|kemne|niyom|nibondhon|nobayon|abedon|fee|login|password|form|sonod)\b",
    r"\bfd-?\d", r"\bngoab\b",
)
_DOMAIN_TERM = _rx(r"\bfd-?\d", r"\bngoab\b", r"e-service", r"নিবন্ধন", r"নবায়ন", r"ফরম", r"\bnibondhon\b", r"\bnobayon\b",
                   r"\bregist(er|ration)\b", r"\brenew\w*", r"\bfees?\b", r"\bform\b", r"\bফি\b")

# ---- web research ------------------------------------------------------------------------------------------
_WEB_STRONG = _rx(
    r"\bsearch (the )?(web|internet|online)\b", r"\b(look|find|google) (it )?(up )?(online|on the (web|internet))\b",
    r"\bgoogle\b", r"\bweb ?search\b", r"\bon the (web|internet)\b", r"\bnews\b", r"\bwikipedia\b", r"\bwebsite of\b",
    r"ইন্টারনেট", r"গুগল", r"ওয়েব", r"সংবাদ", r"খবর", r"অনলাইনে খুঁজ",
    r"\b(khobor|shongbad|songbad|internet e|google e)\b",
)
_WEB_WEAK = _rx(
    r"\b(latest|current|currently|recent|recently|today|tonight|now|weather|forecast|exchange rate|stock price|price of|"
    r"who is|who was|capital of|population of)\b",
    r"সর্বশেষ", r"আজকের", r"বর্তমান", r"আবহাওয়া", r"\b(ajker|ekhon|shorboshesh|abohawa)\b",
)
_WEATHER = _rx(r"\b(weather|forecast|rainfall|temperature|humidity|wind|heatwave|heat wave|field visit|relief distribution)\b", r"\b(abohawa|bristi|gorom|tapmatra)\b")


@dataclass
class IntentDecision:
    intent: str
    confidence: float
    reasons: list[str] = field(default_factory=list)
    signals: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {"intent": self.intent, "confidence": round(self.confidence, 2), "reasons": self.reasons}


def _hits(rx: re.Pattern, text: str) -> int:
    return len({m.group(0).lower() for m in rx.finditer(text)})


class IntentClassifier:
    """`parse_fn(text) -> Composer parse_only dict` (no DB access); None when analytics is not running."""

    ANALYTICS_THRESHOLD = 0.5

    def __init__(self, parse_fn: Callable[[str], dict] | None = None):
        self.parse_fn = parse_fn

    # -- analytics evidence from the real parser --------------------------------------------------------------
    def _parser_signal(self, text: str) -> tuple[float, dict]:
        if self.parse_fn is None:
            return 0.0, {}
        try:
            parsed = self.parse_fn(text)
        except Exception:
            return 0.0, {}
        spec = parsed.get("spec", {}) or {}
        tokens = [t for t in parsed.get("echo", []) if t.get("kind") != "stop"] or parsed.get("echo", [])
        unknown = len(spec.get("unknown_words", []) or [])
        unk_ratio = unknown / max(1, len(tokens))
        mode = spec.get("mode")
        kinds = {c.get("kind") for c in parsed.get("chips", [])}
        info = {"mode": mode, "unknown_ratio": round(unk_ratio, 2), "filters": len(spec.get("filters", []) or []),
                "chip_kinds": sorted(k for k in kinds if k)}
        structured = mode in ("group", "kpi", "overview", "pivot") or bool(kinds & {"agg", "group"})
        if structured and unk_ratio <= 0.5:
            return 0.55, info
        return 0.0, info

    def classify(self, query: str) -> IntentDecision:
        q = (query or "").strip()
        reasons: list[str] = []

        if _URL.search(q):
            return IntentDecision(INTENT_WEB, 0.95, ["the message contains a URL to read"])

        if classify_smalltalk(q) is not None:
            return IntentDecision(INTENT_SMALLTALK, 0.99, ["greeting / small talk"])

        web_strong = _hits(_WEB_STRONG, q)
        stat_hits = _hits(_STAT, q)
        know_hits = _hits(_KNOW, q)
        domain = bool(_DOMAIN_TERM.search(q))

        if web_strong:
            return IntentDecision(INTENT_WEB, 0.85, ["explicit web / news request"], {"web_strong": web_strong})

        weather_hits = _hits(_WEATHER, q)
        if weather_hits and not stat_hits:
            return IntentDecision(INTENT_WEATHER, 0.9, ["weather or field-operations weather request"], {"weather_hits": weather_hits})

        parse_text = bridge_banglish(q)                       # Banglish -> vocabulary the analytics parser knows
        parser_score, info = self._parser_signal(parse_text)
        score = parser_score
        if parser_score:
            reasons.append("the analytics parser built a structured report from the question")
        elif info.get("mode") == "list" and info.get("filters") and info.get("unknown_ratio", 1) == 0 and stat_hits:
            score += 0.4
            reasons.append("a filtered list the analytics parser fully understands")
        if stat_hits:
            score += 0.35 if stat_hits >= 2 else 0.25
            reasons.append(f"{stat_hits} statistical cue(s)")
        if know_hits and not parser_score:
            score -= 0.3 * min(know_hits, 2)
        signals = {"stat_hits": stat_hits, "knowledge_hits": know_hits, "parser": info, "score": round(score, 2)}

        if score >= self.ANALYTICS_THRESHOLD:
            return IntentDecision(INTENT_ANALYTICS, min(1.0, score), reasons, signals)

        if _hits(_WEB_WEAK, q) and not domain and not know_hits:
            return IntentDecision(INTENT_WEB, 0.65, ["time-sensitive / external-world question, no NGOAB portal terms"], signals)

        if know_hits or domain:
            reasons = ["NGOAB portal / legal terms"]
            conf = 0.8
        else:
            reasons = ["default: general NGO question -> knowledge base"]
            conf = 0.5
        return IntentDecision(INTENT_KNOWLEDGE, conf, reasons, signals)
