"""What the application says to people, in their language.

The code says everything in English: `say("Closed task #{number}: {title}", number=7, title="…")`. The result is an
ordinary text in English, and that is what the logs, the tests and the model get. It also remembers its pattern and its
values. Whoever writes an answer for a person can say it once more in the language of that person, even if it was stored
in the meantime and somebody else had caused it.

The pattern is the key to the translations in app/words. If it depends on a number, it has several forms:
`say("{count} task | {count} tasks", count=3)`.
"""

import re
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date
from functools import cache
from importlib import import_module
from string import Formatter
from typing import Any, Literal, Self, get_args

Language = Literal["en", "ru", "uz"]
LANGUAGES: tuple[Language, ...] = get_args(Language)

# Who is going to read what is being written now: the person behind the request.
reader: ContextVar[Language] = ContextVar("reader", default="en")

_NO_BREAK = "\u00a0"


@contextmanager
def reading_in(language: Language) -> Iterator[None]:
    """What is written meanwhile is for somebody else, such as the language model, which gets everything in English."""
    token = reader.set(language)
    try:
        yield
    finally:
        reader.reset(token)


class Sentence(str):
    """A text in English that can be said in other languages."""

    pattern: str
    values: Mapping[str, Any]

    def __new__(cls, pattern: str, values: Mapping[str, Any], text: str | None = None) -> Self:
        sentence = super().__new__(cls, _fill(pattern, values, "en") if text is None else text)
        sentence.pattern = pattern
        sentence.values = values
        return sentence

    def in_(self, language: Language) -> str:
        if language == "en":
            return str(self)
        pattern = words_of(language).get(self.pattern)
        if pattern is None:
            # Without words of its own, only the values change. Otherwise it is from a former version, and rather
            # all in English than half of it.
            if _has_words(self.pattern):
                return str(self)
            pattern = self.pattern
        return _fill(pattern, self.values, language)

    def __str__(self) -> str:
        return str.__str__(self)

    # It never changes, so a copy can be the same one.
    def __copy__(self) -> Self:
        return self

    def __deepcopy__(self, _: Any) -> Self:
        return self

    def __reduce__(self) -> tuple[Any, ...]:
        return type(self), (self.pattern, dict(self.values), str(self))


def say(pattern: str, /, **values: Any) -> Sentence:
    """`values` can be texts, numbers, days, lists of them, and other sentences."""
    return Sentence(pattern, values)


def told(value: Any) -> Any:
    """For the person who is going to read it. What is not a sentence of ours, people have written themselves."""
    return value.in_(reader.get()) if isinstance(value, Sentence) else value


def told_throughout(value: Any) -> Any:
    """The same for everything inside of an object or a list."""
    match value:
        case dict():
            return {key: told_throughout(part) for key, part in value.items()}
        case list() | tuple():
            return [told_throughout(part) for part in value]
        case _:
            return told(value)


@cache
def words_of(language: Language) -> Mapping[str, str]:
    """By their pattern in English. Loaded when somebody reads in this language for the first time."""
    words: Mapping[str, str] = {} if language == "en" else import_module(f"app.words.{language}").WORDS
    return words


def patterns_with(text: str, language: Language) -> list[str]:
    """What somebody can mean who looks for words that they have read in their language."""
    wanted = text.casefold()
    return [pattern for pattern, said in words_of(language).items() if wanted in _VALUE.sub("…", said).casefold()]


_VALUE = re.compile(r"\{[^{}]*\}")


def preferred_language(accepted: str | None) -> Language:
    """The first language of an Accept-Language header that we speak, else English. The pages choose in the same way."""
    wanted = []
    for entry in (accepted or "").lower().split(","):
        tag, *parameters = (part.strip() for part in entry.split(";"))
        weights = [parameter[2:] for parameter in parameters if parameter.startswith("q=")]
        try:
            weight = float(weights[0]) if weights else 1.0
        except ValueError:
            weight = 0.0
        if weight > 0:
            wanted.append((weight, tag.split("-")[0]))
    # Sorting keeps the order of those with the same weight.
    spoken = (tag for _, tag in sorted(wanted, key=lambda entry: -entry[0]))
    return next((language for tag in spoken for language in LANGUAGES if tag == language), "en")


# --- Storing -----------------------------------------------------------------


