import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import httpx2 as httpx
import pytest
from sqlalchemy import select, update

from app.api.auth import DEVICE_COOKIE, REFRESH_COOKIE, SESSION_HINT_COOKIE
from app.core import security
from app.core.actor import Role
from app.core.config import get_settings
from app.core.db import system_session
from app.core.passwords import is_easy_to_guess
from app.models import ActivityLog, Invitation, RefreshToken, Team, User
from tests.conftest import PASSWORD, Make, Person, http_client
from tests.helpers import refusal

NEW_PASSWORD = "a brand new password"


async def sign_in(http: httpx.AsyncClient, email: str, password: str = PASSWORD) -> httpx.Response:
    return await http.post("/api/v1/auth/login", json={"email": email, "password": password})


async def refresh_with(http: httpx.AsyncClient, token: str) -> httpx.Response:
    http.cookies.clear()
    return await http.post("/api/v1/auth/refresh", headers={"Cookie": f"{REFRESH_COOKIE}={token}"})


async def who_am_i(http: httpx.AsyncClient, access_token: str) -> httpx.Response:
    return await http.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {access_token}"})


def session_of(person: Person) -> UUID:
    claims = security.read_signed_token("access", person.headers["Authorization"].removeprefix("Bearer "))
    assert claims is not None
    return UUID(claims["sid"])


async def logged(person: Person) -> list[str]:
    async with system_session("test") as db:
        mine = select(ActivityLog.action).where(ActivityLog.actor_id == person.id).order_by(ActivityLog.created_at)
        return list(await db.scalars(mine))


# --- Signing in --------------------------------------------------------------


async def test_signing_in_returns_a_token_and_hides_the_other_one(anonymous: httpx.AsyncClient, dana: Person) -> None:
    response = await sign_in(anonymous, dana.user.email.upper())
    assert response.status_code == 200, response.text
    assert "refresh" not in response.text.lower()
    cookies = {cookie.split("=")[0]: cookie for cookie in response.headers.get_list("set-cookie")}
    assert cookies.keys() == {REFRESH_COOKIE, SESSION_HINT_COOKIE, DEVICE_COOKIE}
    assert all("HttpOnly" in cookie for cookie in cookies.values())
    for name in (REFRESH_COOKIE, DEVICE_COOKIE):
        assert "samesite=strict" in cookies[name].lower()
        assert "Path=/api/v1/auth" in cookies[name]

    me = (await who_am_i(anonymous, response.json()["access_token"])).json()
    assert (me["user"]["email"], me["company_name"]) == (dana.user.email, "Fernhollow IT")
    assert [team["name"] for team in me["teams"]] == ["Service Desk"]
    assert await logged(dana) == ["auth.signed_in"]


async def test_a_wrong_password_and_an_unknown_email_look_the_same(anonymous: httpx.AsyncClient, dana: Person) -> None:
    wrong = await sign_in(anonymous, dana.user.email, "not the password")
    unknown = await sign_in(anonymous, "nobody@fernhollow.example")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json()["error"]["message"] == unknown.json()["error"]["message"]
    assert await logged(dana) == ["auth.failed"]


async def test_guessing_is_slowed_down(anonymous: httpx.AsyncClient, dana: Person) -> None:
    for _ in range(10):
        assert (await sign_in(anonymous, dana.user.email, "wrong password")).status_code == 401
    blocked = await sign_in(anonymous, dana.user.email)
    assert blocked.status_code == 429
    assert int(blocked.headers["retry-after"]) > 0


async def test_an_office_behind_one_address_can_sign_in_but_nobody_can_guess_from_there(
    anonymous: httpx.AsyncClient, dana: Person, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "login_attempts_per_5_minutes", 1)  # five per address
    for _ in range(8):
        assert (await sign_in(anonymous, dana.user.email)).status_code == 200
    # One attempt per account, so only the limit per address can stop this.
    guesses = [(await sign_in(anonymous, f"guess{n}@fernhollow.example")).status_code for n in range(6)]
    assert guesses == [401] * 5 + [429]
    assert (await sign_in(anonymous, dana.user.email)).status_code == 429


