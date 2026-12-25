"""Nobody replaces what they have not seen.

Whoever opens something to change it gets its fingerprint, and sends that back with the
change. If a colleague has saved something else meanwhile, the change is refused.
"""

import hashlib
import json
from typing import Annotated, Any

from pydantic import StringConstraints

from app.core.errors import Conflict
from app.core.language import say

Basis = Annotated[str, StringConstraints(max_length=64)]


def basis_of(content: Any) -> str:
    return hashlib.sha256(json.dumps(content, sort_keys=True, default=str).encode()).hexdigest()


def require_basis(basis: str, content: Any) -> None:
    if basis != basis_of(content):
        raise Conflict(say("Somebody else has saved something else since you began."), code="overtaken")
