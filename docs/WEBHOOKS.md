# Webhooks

A workflow can tell another system that something has happened: Zapier, n8n, or a script of your own. This is what arrives there, and how to make sure that it really came from Ops Assistant.

## What arrives

A `POST` request with JSON. `data` holds what was filled in under "Call another system" in the editor of the workflow. Everything in it is text.

```json
{
  "id": "0f6d2f0e-6a0b-4c86-9a3e-5a5f6e0b7f11",
  "workflow": "New client onboarding",
  "run_id": "5a1a7e0c-0a4e-4a52-8f0e-2f7f3a1b9c22",
  "step": "Tell the billing system",
  "started_by": "Priya Raman",
  "data": { "client": "Harbor Dental Group", "start": "2026-01-15" }
}
```

| Header | |
| --- | --- |
| `X-Ops-Delivery` | The same as `id`. It stays the same when a delivery is repeated. |
| `X-Ops-Signature` | `t=1767225600,v1=5257a869…`: the time in Unix seconds, and the signature |
| `User-Agent` | `OpsAssistant-Workflows/1.0` |

## Check the signature

Anybody who learns your address can send something to it. Only Ops Assistant knows the secret of the workflow. It is shown once, when the workflow is saved for the first time, and begins with `whsec_`. If you do not have it, create a new one in the editor of the workflow. The old one stops working at that moment.

The signature is an HMAC with SHA-256 over the time, a full stop, and the body. Use the body exactly as it arrived: parsed and written again, it is no longer the same.

Python:

```python
import hashlib
import hmac
import time


def is_genuine(secret: str, signature: str, body: bytes, tolerance_seconds: int = 300) -> bool:
    """`signature` is the header X-Ops-Signature."""
    try:
        parts = dict(part.split("=", 1) for part in signature.split(","))
        sent_at = int(parts["t"])
    except (KeyError, ValueError):
        return False
    expected = hmac.new(secret.encode(), f"{sent_at}.".encode() + body, hashlib.sha256).hexdigest()
    is_ours = hmac.compare_digest(expected.encode(), parts.get("v1", "").encode())
    return is_ours and abs(time.time() - sent_at) <= tolerance_seconds
```

Node.js:

```js
import { createHmac, timingSafeEqual } from "node:crypto";

/** `signature` is the header X-Ops-Signature, `body` a Buffer. */
export function isGenuine(secret, signature, body, toleranceSeconds = 300) {
  const { t, v1 = "" } = Object.fromEntries(signature.split(",").map((part) => part.split("=", 2)));
  const expected = createHmac("sha256", secret).update(`${t}.`).update(body).digest();
  const received = Buffer.from(v1, "hex");
  return (
    received.length === expected.length &&
    timingSafeEqual(received, expected) &&
    Math.abs(Date.now() / 1000 - Number(t)) <= toleranceSeconds
  );
}
```

The time limit keeps somebody from recording a request and sending it again later.

## Answer

| Your answer | What happens |
| --- | --- |
| Any 2xx | The step is done, and the workflow goes on. |
| 408, 425, 429, any 5xx, or none within 10 seconds | It is tried again after 5, 30 and 120 seconds. After the fourth attempt the run fails. |
| Anything else, also redirects | The run fails at once. Somebody can start it again from this step, on the page of the run. |

A delivery can arrive twice, for example when your answer got lost on the way. Remember the `id` of what you have already worked on, and answer with 2xx when it comes again. If your work takes longer than some seconds, answer first and work afterwards.

## What cannot be called

Only `https://` addresses on the public internet. Addresses in a private network, such as `10.0.0.5` or `localhost`, are refused when the workflow is saved and again when it runs. For tests on your own computer, set `WEBHOOK_ALLOW_PRIVATE_HOSTS=true` in `.env`. In production, the application does not start with it.
