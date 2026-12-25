"""What makes a password too easy to guess.

The length is checked in the schemas. This is about what somebody tries first: the passwords that turn
up in every leak, the same with a year at the end, and names that everybody in the company knows.

common_passwords.txt.gz holds the 10,000 most common passwords and the long ones among the 100,000 most
common, from SecLists (https://github.com/danielmiessler/SecLists, MIT licence, © 2018 Daniel Miessler).
"""

import gzip
import re
from functools import lru_cache
from pathlib import Path

from app.core.errors import InvalidInput
from app.core.language import say

_LIST = Path(__file__).with_name("common_passwords.txt.gz")
_ENDING = re.compile(r"[\d\W_]+$")
# Fewer different characters than this are a pattern: 1111111111, abababab12.
_MIN_DIFFERENT = 5
# How much has to be left when everything well known has been taken out.
_MIN_OWN = 6


@lru_cache
def _common() -> frozenset[str]:
    return frozenset(gzip.decompress(_LIST.read_bytes()).decode().splitlines())


def is_easy_to_guess(password: str, *known: str) -> bool:
    """`known` is what others know about the person: their name, their email address, the company."""
    plain = password.casefold()
    # Said twice, it is still the same word.
    words = {word for word in re.split(r"[\d\W_]+", plain) if word}
    if len(set(plain)) < _MIN_DIFFERENT or not words or {plain, _ENDING.sub("", plain)} & _common():
        return True
    if len(words) == 1 and words <= _common():
        return True
    own = plain
    for part in sorted({part for text in known for part in re.split(r"[\W_]+", text.casefold())}, key=len)[::-1]:
        if len(part) >= 3:
            own = own.replace(part, "")
    return own != plain and len(_ENDING.sub("", own)) < _MIN_OWN


def require_good_password(password: str, *known: str) -> None:
    if is_easy_to_guess(password, *known):
        raise InvalidInput(
            say("This password is easy to guess. Take a few words that have nothing to do with each other."),
            code="weak_password",
        )
