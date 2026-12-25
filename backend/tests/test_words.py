"""The translations: is every sentence of the server there, and does it fit?"""

import ast
import json
import re
from pathlib import Path
from string import Formatter

import pytest

from app.core.errors import AppError
from app.core.language import LANGUAGES, Language, Sentence, words_of
from app.services.workflow_engine import StepError
from app.words import ru, uz

APP = Path(__file__).parent.parent / "app"
PAGES = APP.parent.parent / "frontend" / "lib" / "words"
TRANSLATED: tuple[Language, ...] = tuple(language for language in LANGUAGES if language != "en")
FORMS = {"ru": 3, "uz": 1}


def _calls(*names: str) -> list[tuple[str, ast.Call]]:
    found = []
    for path in sorted(APP.rglob("*.py")):
        if path.parent.name != "words" and path.name != "language.py":
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in names:
                    found.append((f"{path.relative_to(APP)}:{node.lineno}", node))
    return found


def _said() -> dict[str, tuple[str, ast.Call]]:
    said = {}
    for place, call in _calls("say", "Sentence"):
        pattern = call.args[0]
        # Otherwise nobody could tell which translations are needed.
        assert isinstance(pattern, ast.Constant), f"{place}: the pattern has to be a plain text"
        assert isinstance(pattern.value, str)
        said[pattern.value] = (place, call)
    return said


SAID = _said()


def _fields(pattern: str) -> set[str]:
    return {name for _, name, _, _ in Formatter().parse(pattern) if name is not None}


def _has_words(pattern: str) -> bool:
    return any(re.search(r"[^\W\d_]", literal) for literal, *_ in Formatter().parse(pattern))


def test_the_code_has_sentences() -> None:
    assert len(SAID) > 400


@pytest.mark.parametrize("language", TRANSLATED)
def test_every_sentence_is_translated(language: Language) -> None:
    missing = {
        place: pattern
        for pattern, (place, _) in SAID.items()
        if _has_words(pattern) and pattern not in words_of(language)
    }
    assert not missing


@pytest.mark.parametrize("language", TRANSLATED)
def test_there_is_no_translation_that_nobody_needs(language: Language) -> None:
    assert not set(words_of(language)) - set(SAID)


@pytest.mark.parametrize("language", TRANSLATED)
def test_translations_keep_the_values(language: Language) -> None:
    wrong = []
    for pattern, translation in words_of(language).items():
        forms = translation.split(" | ")
        if len(forms) != (FORMS[language] if " | " in pattern else 1):
            wrong.append(f"{translation!r} has {len(forms)} forms")
        wanted = _fields(pattern.split(" | ")[0])
        wrong += [f"{form!r} has other values than {pattern!r}" for form in forms if _fields(form) != wanted]
    assert not wrong


@pytest.mark.parametrize("language", TRANSLATED)
def test_translations_end_like_the_original(language: Language) -> None:
    """A sentence stays a sentence, and what somebody can continue to write still ends with “…”."""
    wrong = []
    for pattern, translation in words_of(language).items():
        for mark in (".", "…", "?", ":"):
            # "Which one?" can also be asked for: "Уточните, кто именно."
            if pattern.endswith(mark) != translation.endswith(mark) and not (
                mark in ".?" and pattern[-1] in ".?" and translation[-1] in ".?"
            ):
                wrong.append((pattern, translation))
    assert not wrong


@pytest.mark.parametrize("language", TRANSLATED)
def test_translations_use_the_marks_of_their_language(language: Language) -> None:
    unwanted = {
        # Quotes are «…» in Russian. In Uzbek the turned comma belongs to two letters, the apostrophe stands in words.
        "ru": re.compile(r"[“”\"']|[‘’]"),
        "uz": re.compile(r"[«»\"']|(?<![oOgG])‘|(?<!\w)’|[а-яА-ЯёЁ]"),
    }[language]
    assert not [text for text in words_of(language).values() if unwanted.search(text)]


@pytest.mark.parametrize("language", TRANSLATED)
def test_a_summary_has_its_details_at_the_end(language: Language) -> None:
    """The pages take "Changed Harbor Dental: plan, status" apart at the first ": ", to tell several changes as one."""
    wrong = [
        (pattern, translation)
        for pattern, translation in words_of(language).items()
        if (details := re.search(r": \{\w+\}$", pattern))
        and not (translation.endswith(details[0]) and translation.count(": ") == pattern.count(": "))
    ]
    assert not wrong


@pytest.mark.skipif(not PAGES.exists(), reason="only the server is here")
@pytest.mark.parametrize("language", TRANSLATED)
def test_the_pages_say_it_with_the_same_words(language: Language) -> None:
    """Nobody should read two translations of one sentence, only because one comes from the server."""
    entry = re.compile(r'^  (?:("(?:[^"\\]|\\.)*")|(\w+)):\s+("(?:[^"\\]|\\.)*"),$', re.MULTILINE)
    found = entry.findall((PAGES / f"{language}.ts").read_text(encoding="utf-8"))
    pages = {json.loads(quoted) if quoted else name: json.loads(said) for quoted, name, said in found}
    server = words_of(language)
    shared = pages.keys() & server.keys()
    assert len(pages) > 900 and len(shared) > 20
    assert {text: pages[text] for text in shared} == {text: server[text] for text in shared}


def test_the_same_word_is_written_once() -> None:
    """A dictionary takes the last of two entries without a word."""
    for module in (ru, uz):
        tree = ast.parse(Path(module.__file__).read_text(encoding="utf-8"))
        keys = [
            ast.literal_eval(key) for node in ast.walk(tree) if isinstance(node, ast.Dict) for key in node.keys if key
        ]
        assert len(keys) == len(set(keys))


def test_every_value_of_a_sentence_is_given() -> None:
    wrong = []
    for pattern, (place, call) in SAID.items():
        if isinstance(call.func, ast.Name) and call.func.id == "say":
            given = {keyword.arg for keyword in call.keywords}
            # **values: what is in there can only be seen when it runs.
            if None not in given and given != _fields(pattern.split(" | ")[0]) | (
                {"count"} if " | " in pattern else set()
            ):
                wrong.append(place)
    assert not wrong


def _with_all_below(error: type[Exception]) -> set[str]:
    return {error.__name__}.union(*(_with_all_below(below) for below in error.__subclasses__()))


def test_messages_for_people_can_be_translated() -> None:
    """Whoever writes a new error message in English only is told here."""
    errors = _with_all_below(AppError) | _with_all_below(StepError) | {"UnreadableFileError"}
    plain = [
        place
        for place, call in _calls(*errors)
        # What only appears in the terminal stays in English.
        if not place.startswith(("cli.py", "demo/"))
        and call.args
        and isinstance(call.args[0], ast.Constant | ast.JoinedStr | ast.BinOp)
    ]
    assert not plain


def test_a_sentence_reads_well_in_every_language() -> None:
    task = Sentence("{count} task | {count} tasks", {"count": 3})
    assert [task.in_(language) for language in LANGUAGES] == ["3 tasks", "3 задачи", "3 ta vazifa"]
