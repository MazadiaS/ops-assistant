"""Health of the containers:  python -m app.healthcheck api|worker"""

import asyncio
import sys
import urllib.request

from redis.asyncio import Redis

from app.core.config import get_settings

WORKER_HEARTBEAT_KEY = "worker:heartbeat"


def _api() -> bool:
    with urllib.request.urlopen("http://127.0.0.1:8000/api/v1/health/live", timeout=4) as response:
        return bool(response.status == 200)


async def _worker() -> bool:
    redis = Redis.from_url(get_settings().redis_url)
    try:
        return bool(await redis.exists(WORKER_HEARTBEAT_KEY))
    finally:
        await redis.aclose()


def main() -> int:
    what = sys.argv[1] if len(sys.argv) > 1 else "api"
    try:
        healthy = asyncio.run(_worker()) if what == "worker" else _api()
    except Exception as exc:
        sys.stderr.write(f"unhealthy: {exc}\n")
        return 1
    return 0 if healthy else 1


if __name__ == "__main__":
    sys.exit(main())
