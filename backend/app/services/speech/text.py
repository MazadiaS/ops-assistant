"""From written answers to spoken ones, and from spoken words to decisions."""

import re

from app.core.language import Language

# --- Speaking ----------------------------------------------------------------

_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_ADDRESS = re.compile(r"\b(?:https?://|www\.)\S+")
_TASK = re.compile(r"\b(?P<word>tasks?|tickets?|numbers?)\s+#(?=\d)", re.IGNORECASE)
_LINE_START = re.compile(r"^\s*(?:#{1,6}\s+|>\s?|[-*+•]\s+|\d{1,2}[.)]\s+)", re.MULTILINE)
_EMPHASIS = re.compile(r"(\*\*|__|~~|`+)")
_SINGLE = re.compile(r"(?<!\w)[*_](?=\S)|(?<=\S)[*_](?!\w)")
_TABLE_LINE = re.compile(r"^\s*\|?[\s:|-]+\|?\s*$", re.MULTILINE)
# Pictures and symbols that voices read out as "smiling face with ...".
_SYMBOLS = re.compile("[\u2190-\u2bff\u3030\ufe0f\U0001f000-\U0001faff]")


def speakable(text: str) -> str:
    """Without everything that only makes sense on a screen."""
    text = _LINK.sub(r"\1", text)
    text = _ADDRESS.sub("the link on your screen", text)
    text = _TABLE_LINE.sub("", text)
    text = _LINE_START.sub("", text)
    text = _TASK.sub(r"\g<word> ", text)
    text = re.sub(r"#(?=\d)", "task ", text)
    text = _SINGLE.sub("", _EMPHASIS.sub("", text))
    text = _SYMBOLS.sub("", text).replace("|", ", ")
    # Some voices take words in square brackets as stage directions.
    text = re.sub(r"[\[\]<>{}]", " ", text)
    return re.sub(r"\s+([,.;:!?])", r"\1", " ".join(text.split()))


_END = re.compile(r"[.!?…]+[\"”’')\]]*(?=\s)|\n+")
_CLAUSE = re.compile(r"[,;:–—](?=\s)")
# Abbreviations, initials, and the numbers of a list.
_NOT_AN_END = re.compile(
    r"(?:(?:^|[\s(])(?:Dr|Mr|Mrs|Ms|St|No|vs|approx|e\.g|i\.e|etc|Inc|Co|Ltd|Jr|Sr|[A-Z])|(?:^|\n)\s*\d{1,2})\.$"
)
# Shorter pieces sound chopped, so they wait for the next sentence.
_SHORTEST = 12
# The first piece may end at a comma, so that the voice can start early.
_FIRST_PIECE = 50