async def test_guessing_from_many_addresses_is_slowed_down_too(
    app: Any, anonymous: httpx.AsyncClient, dana: Person, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "trusted_proxy_hops", 1)
    monkeypatch.setattr(get_settings(), "login_attempts_per_5_minutes", 2)  # twenty an hour per account

    async def attempt(address: str, password: str = "x", http: httpx.AsyncClient = anonymous) -> httpx.Response:
        body = {"email": dana.user.email, "password": password}
        return await http.post("/api/v1/auth/login", json=body, headers={"X-Forwarded-For": address})

    async with http_client(app) as own_browser:
        assert (await attempt("203.0.113.1", PASSWORD, own_browser)).status_code == 200
        # One connection has as many IPv6 addresses as it likes. They count as one.
        from_one_home = [(await attempt(f"2001:db8:1:2::{n:x}")).status_code for n in range(1, 4)]
        assert from_one_home == [401, 401, 429]
        assert {(await attempt(f"198.51.100.{n}")).status_code for n in range(18)} == {401}
        blocked = await attempt("198.51.100.99", PASSWORD)
        assert blocked.status_code == 429
        assert 300 < int(blocked.headers["retry-after"]) <= 3600
        # That must not become a way to lock a colleague out.
        assert (await attempt("203.0.113.1", PASSWORD, own_browser)).status_code == 200
        # And a browser counts as known only for those who have signed in there.
        token = own_browser.cookies[DEVICE_COOKIE]
        assert security.known_device(token, dana.user.email)
        assert security.known_device(token, "priya@fernhollow.example") is None
        assert dana.user.email not in str(security.read_signed_token("device", token))


@pytest.mark.parametrize(
    ("hops", "header", "counted"),
    [
        # Without a proxy, what the caller claims about itself is worth nothing.
        (0, "6.6.6.{n}", 1),
        # Our Nginx adds the real address at the end. What stands before it was sent by the caller.
        (1, "6.6.6.{n}, 10.0.0.9", 1),
        (1, "10.0.0.{n}", 4),
        (2, "6.6.6.6, 10.0.0.{n}, 172.18.0.1", 4),
        # Fewer than expected: somebody came around the proxy.
        (2, "6.6.6.{n}", 1),
    ],
)
async def test_the_address_cannot_be_made_up(
    anonymous: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch, hops: int, header: str, counted: int
) -> None:
    seen: set[str] = set()

    async def remember(key: str, **_: Any) -> None:
        if key.startswith("login-ip:"):
            seen.add(key)

    monkeypatch.setattr(get_settings(), "trusted_proxy_hops", hops)
    monkeypatch.setattr("app.services.auth_service.check_rate_limit", remember)
    for n in range(1, 5):
        body = {"email": "nobody@fernhollow.example", "password": "x"}
        await anonymous.post("/api/v1/auth/login", json=body, headers={"X-Forwarded-For": header.format(n=n)})
    assert len(seen) == counted, seen


async def test_somebody_who_has_left_cannot_sign_in(anonymous: httpx.AsyncClient, dana: Person, morgan: Person) -> None:
    assert (await morgan.patch(f"/admin/people/{dana.id}", json={"is_active": False})).status_code == 200
    assert refusal(await sign_in(anonymous, dana.user.email)) == (403, "deactivated")
    # That the account exists is only said to those who know the password.
    assert refusal(await sign_in(anonymous, dana.user.email, "x")) == (401, "wrong_credentials")


# --- Tokens ------------------------------------------------------------------