def pack(value: Any) -> Any:
    """As JSON, with everything that is needed to say it in another language later."""
    match value:
        case Sentence():
            return {"text": str(value), "pattern": value.pattern, "values": pack(dict(value.values))}
        case dict():
            return {key: pack(part) for key, part in value.items()}
        case list() | tuple():
            return [pack(part) for part in value]
        case date():
            return {"day": value.isoformat()}
        case None | bool() | int() | float():
            return value
        case _:
            return str(value)


def unpack(value: Any) -> Any:
    match value:
        case {"text": str(text), "pattern": str(pattern), "values": dict(values)}:
            return Sentence(pattern, unpack(values), text)
        case {"day": str(day)} if len(value) == 1:
            return date.fromisoformat(day)
        case dict():
            return {key: unpack(part) for key, part in value.items()}
        case list():
            return [unpack(part) for part in value]
        case _:
            return value


# --- Filling in the values ---------------------------------------------------


class _Speaker(Formatter):
    def __init__(self, language: Language) -> None:
        self.language = language

    def format_field(self, value: Any, format_spec: str) -> str:
        match value:
            case Sentence():
                return value.in_(self.language)
            case list() | tuple():
                return self._listed([self.format_field(part, "") for part in value], format_spec)
            case date():
                return _day(value, format_spec, self.language)
            case None:
                return ""
            case int() if format_spec == ",":
                grouped = f"{value:,}"
                return grouped if self.language == "en" else grouped.replace(",", _NO_BREAK)
            case _:
                return format(str(value), "")

    def _listed(self, parts: list[str], last: str) -> str:
        """ "a, b, c". With `{names:or}` "a, b or c", with `{names:;}` "a; b; c", and with `{names:lines}` in lines."""
        if last != "or" or len(parts) < 2:
            return {";": "; ", "lines": "\n"}.get(last, ", ").join(parts)
        either = {"en": "or", "ru": "или", "uz": "yoki"}[self.language]
        return f"{', '.join(parts[:-1])} {either} {parts[-1]}"


_SPEAKERS: dict[Language, _Speaker] = {language: _Speaker(language) for language in LANGUAGES}


def _fill(pattern: str, values: Mapping[str, Any], language: Language) -> str:
    if " | " in pattern:
        pattern = pattern.split(" | ")[_form(values["count"], language)]
    # Something that people have written may contain braces, but never the pattern of a sentence without values.
    return _SPEAKERS[language].vformat(pattern, (), values) if values else pattern.replace("{{", "{").replace("}}", "}")


def _form(count: int, language: Language) -> int:
    """Which form a number needs: 1 задача, 2 задачи, 5 задач. Uzbek has only one: 1 ta vazifa, 5 ta vazifa."""
    if language == "uz":
        return 0
    if language == "en":
        return 0 if count == 1 else 1
    ones, tens = count % 10, count % 100
    if ones == 1 and tens != 11:
        return 0
    return 1 if ones in (2, 3, 4) and tens not in (12, 13, 14) else 2


def _has_words(pattern: str) -> bool:
    return any(character.isalpha() for literal, *_ in Formatter().parse(pattern) for character in literal)


# --- Days --------------------------------------------------------------------

_WEEKDAYS: dict[Language, tuple[str, ...]] = {
    "en": ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"),
    "ru": ("пн", "вт", "ср", "чт", "пт", "сб", "вс"),
    "uz": ("dushanba", "seshanba", "chorshanba", "payshanba", "juma", "shanba", "yakshanba"),
}
# fmt: off
_MONTHS: dict[Language, tuple[str, ...]] = {
    "en": ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"),
    "ru": ("янв.", "февр.", "мар.", "апр.", "мая", "июн.", "июл.", "авг.", "сент.", "окт.", "нояб.", "дек."),
    "uz": ("yanvar", "fevral", "mart", "aprel", "may", "iyun", "iyul", "avgust", "sentabr", "oktabr", "noyabr",
           "dekabr"),
}
# fmt: on


def _day(value: date, style: str, language: Language) -> str:
    """`{day}` is "Mar 3, 2026", `{day:short}` "Mar 3" and `{day:full}` "Tue, Mar 3, 2026"."""
    month = _MONTHS[language][value.month - 1]
    text = {"en": f"{month} {value.day}", "ru": f"{value.day} {month}", "uz": f"{value.day}-{month}"}[language]
    if style != "short":
        text += {"en": f", {value.year}", "ru": f" {value.year} г.", "uz": f", {value.year}"}[language]
    return f"{_WEEKDAYS[language][value.weekday()]}, {text}" if style == "full" else text
