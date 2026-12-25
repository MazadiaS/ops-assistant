"""The code in the documentation works. It is taken from there and run."""

import json
import re
import shutil
import subprocess
import time
from collections.abc import Callable
from pathlib import Path

import pytest

from app.core.config import get_settings
from app.core.security import sign_webhook
from app.services import workflow_engine

DOCS = Path(__file__).parents[2] / "docs"
WEBHOOKS = (DOCS / "WEBHOOKS.md").read_text()
SECRET = "whsec_only-for-this-test"
BODY = '{"data": {"client": "Müller & Söhne"}}'.encode()

Check = Callable[[str, bytes], bool]


def sample(language: str) -> str:
    (code,) = re.findall(rf"```{language}\n(.*?)```", WEBHOOKS, re.DOTALL)
    return str(code)


def in_python(signature: str, body: bytes) -> bool:
    scope: dict[str, Callable[..., bool]] = {}
    exec(sample("python"), scope)
    return scope["is_genuine"](SECRET, signature, body)


def in_node(signature: str, body: bytes) -> bool:
    call = f"isGenuine({json.dumps(SECRET)}, {json.dumps(signature)}, Buffer.from({json.dumps(body.hex())}, 'hex'))"
    code = f"{sample('js')}\nprocess.stdout.write(String({call}));"
    done = subprocess.run(
        [shutil.which("node") or "node", "--input-type=module", "-e", code], capture_output=True, text=True, check=True
    )
    return {"true": True, "false": False}[done.stdout]


@pytest.mark.parametrize(
    "check", [in_python, pytest.param(in_node, marks=pytest.mark.skipif(not shutil.which("node"), reason="no Node.js"))]
)
def test_checking_a_signature_as_documented(check: Check) -> None:
    now = int(time.time())
    genuine = sign_webhook(SECRET, now, BODY)
    assert check(genuine, BODY)
    assert not check(genuine, BODY + b" "), "changed on the way"
    assert not check(sign_webhook("whsec_another", now, BODY), BODY), "somebody else"
    assert not check(sign_webhook(SECRET, now - 600, BODY), BODY), "recorded and sent again"
    assert not check(genuine.replace(f"t={now}", f"t={now + 1}"), BODY), "with another time"
    for nonsense in ("", "t=1", "v1=abc", "t=x,v1=", f"t={now}", f"t={now},v1=é", "=,=,"):
        assert not check(nonsense, BODY), nonsense


def test_the_numbers_in_the_documentation() -> None:
    settings = get_settings()
    assert f"none within {settings.webhook_timeout_seconds:.0f} seconds" in WEBHOOKS
    assert settings.workflow_step_attempts == 4
    assert workflow_engine._BACKOFF[: settings.workflow_step_attempts - 1] == (5, 30, 120)
    assert "after 5, 30 and 120 seconds. After the fourth attempt" in WEBHOOKS
