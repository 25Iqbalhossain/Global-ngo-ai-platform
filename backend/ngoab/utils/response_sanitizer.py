import re

# Matches the system "[Response stopped ... continue for the rest.]" notice
# wherever it appears (the model sometimes parrots it from memory, even
# multiple times). Tolerant of minor wording/whitespace/case variations so a
# leaked or duplicated copy is always removed.
_TRUNCATION_NOTICE_PATTERN = re.compile(
    r"\[\s*response stopped[^\]]*?(?:output limit|continue for the rest)[^\]]*?\]",
    re.IGNORECASE | re.DOTALL,
)

# ---------------------------------------------------------------------------
# Robotic disclaimer patterns — removed from the END of LLM responses.
# These phrases make the assistant sound unnatural and expose internal
# implementation details ("retrieved context", "provided documentation").
# Patterns are anchored to the end of the cleaned text or appear as complete
# sentences within the last 300 characters of the response.
# ---------------------------------------------------------------------------
_DISCLAIMER_PATTERNS: list[re.Pattern] = [
    # "Please note that..."
    re.compile(
        r"\s*Please note that[^.!?\n]*[.!?]?",
        re.IGNORECASE,
    ),
    # "Based on the provided (context|documentation|information)..."
    re.compile(
        r"\s*Based on the provided[^.!?\n]*[.!?]?",
        re.IGNORECASE,
    ),
    # "Based on the (retrieved|available) (context|documentation|information)..."
    re.compile(
        r"\s*Based on the (?:retrieved|available)[^.!?\n]*[.!?]?",
        re.IGNORECASE,
    ),
    # "According to the (retrieved|provided) (context|documentation)..."
    re.compile(
        r"\s*According to the (?:retrieved|provided)[^.!?\n]*[.!?]?",
        re.IGNORECASE,
    ),
    # "If any step is not described..."
    re.compile(
        r"\s*If any step[^.!?\n]*(?:not (?:described|available|mentioned|provided))[^.!?\n]*[.!?]?",
        re.IGNORECASE,
    ),
    # "If (a step|information|detail) is not (available|mentioned) in the..."
    re.compile(
        r"\s*If (?:a |the )?(?:step|information|detail|data)[^.!?\n]*not (?:available|mentioned|provided|described)[^.!?\n]*[.!?]?",
        re.IGNORECASE,
    ),
    # "These steps are based on the information provided in the documentation."
    re.compile(
        r"\s*These steps are based on[^.!?\n]*[.!?]?",
        re.IGNORECASE,
    ),
    # "Note: The above (steps|information)..."
    re.compile(
        r"\s*Note:\s*The above[^.!?\n]*[.!?]?",
        re.IGNORECASE,
    ),
]


def strip_truncation_notice(text: str) -> str:
    """Remove any embedded '[Response stopped ...]' notices from text.

    Used to keep the notice out of persisted memory (so the model can't learn
    to parrot it) and to collapse accidental duplicates in the final output.
    """
    if not isinstance(text, str) or not text:
        return text or ""
    cleaned = _TRUNCATION_NOTICE_PATTERN.sub("", text)
    # Collapse the blank lines left behind by a removed notice.
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def strip_disclaimers(text: str) -> str:
    """Remove robotic disclaimer sentences from LLM output.

    Strips trailing or embedded phrases like:
    - "Please note that these steps are based on the information provided..."
    - "Based on the provided documentation..."
    - "If any step is not described, it is not available in the provided context."
    - "According to the retrieved context..."

    These make the assistant sound unnatural and expose internal details.
    Only removes complete sentences; does not strip partial matches mid-answer.
    """
    if not isinstance(text, str) or not text:
        return text or ""

    cleaned = text
    for pattern in _DISCLAIMER_PATTERNS:
        cleaned = pattern.sub("", cleaned)

    # Collapse multiple blank lines that might be left behind
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()