async def test_an_account_that_is_closed_during_the_sign_in(
    anonymous: httpx.AsyncClient, dana: Person, morgan: Person, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = security.verify_password

    async def verify(password: str, password_hash: str) -> bool:
        fits = await original(password, password_hash)
        # Checking a password is slow by design. An administrator needs less time than that.
        assert (await morgan.patch(f"/admin/people/{dana.id}", json={"is_active": False})).status_code == 200
        return fits

    monkeypatch.setattr(security, "verify_password", verify)
    assert (await sign_in(anonymous, dana.user.email)).status_code == 401


async def test_tokens_that_are_not_ours(anonymous: httpx.AsyncClient, dana: Person) -> None:
    good = dana.headers["Authorization"].removeprefix("Bearer ")
    claims = security.read_signed_token("access", good)
    assert claims is not None
    header, payload, signature = good.split(".")
    bad_tokens = {
        "none": None,
        "garbage": "abc",
        "tampered": f"{header}.{payload}.{'A' * len(signature)}",
        "without a signature": f"eyJhbGciOiJub25lIiwidHlwIjoiSldUIn0.{payload}.",
        "expired": security.create_signed_token("access", claims, -1),
        "of another kind": security.create_signed_token("download", claims, 60),
        "without a session": security.create_signed_token("access", {"sub": claims["sub"]}, 60),
        "of another session": security.create_access_token(dana.id, uuid4()),
        "of nobody": security.create_access_token(uuid4(), session_of(dana)),
    }
    for name, token in bad_tokens.items():
        response = await anonymous.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"} if token else {})
        assert response.status_code == 401, name
        assert response.headers["www-authenticate"] == "Bearer", name
    assert (await who_am_i(anonymous, good)).status_code == 200


async def test_every_token_says_whose_it_is(anonymous: httpx.AsyncClient, dana: Person, renee: Person) -> None:
    """The tabs of a browser share the cookie. One that still shows Dana has to notice that it now belongs to Renee."""
    assert (await sign_in(anonymous, dana.user.email)).json()["user_id"] == str(dana.id)
    await sign_in(anonymous, renee.user.email)
    assert (await anonymous.post("/api/v1/auth/refresh")).json()["user_id"] == str(renee.id)


async def test_changes_of_a_person_count_at_once(dana: Person, morgan: Person, bluepeak: Any, field_team: Team) -> None:
    assert (await dana.get("/clients")).json()["total"] == 0
    assert (await dana.get("/admin/people")).status_code == 403
    changed = await morgan.patch(f"/admin/people/{dana.id}", json={"team_ids": [str(field_team.id)], "role": "admin"})
    assert changed.status_code == 200, changed.text
    assert (await dana.get("/clients")).json()["total"] == 1
    assert (await dana.get("/admin/people")).status_code == 200
    await morgan.patch(f"/admin/people/{dana.id}", json={"is_active": False})
    assert (await dana.get("/auth/me")).status_code == 401


async def test_every_refresh_replaces_the_token(anonymous: httpx.AsyncClient, dana: Person) -> None:
    await sign_in(anonymous, dana.user.email)
    first = anonymous.cookies[REFRESH_COOKIE]
    assert (await anonymous.post("/api/v1/auth/refresh")).status_code == 200
    assert anonymous.cookies[REFRESH_COOKIE] != first
    async with system_session("test") as db:
        stored = list(await db.scalars(select(RefreshToken).where(RefreshToken.family_id != session_of(dana))))
    assert len(stored) == 2
    assert len({token.family_id for token in stored}) == 1
    assert first not in {token.token_hash for token in stored}, "only hashes may be stored"


async def test_two_tabs_that_refresh_at_once_both_stay_signed_in(anonymous: httpx.AsyncClient, dana: Person) -> None:
    await sign_in(anonymous, dana.user.email)
    token = anonymous.cookies[REFRESH_COOKIE]
    answers = await asyncio.gather(*(refresh_with(anonymous, token) for _ in range(4)))
    assert [answer.status_code for answer in answers] == [200] * 4


async def test_a_copied_token_ends_the_whole_session(anonymous: httpx.AsyncClient, dana: Person) -> None:
    access = (await sign_in(anonymous, dana.user.email)).json()["access_token"]
    stolen = anonymous.cookies[REFRESH_COOKIE]
    await anonymous.post("/api/v1/auth/refresh")
    current = anonymous.cookies[REFRESH_COOKIE]
    async with system_session("test: some minutes later") as db:
        await db.execute(
            update(RefreshToken)
            .where(RefreshToken.token_hash == security.hash_opaque_token(stolen))
            .values(rotated_at=datetime.now(UTC) - timedelta(minutes=5))
        )
        await db.commit()

    assert (await refresh_with(anonymous, stolen)).status_code == 401
    assert (await refresh_with(anonymous, current)).status_code == 401, "nobody knows which of the two is the thief"
    assert (await who_am_i(anonymous, access)).status_code == 401
    assert "auth.token_reuse_detected" in await logged(dana)
    assert (await dana.get("/auth/me")).status_code == 200, "the same person on another device"


async def test_somebody_who_was_switched_off_gets_no_new_token(anonymous: httpx.AsyncClient, dana: Person) -> None:
    """Usually that ends the sessions as well. This is for when it was done in another way, such as in the database."""
    await sign_in(anonymous, dana.user.email)
    async with system_session("test: switched off by hand") as db:
        await db.execute(update(User).where(User.id == dana.id).values(is_active=False))
        await db.commit()
    assert refusal(await anonymous.post("/api/v1/auth/refresh")) == (401, "session_ended")


async def test_signing_out_ends_the_session(anonymous: httpx.AsyncClient, dana: Person) -> None:
    access = (await sign_in(anonymous, dana.user.email)).json()["access_token"]
    token = anonymous.cookies[REFRESH_COOKIE]
    assert (await anonymous.post("/api/v1/auth/logout")).status_code == 204
    assert REFRESH_COOKIE not in anonymous.cookies
    assert (await refresh_with(anonymous, token)).status_code == 401
    # Also the token that would have been good for another quarter of an hour.
    assert refusal(await who_am_i(anonymous, access)) == (401, "session_ended")
    assert (await dana.get("/auth/me")).status_code == 200
    # Twice does no harm, and neither does a cookie that is long gone.
    assert (await anonymous.post("/api/v1/auth/logout")).status_code == 204
    assert (await anonymous.post("/api/v1/auth/logout", headers={"Cookie": f"{REFRESH_COOKIE}=x"})).status_code == 204


async def test_an_administrator_ends_all_sessions(morgan: Person, dana: Person, anonymous: httpx.AsyncClient) -> None:
    await sign_in(anonymous, dana.user.email)
    assert (await morgan.post(f"/admin/people/{dana.id}/sign-out")).status_code == 204
    assert (await dana.get("/auth/me")).status_code == 401
    assert (await anonymous.post("/api/v1/auth/refresh")).status_code == 401
    assert (await sign_in(anonymous, dana.user.email)).status_code == 200
    assert (await morgan.post(f"/admin/people/{uuid4()}/sign-out")).status_code == 404
    assert (await morgan.get("/auth/me")).status_code == 200


async def test_sessions_do_not_come_back_with_the_account(morgan: Person, dana: Person) -> None:
    for is_active in (False, True):
        assert (await morgan.patch(f"/admin/people/{dana.id}", json={"is_active": is_active})).status_code == 200
    assert refusal(await dana.get("/auth/me")) == (401, "session_ended")


# --- Passwords ---------------------------------------------------------------


async def test_a_new_password_ends_the_other_sessions_only(
    app: Any, anonymous: httpx.AsyncClient, dana: Person
) -> None:
    url = "/api/v1/auth/change-password"
    async with http_client(app) as elsewhere:
        other_access = (await sign_in(elsewhere, dana.user.email)).json()["access_token"]
        access = (await sign_in(anonymous, dana.user.email)).json()["access_token"]
        headers = {"Authorization": f"Bearer {access}"}

        async def change(current: str, new: str) -> httpx.Response:
            return await anonymous.post(url, headers=headers, json={"current_password": current, "new_password": new})

        assert refusal(await change("x", NEW_PASSWORD)) == (422, "wrong_password")
        assert (await change(PASSWORD, PASSWORD)).status_code == 422
        short = await change(PASSWORD, "hunter2")
        assert short.status_code == 422
        assert "hunter2" not in short.text, "what was typed must not come back"

        assert (await change(PASSWORD, NEW_PASSWORD)).status_code == 204
        assert (await who_am_i(anonymous, access)).status_code == 200
        assert (await anonymous.post("/api/v1/auth/refresh")).status_code == 200
        assert (await who_am_i(elsewhere, other_access)).status_code == 401
        assert (await elsewhere.post("/api/v1/auth/refresh")).status_code == 401
    assert (await sign_in(anonymous, dana.user.email)).status_code == 401
    assert (await sign_in(anonymous, dana.user.email, NEW_PASSWORD)).status_code == 200


async def test_the_current_password_cannot_be_guessed_either(dana: Person) -> None:
    async def change(current: str) -> tuple[int, str]:
        body = {"current_password": current, "new_password": NEW_PASSWORD}
        return refusal(await dana.post("/auth/change-password", json=body))

    assert {await change(f"guess {n}") for n in range(10)} == {(422, "wrong_password")}
    assert await change(PASSWORD) == (429, "rate_limited")


ABOUT_DANA = ("Dana Whitfield", "dana@fernhollow.example", "Fernhollow IT")


@pytest.mark.parametrize(
    "password",
    [
        "1234567890",
        "aaaaaaaaaaaa",
        "qwertyuiop",
        "Password2026!",
        "password password",
        "!!!welcome!!!",
        "christopher1987",
        "2026-12-23 17:35",
        "Dana.Whitfield1987",
        "fernhollow2026!",
    ],
)
def test_passwords_that_are_easy_to_guess(password: str) -> None:
    assert is_easy_to_guess(password, *ABOUT_DANA)


@pytest.mark.parametrize(
    "password",
    [PASSWORD, NEW_PASSWORD, "dana likes blue chairs", "tr0ub4dor&3x", "Синий стул у окна", "blaue Giraffe im Schnee"],
)
def test_passwords_that_are_not(password: str) -> None:
    assert not is_easy_to_guess(password, *ABOUT_DANA)


async def test_nobody_slips_in_while_the_password_changes(
    app: Any, anonymous: httpx.AsyncClient, dana: Person, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Another device renews its session, or signs in, at the very moment in which all others are ended."""
    original, changing = security.hash_password, asyncio.Event()

    async def slow_hash(password: str) -> str:
        changing.set()
        await asyncio.sleep(0.3)
        return await original(password)

    monkeypatch.setattr(security, "hash_password", slow_hash)
    async with http_client(app) as elsewhere:
        await sign_in(elsewhere, dana.user.email)
        access = (await sign_in(anonymous, dana.user.email)).json()["access_token"]
        body = {"current_password": PASSWORD, "new_password": NEW_PASSWORD}
        headers = {"Authorization": f"Bearer {access}"}
        change = asyncio.create_task(anonymous.post("/api/v1/auth/change-password", headers=headers, json=body))
        await changing.wait()
        renewed, signed_in = await asyncio.gather(
            elsewhere.post("/api/v1/auth/refresh"), sign_in(elsewhere, dana.user.email)
        )
        assert (await change).status_code == 204
        assert (renewed.status_code, signed_in.status_code) == (401, 401)


async def reset_url(morgan: Person, person: Person) -> str:
    created = await morgan.post(f"/admin/people/{person.id}/password-reset")
    assert created.status_code == 200, created.text
    link = created.json()["link"]
    assert link.startswith("http://ops.example/reset/")
    return "/api/v1/auth/password-resets/" + link.rsplit("/", 1)[1]


async def test_a_reset_link_works_once(morgan: Person, dana: Person, anonymous: httpx.AsyncClient) -> None:
    await sign_in(anonymous, dana.user.email)
    url = await reset_url(morgan, dana)
    assert (await anonymous.get(url)).json() == {"email": dana.user.email}
    assert (await anonymous.post(url, json={"password": "short"})).status_code == 422
    assert (await anonymous.post(url, json={"password": NEW_PASSWORD})).status_code == 204

    assert (await anonymous.post("/api/v1/auth/refresh")).status_code == 401
    assert (await dana.get("/auth/me")).status_code == 401
    assert (await sign_in(anonymous, dana.user.email)).status_code == 401
    assert (await sign_in(anonymous, dana.user.email, NEW_PASSWORD)).status_code == 200
    for again in (await anonymous.get(url), await anonymous.post(url, json={"password": "yet another password"})):
        assert refusal(again) == (404, "reset_invalid")
    assert "auth.password_changed" in await logged(dana)
    assert "user.password_reset" in await logged(morgan)


async def test_a_reset_link_used_twice_at_once(morgan: Person, dana: Person, anonymous: httpx.AsyncClient) -> None:
    url = await reset_url(morgan, dana)
    answers = await asyncio.gather(
        *(anonymous.post(url, json={"password": f"new password number {n}"}) for n in range(3))
    )
    assert sorted(answer.status_code for answer in answers) == [204, 404, 404]


async def test_who_gets_no_reset_link(morgan: Person, dana: Person, anonymous: httpx.AsyncClient) -> None:
    assert (await morgan.post(f"/admin/people/{morgan.id}/password-reset")).status_code == 422
    assert (await morgan.post(f"/admin/people/{uuid4()}/password-reset")).status_code == 404
    url = await reset_url(morgan, dana)
    await morgan.patch(f"/admin/people/{dana.id}", json={"is_active": False})
    assert (await morgan.post(f"/admin/people/{dana.id}/password-reset")).status_code == 422
    # A link from before the account was closed must not open it again.
    assert (await anonymous.post(url, json={"password": NEW_PASSWORD})).status_code == 404
    # Tokens of another kind are no reset links, although the same server signed them.
    access = security.create_access_token(dana.id, session_of(dana))
    assert (await anonymous.get(f"/api/v1/auth/password-resets/{access}")).status_code == 404


async def test_nobody_chooses_a_password_that_is_easy_to_guess(
    morgan: Person, dana: Person, desk: Team, anonymous: httpx.AsyncClient
) -> None:
    invited = await morgan.post(
        "/admin/invitations", json={"email": "m@fernhollow.example", "team_ids": [str(desk.id)]}
    )
    invitation, reset = accept_url(invited.json()["link"]), await reset_url(morgan, dana)
    weak = [
        await anonymous.post(f"{invitation}/accept", json={**NEWCOMER, "password": "marcus.oyelaran"}),
        await anonymous.post(reset, json={"password": "whitfield2026"}),
        await dana.post("/auth/change-password", json={"current_password": PASSWORD, "new_password": "Fernhollow 1"}),
    ]
    assert {refusal(answer) for answer in weak} == {(422, "weak_password")}
    # The links still work for another try.
    assert (await anonymous.post(f"{invitation}/accept", json=NEWCOMER)).status_code == 201
    assert (await anonymous.post(reset, json={"password": NEW_PASSWORD})).status_code == 204


async def test_tokens_in_links_stay_out_of_the_log(
    anonymous: httpx.AsyncClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("INFO", logger="app")
    for place in ("auth/invitations", "auth/password-resets", "files"):
        await anonymous.get(f"/api/v1/{place}/very-secret-token")
    lines = [record.getMessage() + str(vars(record)) for record in caplog.records if "GET" in record.getMessage()]
    assert len(lines) == 3
    assert all("[token]" in line and "very-secret-token" not in line for line in lines), lines


# --- Invitations -------------------------------------------------------------

NEWCOMER = {"full_name": "Marcus Oyelaran", "job_title": "Technician", "password": NEW_PASSWORD}


def accept_url(link: str) -> str:
    assert link.startswith("http://ops.example/invite/")
    return "/api/v1/auth/invitations/" + link.rsplit("/", 1)[1]


async def test_somebody_new_joins_with_the_teams_and_role_of_the_invitation(
    morgan: Person, desk: Team, harbor: Any, anonymous: httpx.AsyncClient
) -> None:
    body = {"email": " Marcus@Fernhollow.example ", "role": "manager", "team_ids": [str(desk.id)]}
    created = await morgan.post("/admin/invitations", json=body)
    assert created.status_code == 201, created.text
    assert "link" not in str((await morgan.get("/admin/invitations")).json())
    url = accept_url(created.json()["link"])
    preview = (await anonymous.get(url)).json()
    assert (preview["email"], preview["role"], preview["company_name"]) == (
        "marcus@fernhollow.example",
        "manager",
        "Fernhollow IT",
    )

    # Nobody chooses their own rights.
    assert (await anonymous.post(f"{url}/accept", json={**NEWCOMER, "role": "admin"})).status_code == 422
    joined = await anonymous.post(f"{url}/accept", json={**NEWCOMER, "timezone": "America/Chicago"})
    assert joined.status_code == 201, joined.text
    headers = {"Authorization": f"Bearer {joined.json()['access_token']}"}
    me = (await anonymous.get("/api/v1/auth/me", headers=headers)).json()
    assert (me["user"]["role"], me["user"]["timezone"], me["teams"][0]["name"]) == (
        "manager",
        "America/Chicago",
        "Service Desk",
    )
    assert (await anonymous.get("/api/v1/clients", headers=headers)).json()["total"] == 1
    assert refusal(await anonymous.post(f"{url}/accept", json=NEWCOMER)) == (404, "invitation_invalid")
    assert (await morgan.get("/admin/invitations")).json() == []


async def test_invitations_that_no_longer_work(morgan: Person, desk: Team, anonymous: httpx.AsyncClient) -> None:
    async def invite(email: str) -> dict[str, Any]:
        body = {"email": email, "team_ids": [str(desk.id)]}
        return (await morgan.post("/admin/invitations", json=body)).json()

    replaced, valid = await invite("one@fernhollow.example"), await invite("one@fernhollow.example")
    withdrawn, expired = await invite("two@fernhollow.example"), await invite("three@fernhollow.example")
    assert (await morgan.delete(f"/admin/invitations/{withdrawn['id']}")).status_code == 204
    async with system_session("test: a week later") as db:
        await db.execute(
            update(Invitation).where(Invitation.id == UUID(expired["id"])).values(expires_at=datetime.now(UTC))
        )
        await db.commit()
    for invitation in (replaced, withdrawn, expired):
        url = accept_url(invitation["link"])
        assert (await anonymous.get(url)).status_code == 404
        assert (await anonymous.post(f"{url}/accept", json=NEWCOMER)).status_code == 404
    assert [row["id"] for row in (await morgan.get("/admin/invitations")).json()] == [valid["id"]]

    # Two clicks at the same time make one account.
    url = f"{accept_url(valid['link'])}/accept"
    answers = await asyncio.gather(*(anonymous.post(url, json=NEWCOMER) for _ in range(3)))
    assert sorted(answer.status_code for answer in answers) == [201, 404, 404]
    assert refusal(await morgan.delete(f"/admin/invitations/{valid['id']}")) == (409, "accepted")


@pytest.mark.parametrize("change", [{"role": "manager"}, {"is_active": False}])
async def test_links_do_not_outlive_the_rights_of_whoever_made_them(
    morgan: Person, dana: Person, desk: Team, make_person: Make, anonymous: httpx.AsyncClient, change: dict[str, Any]
) -> None:
    """Otherwise an administrator who has to leave could keep a way back in, as an administrator."""
    leaving = await make_person("Mallory Quinn", Role.ADMIN)
    body = {"email": "spare@fernhollow.example", "role": "admin"}
    invited = (await leaving.post("/admin/invitations", json=body)).json()
    assert invited["invited_by"] == {"id": str(leaving.id), "full_name": "Mallory Quinn"}
    [listed] = (await morgan.get("/admin/invitations")).json()
    assert listed["invited_by"]["full_name"] == "Mallory Quinn"
    invitation, reset = accept_url(invited["link"]), await reset_url(leaving, dana)
    assert {(await anonymous.get(url)).status_code for url in (invitation, reset)} == {200}

    assert (await morgan.patch(f"/admin/people/{leaving.id}", json=change)).status_code == 200
    assert (await morgan.get("/admin/invitations")).json() == []
    assert refusal(await anonymous.get(invitation)) == (404, "invitation_invalid")
    assert refusal(await anonymous.post(f"{invitation}/accept", json=NEWCOMER)) == (404, "invitation_invalid")
    assert refusal(await anonymous.post(reset, json={"password": NEW_PASSWORD})) == (404, "reset_invalid")
    assert (await sign_in(anonymous, dana.user.email)).status_code == 200


async def test_invitations_that_make_no_sense(morgan: Person, dana: Person, desk: Team) -> None:
    async def code(**body: Any) -> str:
        return refusal(await morgan.post("/admin/invitations", json=body))[1]

    assert await code(email=dana.user.email, team_ids=[str(desk.id)]) == "email_taken"
    assert await code(email="new@fernhollow.example") == "no_team"
    assert await code(email="new@fernhollow.example", team_ids=[str(uuid4())]) == "invalid_input"
    assert await code(email="not an address", team_ids=[str(desk.id)]) == "invalid_input"


# --- One's own profile -------------------------------------------------------


async def test_profile_and_preferences(dana: Person) -> None:
    changes = {"full_name": "Dana W.", "timezone": "America/Denver", "notify_workflows": False}
    assert (await dana.patch("/auth/me", json=changes)).json()["user"]["full_name"] == "Dana W."
    fresh = (await dana.get("/auth/me")).json()
    assert fresh["user"]["timezone"] == "America/Denver"
    assert fresh["preferences"] == {
        "language": None,
        "notify_task_assigned": True,
        "notify_task_comments": True,
        "notify_workflows": False,
        "voice_mode": "push_to_talk",
        "voice_cues": True,
    }
    for not_allowed in ({"role": "admin"}, {"team_ids": []}, {"email": "x@x.example"}, {"timezone": "Mars/Olympus"}):
        assert (await dana.patch("/auth/me", json=not_allowed)).status_code == 422, not_allowed


async def test_nobody_can_look_like_a_colleague(
    dana: Person, renee: Person, morgan: Person, desk: Team, anonymous: httpx.AsyncClient
) -> None:
    for name in ("Morgan Ellery", "morgan  ellery", "Morgan Ellery.", "Mórgan Ellery", "Morgan\u200bEllery"):
        assert refusal(await renee.patch("/auth/me", json={"full_name": name})) == (409, "name_taken"), name
    assert refusal(await morgan.patch(f"/admin/people/{dana.id}", json={"full_name": "Renee Castillo"}))[0] == 409
    invited = await morgan.post(
        "/admin/invitations", json={"email": "m@fernhollow.example", "team_ids": [str(desk.id)]}
    )
    url = f"{accept_url(invited.json()['link'])}/accept"
    assert refusal(await anonymous.post(url, json={**NEWCOMER, "full_name": "Renee Castillo"})) == (409, "name_taken")

    # One's own name in another spelling is fine, and the log knows who somebody used to be.
    assert (await renee.patch("/auth/me", json={"full_name": "Renée Castillo"})).status_code == 200
    assert (await renee.patch("/auth/me", json={"full_name": "Renée Castillo", "job_title": "x"})).status_code == 200
    rows = (await morgan.get("/admin/audit", params={"action": "user.renamed"})).json()["items"]
    assert [row["summary"] for row in rows] == ["Changed their name from Renee Castillo to Renée Castillo"]


async def test_switches_pressed_at_the_same_time_are_both_saved(dana: Person) -> None:
    names = ("notify_task_assigned", "notify_task_comments", "notify_workflows", "voice_cues")
    for wanted in (False, True, False):
        await asyncio.gather(*(dana.patch("/auth/me", json={name: wanted}) for name in names))
        saved = (await dana.get("/auth/me")).json()["preferences"]
        assert {name: saved[name] for name in names} == dict.fromkeys(names, wanted)


# --- People and teams --------------------------------------------------------


async def test_there_is_always_an_administrator(morgan: Person, make_person: Make) -> None:
    own = f"/admin/people/{morgan.id}"
    assert refusal(await morgan.patch(own, json={"role": "manager"})) == (422, "own_account")
    assert refusal(await morgan.patch(own, json={"is_active": False})) == (422, "own_account")
    assert (await morgan.patch(own, json={"job_title": "Head of IT"})).json()["job_title"] == "Head of IT"

    # Two of them take each other's role away at the same moment.
    other = await make_person("Other Admin", Role.ADMIN)
    answers = await asyncio.gather(
        morgan.patch(f"/admin/people/{other.id}", json={"role": "support"}),
        other.patch(own, json={"role": "support"}),
    )
    assert sorted(answer.status_code for answer in answers) in ([200, 403], [200, 422]), [a.text for a in answers]
    async with system_session("test") as db:
        assert len(list(await db.scalars(select(User).where(User.role == Role.ADMIN)))) == 1


async def test_what_changed_about_somebody_is_logged_in_words(morgan: Person, dana: Person, field_team: Team) -> None:
    changes = {"role": "manager", "all_teams": True, "team_ids": [str(field_team.id)], "job_title": ""}
    assert (await morgan.patch(f"/admin/people/{dana.id}", json=changes)).status_code == 200
    # The same again changes nothing, and so there is nothing to write down.
    await morgan.patch(f"/admin/people/{dana.id}", json=changes)
    rows = (await morgan.get("/admin/audit", params={"action": "user.updated"})).json()
    assert [row["summary"] for row in rows["items"]] == [
        "Changed Dana Whitfield: role: manager; sees all teams; teams: Field Services"
    ]
    assert (await morgan.patch(f"/admin/people/{uuid4()}", json=changes)).status_code == 404
    unknown_team = await morgan.patch(f"/admin/people/{dana.id}", json={"team_ids": [str(uuid4())]})
    assert unknown_team.status_code == 422


async def test_teams(morgan: Person, dana: Person, desk: Team, harbor: Any) -> None:
    created = await morgan.post("/admin/teams", json={"name": "Projects", "description": "Migrations"})
    assert created.status_code == 201, created.text
    team = created.json()
    assert refusal(await morgan.post("/admin/teams", json={"name": "Projects"})) == (409, "name_taken")
    renamed = await morgan.put(f"/admin/teams/{team['id']}", json={"name": "Projects & Cloud"})
    assert renamed.json()["name"] == "Projects & Cloud"
    listed = {row["name"]: (row["member_count"], row["client_count"]) for row in (await dana.get("/teams")).json()}
    assert listed == {"Projects & Cloud": (0, 0), "Service Desk": (1, 1)}
    assert refusal(await morgan.delete(f"/admin/teams/{desk.id}")) == (409, "team_in_use")
    assert (await morgan.delete(f"/admin/teams/{team['id']}")).status_code == 204
    assert (await morgan.delete(f"/admin/teams/{team['id']}")).status_code == 404