class Sentences:
    """Cuts a text that is still being written into pieces that can be read out."""

    def __init__(self) -> None:
        self._text = ""
        self._is_first = True

    def add(self, text: str) -> list[str]:
        self._text += text
        pieces: list[str] = []
        while (end := self._next_end()) is not None:
            self._take(end, pieces)
        return pieces

    def finish(self) -> list[str]:
        """Whatever is left. The text ends here, or is followed by something else, such as a search."""
        pieces: list[str] = []
        self._take(len(self._text), pieces)
        self._is_first = True
        return pieces

    def _take(self, end: int, pieces: list[str]) -> None:
        piece, self._text = speakable(self._text[:end]), self._text[end:]
        if re.search(r"\w", piece):
            self._is_first = False
            pieces.append(piece)

    def _next_end(self) -> int | None:
        for match in _END.finditer(self._text):
            before = self._text[: match.end()]
            if len(before.strip()) >= _SHORTEST and not _NOT_AN_END.search(before.rstrip("\n")):
                return match.end()
        if self._is_first and len(self._text) > _FIRST_PIECE:
            # Not inside a link, whose address must not be read out.
            for match in _CLAUSE.finditer(self._text, _FIRST_PIECE // 2):
                head = self._text[: match.end()]
                if head.count("[") == head.count("]") and head.count("(") == head.count(")"):
                    return match.end()
        return None


# --- Understanding -----------------------------------------------------------

# “Yes”, “go ahead”, and both together: “yeah, sure, go ahead”. Only whole sentences count. A name, a date or a “but”
# is for the assistant to understand.
_AGREE = r"yes|yeah|yep|yup|ya|sure|ok|okay|fine|absolutely|definitely|of course|alright|all right"
_GO = (
    r"(?:just )?(?:do|create|start) (?:it|that)|go ahead(?: and (?:do|create|start) (?:it|that))?|let's do (?:it|that)"
    r"|(?:i )?(?:confirm|approve)(?: it| that)?|confirmed|approved|go for it|make it so|correct|right|exactly|perfect"
    r"|(?:that's|that is) (?:right|correct|fine|good|perfect)|that works|that would be (?:great|good|perfect|nice)"
    r"|(?:sounds|looks) (?:good|great|right|fine)(?: to me)?"
)
_YES = re.compile(rf"(?:(?:{_AGREE}) )*(?:{_AGREE}|{_GO})|(?:(?:{_AGREE}) )+(?:do|you can|you may)|please do")
_REFUSE = r"no|nope|nah"
_LEAVE = (
    r"(?:don't|do not)(?: do (?:it|that))?|(?:cancel|decline|reject|forget)(?: it| that)?|stop|never ?mind"
    r"|not now|not yet|leave it|better not"
)
_NO = re.compile(rf"(?:(?:{_REFUSE}) )*(?:{_REFUSE}|{_LEAVE})")
_STOP = {
    "stop", "stop it", "stop talking", "stop stop", "be quiet", "quiet", "shut up", "enough", "that's enough",
    "that is enough", "hold on", "wait", "pause", "okay stop", "ok stop", "silence", "hush",
}  # fmt: skip
# Nobody says these just to show that they are listening.
_ORDER = re.compile(
    r"\b(?:go ahead|(?:do|create|start) (?:it|that)|please do|go for it|make it so"
    r"|(?:confirm|approve)(?: it| that)?|confirmed|approved)$"
)
# Said while somebody else is speaking, these mean "go on".
_LISTENING = {
    "mm", "mhm", "mm hmm", "mmhmm", "uh huh", "hmm", "hm", "ah", "oh", "ok", "okay", "right", "yeah", "yes", "i see",
    "got it", "sure", "good", "great", "alright", "all right", "cool", "nice",
}  # fmt: skip
# People who type can also agree in their own language.
_AGREE_RU = r"да|ага|угу|конечно|разумеется|хорошо|ладно|ок|окей|давай(?:те)?"
_GO_RU = (
    r"с?делай(?:те)?(?: это)?|созда(?:й|йте|вай|вайте)|выполн(?:и|ите|яй|яйте)|можно|можешь|можете"
    r"|подтверждаю|согласен|согласна|одобряю|верно|правильно|именно|вс[её] (?:верно|правильно|так)"
)
_LEAVE_RU = (
    r"не (?:надо|нужно|стоит|сейчас|(?:с?делай|создавай)(?:те)?)(?: этого)?|отмена|отмени(?:те)?|отклони(?:те)?"
    r"|отклоняю|стоп|пока (?:нет|не надо|не нужно)|лучше не (?:надо|стоит)|забудь(?:те)?"
)
_YES_RU = re.compile(rf"(?:(?:{_AGREE_RU}) )*(?:{_AGREE_RU}|{_GO_RU})")
_NO_RU = re.compile(rf"(?:(?:нет|неа) )*(?:нет|неа|{_LEAVE_RU})")
_AGREE_UZ = r"ha|xa|albatta|mayli|xo'p|xop|ok|okey|yaxshi|bo'ladi|bo'pti|ҳа|албатта|майли|хўп"
_GO_UZ = r"(?:shunday )?(?:qil|yarat|bajar)(?:ing)?|davom et(?:ing)?|tasdiqlayman|roziman|to'g'ri|ma'qul"
_LEAVE_UZ = (
    r"kerak emas|kerakmas|shart emas|hozir emas|keyinroq|qilma(?:ng)?|yaratma(?:ng)?|to'xta(?:ng)?"
    r"|bekor(?: qil(?:ing)?)?|rad etaman"
)
_YES_UZ = re.compile(rf"(?:(?:{_AGREE_UZ}) )*(?:{_AGREE_UZ}|{_GO_UZ})")
_NO_UZ = re.compile(rf"(?:(?:yo'q|yoq|йўқ) )*(?:yo'q|yoq|йўқ|{_LEAVE_UZ})")

# A question mark, or a thumb that points down, turns it into something else.
_PLAIN = re.compile(r"[\w\s'’‘`.,;:!…–—-]+")
_FILLER = re.compile(r"^(?:(?:um+|uh+|er+|well|so|oh|ah|hey|ну)\s+)+")
_POLITE = re.compile(r"\s+(?:please|thanks|thank you|now|пожалуйста|спасибо|iltimos|rahmat)$")
_POLITE_ANYWHERE = re.compile(
    r"\b(?:please|thanks|thank you(?: very much| so much)?|пожалуйста|спасибо|iltimos|rahmat)\b"
)


def _normal(text: str) -> str:
    # Uzbek has two letters with an apostrophe, and everybody writes it in another way.
    text = re.sub("[’‘ʻʼ`]", "'", text.lower())
    text = " ".join(re.sub(r"[^\w' ]+", " ", text).split())
    return _POLITE.sub("", _FILLER.sub("", text)) or text


def read_decision(text: str, language: Language = "en") -> bool | None:
    """A clear yes or no. Everything else, such as “yes, but make it urgent”, is None: that has to be understood.
    In Uzbek, “ha” is a yes. Elsewhere, it is somebody who laughs."""
    said = _normal(text) if _PLAIN.fullmatch(text) else ""
    forms = said, _normal(_POLITE_ANYWHERE.sub(" ", said))  # “yes, please do that”
    known = [(_YES, True), (_NO, False), (_YES_RU, True), (_NO_RU, False)]
    if language == "uz":
        known += [(_YES_UZ, True), (_NO_UZ, False)]
    return next((meant for pattern, meant in known if any(map(pattern.fullmatch, forms))), None)


def is_order(text: str) -> bool:
    """A yes that can only be meant for an action: “go ahead”, or “yes, please”, but not “okay”."""
    return bool(_ORDER.search(_normal(text)) or re.search(r"(?i)\bplease\W*$", text))


def is_stop(text: str) -> bool:
    return _normal(text) in _STOP


def is_listening_noise(text: str) -> bool:
    return _normal(text) in _LISTENING