_CODE_FENCE_PATTERN = re.compile(r"```[\s\S]*?```")
_INLINE_CODE_PATTERN = re.compile(r"`[^`\n]+`")
_URL_PATTERN = re.compile(r"(?:(?:https?://)|(?:www\.))[^\s<>()*]+", re.IGNORECASE)
_EMAIL_PATTERN = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
_WINDOWS_PATH_PATTERN = re.compile(
    r"\b[A-Za-z]:\\(?:[^\\/:*?\"<>|\r\n]+\\)*[^\\/:*?\"<>|\r\n]*"
)
_UNIX_PATH_PATTERN = re.compile(r"(?<!\w)(?:/[A-Za-z0-9._-]+)+/?")
_DOUBLE_ASTERISK_PATTERN = re.compile(r"(?<!\*)\*\*(?=\S)(.+?)(?<=\S)\*\*(?!\*)")
_SINGLE_ASTERISK_PATTERN = re.compile(r"(?<!\*)\*(?=\S)(.+?)(?<=\S)\*(?!\*)")
_LINE_BULLET_PATTERN = re.compile(r"(?m)^[ \t]*\*+[ \t]+")
_STANDALONE_ASTERISK_PATTERN = re.compile(r"(^|\s)\*+(?=\s|$)")
_SPACE_BEFORE_PUNCTUATION_PATTERN = re.compile(r"[ \t]+([,.;:!?])")
_TABLE_SEPARATOR_PATTERN = re.compile(r"^\s*\|?(?:\s*:?-{2,}:?\s*\|)+\s*:?-{2,}:?\s*\|?\s*$")
_PLACEHOLDER_TEMPLATE = "__OB_PROTECTED_{index}__"
_PROTECTED_PATTERNS = (
    _CODE_FENCE_PATTERN,
    _INLINE_CODE_PATTERN,
    _URL_PATTERN,
    _EMAIL_PATTERN,
    _WINDOWS_PATH_PATTERN,
    _UNIX_PATH_PATTERN,
)


def sanitize_chat_response(text: str) -> str:
    if not isinstance(text, str):
        return ""

    working = text.replace("\r\n", "\n").replace("\r", "\n").replace("\u00a0", " ")
    working = strip_truncation_notice(working)
    # Strip robotic disclaimers before further processing so they can't
    # survive as partial fragments through the markdown-stripping pass.
    working = strip_disclaimers(working)
    if not working.strip():
        return ""

    protected_segments: list[str] = []

    def protect(match: re.Match[str]) -> str:
        protected_segments.append(match.group(0))
        return _PLACEHOLDER_TEMPLATE.format(index=len(protected_segments) - 1)

    for pattern in _PROTECTED_PATTERNS:
        working = pattern.sub(protect, working)

    working = re.sub(r"\\(?=[*_`])", "", working)

    previous = None
    while previous != working:
        previous = working
        working = _DOUBLE_ASTERISK_PATTERN.sub(r"\1", working)
        working = _SINGLE_ASTERISK_PATTERN.sub(r"\1", working)

    working = _LINE_BULLET_PATTERN.sub("", working)
    working = _STANDALONE_ASTERISK_PATTERN.sub(r"\1", working)
    working = working.replace("\\", "")
    working = _normalize_table_artifacts(working)
    working = working.replace("|", " ")
    working = _SPACE_BEFORE_PUNCTUATION_PATTERN.sub(r"\1", working)

    normalized_lines: list[str] = []
    saw_blank = False
    for raw_line in working.split("\n"):
        line = re.sub(r"[ \t]+", " ", raw_line).strip()
        if not line:
            if normalized_lines and not saw_blank:
                normalized_lines.append("")
            saw_blank = True
            continue

        normalized_lines.append(line)
        saw_blank = False

    sanitized = "\n".join(normalized_lines).strip()

    for index, segment in enumerate(protected_segments):
        sanitized = sanitized.replace(_PLACEHOLDER_TEMPLATE.format(index=index), segment)

    return sanitized


def _normalize_table_artifacts(text: str) -> str:
    normalized_lines: list[str] = []
    for raw_line in text.split("\n"):
        stripped = raw_line.strip()
        if not stripped:
            normalized_lines.append(raw_line)
            continue

        if _TABLE_SEPARATOR_PATTERN.match(stripped):
            continue

        if stripped.count("|") >= 2:
            cells = [cell.strip() for cell in stripped.strip("|").split("|")]
            cells = [cell for cell in cells if cell]
            if cells:
                normalized_lines.append("; ".join(cells))
                continue

        normalized_lines.append(raw_line)

    return "\n".join(normalized_lines)


# Characters that may begin a markdown span we don't want to flush half of.
# If the tail of the buffer contains an unmatched one of these, we hold the
# text from that point back until the rest of the span arrives.
_HOLD_BACK_CHARS = ("*", "`", "\\", "|", "[")


class StreamingSanitizer:
    """Sanitize an LLM token stream without splitting markdown spans.

    Per-chunk sanitization is unsafe: a span like ``**Bangladesh**`` can be
    delivered across several chunks (``**Bang`` ... ``ladesh**``), so a regex
    run on a single chunk can't see the matching ``**`` and leaves the
    asterisks in. This class buffers text and only releases pieces whose
    markdown markers are balanced, holding everything else back until the
    markers close. Call :meth:`feed` for each raw chunk and :meth:`flush`
    once at the end.

    Pieces are released at a newline, or (to cut time-to-first-text on long
    lines) at a sentence end once the current line is long enough. Because
    sanitize_chat_response() strips whitespace, the separator that was
    between two released pieces (space / newline / blank line) is re-added
    here, so the client can simply concatenate what it receives.
    """

    # Start releasing mid-line only after this many buffered characters.
    EARLY_FLUSH_MIN_CHARS = 40
    _SENTENCE_END = re.compile(r"[.!?\u0964\u0965]\s")

    def __init__(self) -> None:
        self._pending = ""
        self._emitted = False
        self._sep = ""

    def _sentence_cut(self) -> int:
        """Cut index just after the last safe sentence end, or 0."""
        text = self._pending
        if len(text) < self.EARLY_FLUSH_MIN_CHARS or "|" in text:
            return 0
        cut = 0
        for m in self._SENTENCE_END.finditer(text):
            if _has_open_span(text[: m.end()]):
                continue
            cut = m.end()
        return cut

    def _emittable_prefix(self) -> int:
        """Length of the leading portion of ``self._pending`` safe to emit.

        Whole lines (up to and including a newline) whose markdown markers are
        balanced are released first. If no such line exists yet, a long line
        may be released at a sentence end instead. A span is never cut.
        """
        cut = 0
        search_from = 0
        while True:
            nl = self._pending.find("\n", search_from)
            if nl == -1:
                break
            candidate = self._pending[: nl + 1]
            if _has_open_span(candidate):
                search_from = nl + 1
                continue
            cut = nl + 1
            search_from = nl + 1
        if cut > 0:
            return cut
        return self._sentence_cut()

    def _emit(self, emit_raw: str) -> str:
        cleaned = sanitize_chat_response(emit_raw)
        if emit_raw.endswith("\n\n"):
            trailing = "\n\n"
        elif emit_raw.endswith("\n"):
            trailing = "\n"
        elif emit_raw[-1:].isspace():
            trailing = " "
        else:
            trailing = ""
        if not cleaned:
            # Blank / removed text: remember a paragraph break if there was one.
            newlines = emit_raw.count("\n")
            if newlines:
                if newlines >= 2 or self._sep.endswith("\n"):
                    self._sep = "\n\n"
                else:
                    self._sep = "\n"
            elif trailing and not self._sep:
                self._sep = trailing
            return ""
        prefix = self._sep if self._emitted else ""
        self._emitted = True
        self._sep = trailing
        return prefix + cleaned

    def feed(self, chunk: str) -> str:
        """Add a raw chunk; return any sanitized text ready to emit (maybe '')."""
        if not chunk:
            return ""
        self._pending += chunk
        cut = self._emittable_prefix()
        if cut <= 0:
            return ""
        emit_raw = self._pending[:cut]
        self._pending = self._pending[cut:]
        return self._emit(emit_raw)

    def flush(self) -> str:
        """Return sanitized text for whatever remains buffered."""
        remaining = self._pending
        self._pending = ""
        if not remaining.strip():
            return ""
        return self._emit(remaining)


def _has_open_span(text: str) -> bool:
    """Heuristic: does ``text`` end inside an unclosed markdown span?"""
    # Odd count of '*' suggests an unclosed bold/italic marker.
    if text.count("*") % 2 == 1:
        return True
    if text.count("`") % 2 == 1:
        return True
    # A dangling escape or table/link opener at the very end.
    stripped = text.rstrip()
    if stripped.endswith(("\\", "[")):
        return True
    return False