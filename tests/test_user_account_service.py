from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import csv
from datetime import UTC, datetime, timedelta
import io
import json
from pathlib import Path
import sqlite3

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402
import jwt  # noqa: E402

from user_account_service.app import create_app  # noqa: E402
from user_account_service.config import AccountSettings  # noqa: E402

pytestmark = pytest.mark.serving

AUTH = "/api/v1/auth"
ACCOUNT = "/api/v1/account"
SECRET = "test-key-user-account-signature-32-bytes"
PASSWORD = "mi contraseña de prueba"
CSRF = {"X-Requested-With": "fetch"}
OPENAPI_PATH = Path("contracts/openapi/user-account.v1.json")


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "accounts.sqlite"


@pytest.fixture
def client(db_path: Path):
    with TestClient(create_app(AccountSettings(db_path, SECRET, cookie_secure=False))) as http:
        yield http


def register(client: TestClient, email: str = "one@example.com") -> dict:
    result = client.post(
        f"{AUTH}/register",
        json={"email": email, "password": PASSWORD, "display_name": "Alicia"},
        headers=CSRF,
    )
    assert result.status_code == 201, result.text
    return result.json()


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_startup_migrates_strict_wal_database_and_health_is_public(db_path: Path) -> None:
    settings = AccountSettings(db_path, SECRET)
    for _ in range(2):
        with TestClient(create_app(settings)) as http:
            health = http.get(f"{ACCOUNT}/health")
            assert health.status_code == 200
            assert health.json()["status"] == "ok"
            assert "no-store" in health.headers["Cache-Control"]
            metrics = http.get("/metrics")
            assert metrics.status_code == 200
            assert "account_http_requests_total" in metrics.text
    with sqlite3.connect(db_path) as connection:
        assert connection.execute("PRAGMA journal_mode").fetchone() == ("wal",)
        assert connection.execute("SELECT version FROM schema_migrations").fetchall() == [("001",)]
        strict = {row[1]: row[-1] for row in connection.execute("PRAGMA table_list")}
        assert strict["users"] == strict["saved_list_items"] == strict["pantry_items"] == 1
        assert connection.execute("PRAGMA foreign_key_list(saved_list_items)").fetchone()[2] == "saved_lists"


@pytest.mark.parametrize("secret", [None, "too-short"])
def test_startup_validates_signing_secret_before_creating_db(
    db_path: Path, monkeypatch: pytest.MonkeyPatch, secret: str | None
) -> None:
    monkeypatch.setenv("ACCOUNT_DB_PATH", str(db_path))
    monkeypatch.delenv("JWT_SECRET", raising=False)
    if secret is not None:
        monkeypatch.setenv("JWT_SECRET", secret)
    with pytest.raises(ValueError, match="JWT_SECRET"), TestClient(create_app()):
        pytest.fail("startup accepted invalid JWT_SECRET")
    assert not db_path.exists()


def test_auth_normalizes_email_hashes_password_and_revokes_one_session(
    client: TestClient, db_path: Path
) -> None:
    assert client.get(f"{AUTH}/me").status_code == 401
    session = register(client, "  ALICIA@EXAMPLE.COM ")
    user = session["user"]
    assert user["email"] == "alicia@example.com"
    assert user["display_name"] == "Alicia"
    assert session["token_type"] == "bearer"
    assert client.get(f"{AUTH}/me").json() == user
    token = session["access_token"]
    claims = jwt.decode(token, SECRET, algorithms=["HS256"], issuer="canastape-account")
    assert claims["sub"] == user["user_id"]
    assert claims["email"] == user["email"]
    assert claims["jti"] and claims["iat"] < claims["exp"]
    assert client.get(f"{AUTH}/me", headers=bearer("invalid")).status_code == 401
    with sqlite3.connect(db_path) as connection:
        password_hash, = connection.execute("SELECT password_hash FROM users").fetchone()
        assert password_hash.startswith("$argon2id$")
        assert PASSWORD not in json.dumps(session)
        assert password_hash not in json.dumps(session)

    credentials = {"email": " Alicia@example.com ", "password": PASSWORD}
    duplicate = client.post(f"{AUTH}/register", json=credentials, headers=CSRF)
    assert duplicate.status_code == 409
    rejected = client.post(f"{AUTH}/login", json={**credentials, "password": "wrong"}, headers=CSRF)
    missing = client.post(
        f"{AUTH}/login", json={**credentials, "email": "nobody@example.com"}, headers=CSRF
    )
    assert rejected.status_code == missing.status_code == 401
    assert rejected.json() == missing.json()
    login = client.post(f"{AUTH}/login", json=credentials, headers=CSRF)
    assert login.status_code == 200
    current_token = login.json()["access_token"]
    assert current_token != token
    logout = client.post(f"{AUTH}/logout", headers=bearer(token))
    assert logout.status_code == 204
    assert "canastape_session" in logout.headers["Set-Cookie"]
    assert "Max-Age=0" in logout.headers["Set-Cookie"]
    assert client.get(f"{AUTH}/me", headers=bearer(token)).status_code == 401
    assert client.get(f"{AUTH}/me", headers=bearer(current_token)).status_code == 200

    expired = jwt.encode({**claims, "exp": datetime.now(UTC) - timedelta(seconds=1)}, SECRET)
    wrong_algorithm = jwt.encode(claims, SECRET * 2, algorithm="HS384")
    for invalid in (expired, wrong_algorithm):
        assert client.get(f"{AUTH}/me", headers=bearer(invalid)).status_code == 401


def test_secure_cookie_origin_validation_and_no_store(db_path: Path) -> None:
    app = create_app(AccountSettings(db_path, SECRET, public_origin="https://canastape.example:8443"))
    with TestClient(app, base_url="https://testserver") as http:
        credentials = {"email": "user@example.com", "password": PASSWORD}
        denied = http.post(f"{AUTH}/register", json=credentials)
        assert denied.status_code == 403
        accepted = http.post(
            f"{AUTH}/register", json=credentials, headers={"Origin": "https://canastape.example:8443"}
        )
        assert accepted.status_code == 201
        cookie = accepted.headers["Set-Cookie"].lower()
        for attr in ("httponly", "samesite=lax", "secure", "path=/"):
            assert attr in cookie
        me = http.get(f"{AUTH}/me")
        assert me.status_code == 200
        for headers in (
            {"Origin": "http://canastape.example:8443"},
            {"Origin": "https://canastape.example"},
            {"Origin": "https://canastape.example:8443.other.example"},
            {"Origin": "null"},
            {"Referer": "https://untrusted.example/path"},
            {"Sec-Fetch-Site": "cross-site"},
        ):
            rejected = http.post(f"{ACCOUNT}/merge", json={}, headers={**CSRF, **headers})
            assert rejected.status_code == 403
            assert "no-store" in rejected.headers["Cache-Control"]
        referred = http.post(
            f"{ACCOUNT}/merge", json={}, headers={"Referer": "https://canastape.example:8443/lista"}
        )
        fallback = http.post(f"{ACCOUNT}/merge", json={}, headers=CSRF)
        assert referred.status_code == fallback.status_code == 200

        raw_password = "do-not-return-this"
        invalid = http.post(f"{AUTH}/register", json={"password": raw_password}, headers=CSRF)
        assert invalid.status_code == 422
        assert raw_password not in invalid.text
        assert all("input" not in error for error in invalid.json()["detail"])
        not_found = http.get(f"{ACCOUNT}/missing")
        unauth = http.get(f"{AUTH}/me", headers=bearer("invalid"))
        for response in (denied, accepted, me, referred, fallback, invalid, not_found, unauth):
            assert {"no-store", "private"}.issubset(response.headers["Cache-Control"].split(", "))


def test_default_origin_includes_the_request_port(client: TestClient) -> None:
    register(client)
    accepted = client.post(f"{ACCOUNT}/merge", json={}, headers={"Origin": "http://testserver"})
    assert accepted.status_code == 200
    rejected = client.post(f"{ACCOUNT}/merge", json={}, headers={"Origin": "http://testserver:81"})
    assert rejected.status_code == 403


def test_saved_list_crud_active_list_json_and_safe_csv(client: TestClient) -> None:
    headers = bearer(register(client)["access_token"])
    first = client.post(
        f"{ACCOUNT}/lists",
        headers=headers,
        json={
            "name": "Compra miércoles",
            "is_active": True,
            "items": [
                {"trade_item_id": "+SKU-1", "qty": 3, "cached_name": "=SUMA(1, 2)"},
                {"trade_item_id": "SKU-2", "qty": 1, "cached_name": "Yogur, natural"},
            ],
        },
    )
    assert first.status_code == 201
    first_id = first.json()["list_id"]
    first_path = f"{ACCOUNT}/lists/{first_id}"
    second = client.post(
        f"{ACCOUNT}/lists", headers=headers, json={"name": "Fin de semana", "is_active": True}
    )
    assert second.status_code == 201
    second_path = f"{ACCOUNT}/lists/{second.json()['list_id']}"
    assert client.get(first_path, headers=headers).json()["is_active"] is False
    patched = client.patch(first_path, headers=headers, json={"name": "Semanal", "max_stores": 3})
    assert patched.json()["name"] == "Semanal"
    assert patched.json()["max_stores"] == 3
    assert len(patched.json()["items"]) == 2
    exported = client.get(f"{first_path}/export?format=json", headers=headers)
    assert exported.json() == patched.json()
    assert first_id in exported.headers["Content-Disposition"]
    exported = client.get(f"{first_path}/export?format=csv", headers=headers)
    assert exported.status_code == 200
    assert exported.headers["Content-Type"].startswith("text/csv")
    rows = list(csv.DictReader(io.StringIO(exported.text)))
    assert {row["trade_item_id"]: row["cached_name"] for row in rows} == {
        "'+SKU-1": "'=SUMA(1, 2)", "SKU-2": "Yogur, natural"
    }
    replaced = client.patch(first_path, headers=headers, json={"items": []})
    assert replaced.json()["items"] == []
    assert len(client.get(f"{ACCOUNT}/lists", headers=headers).json()) == 2
    assert client.delete(second_path, headers=headers).status_code == 204
    assert client.get(second_path, headers=headers).status_code == 404


def test_pantry_alert_wallet_crud_and_user_isolation(client: TestClient, db_path: Path) -> None:
    first = bearer(register(client)["access_token"])
    second = bearer(register(client, "two@example.com")["access_token"])
    pantry_url = f"{ACCOUNT}/pantry"
    alerts_url = f"{ACCOUNT}/alerts"
    cards_url = f"{ACCOUNT}/cards"
    pantry = client.post(
        pantry_url,
        headers=first,
        json={"trade_item_id": "rice", "custom_label": "Arroz", "quantity": 2.5, "unit": "kg"},
    )
    assert pantry.status_code == 201
    pantry_path = f"{pantry_url}/{pantry.json()['pantry_item_id']}"
    pantry_edit = client.patch(
        pantry_path, headers=first, json={"unit": None, "quantity": 0, "expires_on": "2030-01-02"}
    )
    assert pantry_edit.json()["unit"] is None
    assert pantry_edit.json()["quantity"] == 0
    assert pantry_edit.json()["expires_on"] == "2030-01-02"
    assert client.post(pantry_url, headers=first, json=pantry.json()).status_code == 422
    assert client.post(
        pantry_url, headers=first, json={"trade_item_id": "rice", "custom_label": "duplicate"}
    ).status_code == 409
    alert_body = {
        "trade_item_id": "rice", "product_name": "Arroz", "retailer": "any", "target_price_cents": 830
    }
    alert = client.post(alerts_url, headers=first, json=alert_body)
    assert alert.status_code == 201
    alert_path = f"{alerts_url}/{alert.json()['alert_id']}"
    assert client.post(alerts_url, headers=first, json=alert_body).status_code == 409
    assert client.patch(alert_path, headers=first, json={"is_active": False}).json()["is_active"] is False
    assert client.put(cards_url, headers=first, json={"cards_held": ["Oh!", "Oh!"]}).json() == {
        "cards_held": ["Oh!"]
    }
    assert client.post(f"{cards_url}/CMR", headers=first).json() == {"cards_held": ["CMR", "Oh!"]}
    assert client.post(f"{cards_url}/CMR", headers=first).status_code == 200
    assert client.delete(f"{cards_url}/Oh!", headers=first).status_code == 204
    assert client.get(cards_url, headers=first).json() == {"cards_held": ["CMR"]}
    saved = client.post(f"{ACCOUNT}/lists", headers=first, json={"name": "Private"}).json()
    list_path = f"{ACCOUNT}/lists/{saved['list_id']}"
    for path in (pantry_path, alert_path, list_path):
        assert client.patch(path, headers=second, json={}).status_code == 404
        assert client.delete(path, headers=second).status_code == 404
    assert client.get(list_path, headers=second).status_code == 404
    assert client.get(f"{list_path}/export?format=csv", headers=second).status_code == 404
    for path in (pantry_url, alerts_url, f"{ACCOUNT}/lists"):
        assert client.get(path, headers=second).json() == []
        assert len(client.get(path, headers=first).json()) == 1
    assert client.get(cards_url, headers=second).json() == {"cards_held": []}
    assert client.delete(pantry_path, headers=first).status_code == 204
    assert client.delete(alert_path, headers=first).status_code == 204
    assert client.delete(list_path, headers=first).status_code == 204
    with sqlite3.connect(db_path) as connection:
        assert not connection.execute("PRAGMA foreign_key_check").fetchall()


def test_merge_upserts_without_overwriting_account_edits_on_retry(client: TestClient) -> None:
    headers = bearer(register(client)["access_token"])
    merge_url = f"{ACCOUNT}/merge"
    guest = {
        "basket": {
            "items": [{"trade_item_id": "rice", "qty": 4, "cached_name": "Arroz de invitado"}],
            "cards_held": ["CMR", "CMR"],
            "include_listed_unknown": False,
            "max_stores": 4,
        },
        "favorites": [{"trade_item_id": "rice", "cached_name": "Arroz"}],
        "pantry": [{"custom_label": "Lentejas", "quantity": 2}],
        "alerts": [
            {"trade_item_id": "rice", "product_name": "Arroz", "retailer": "any", "target_price_cents": 850}
        ],
    }
    fresh = client.post(merge_url, headers=headers, json=guest)
    assert fresh.status_code == 200
    state = fresh.json()
    active = state["active_list"]
    assert active["is_active"] is True
    assert active["include_listed_unknown"] is False and active["max_stores"] == 4
    assert state["cards_held"] == ["CMR"]
    assert client.post(merge_url, headers=headers, json=guest).json() == state

    expanded = {
        **guest,
        "basket": {
            "items": [
                {"trade_item_id": "rice", "qty": 7, "cached_name": "Nombre distinto"},
                {"trade_item_id": "rice", "qty": 2},
                {"trade_item_id": "sugar", "qty": 3},
            ],
            "cards_held": ["Oh!"],
            "include_listed_unknown": True,
            "max_stores": 1,
        },
        "favorites": [{"trade_item_id": "rice", "cached_name": "Otro nombre"}],
        "pantry": [{"custom_label": "  LENTEJAS  ", "quantity": 10}],
        "alerts": [{**guest["alerts"][0], "target_price_cents": 650}],
    }
    extended = client.post(merge_url, headers=headers, json=expanded).json()
    items = {entry["trade_item_id"]: entry for entry in extended["active_list"]["items"]}
    assert items["rice"]["qty"] == 7 and items["rice"]["cached_name"] == "Arroz de invitado"
    assert items["sugar"]["qty"] == 3
    assert extended["active_list"]["include_listed_unknown"] is False
    assert extended["active_list"]["max_stores"] == 4
    assert extended["cards_held"] == ["CMR", "Oh!"]
    for key in ("favorites", "pantry", "alerts"):
        assert extended[key] == state[key]

    assert client.patch(
        f"{ACCOUNT}/lists/{active['list_id']}", headers=headers,
        json={"items": [{"trade_item_id": "rice", "qty": 1}]},
    ).status_code == 200
    assert client.delete(f"{ACCOUNT}/cards/CMR", headers=headers).status_code == 204
    assert client.delete(
        f"{ACCOUNT}/alerts/{state['alerts'][0]['alert_id']}", headers=headers
    ).status_code == 204
    retried = client.post(merge_url, headers=headers, json=expanded).json()
    assert [(item["trade_item_id"], item["qty"]) for item in retried["active_list"]["items"]] == [("rice", 1)]
    assert retried["alerts"] == [] and retried["cards_held"] == ["Oh!"]


def test_merge_handles_concurrent_requests_and_rolls_back_failed_write(
    client: TestClient, db_path: Path
) -> None:
    headers = bearer(register(client)["access_token"])
    merge_url = f"{ACCOUNT}/merge"
    payload = {
        "basket": {"items": [{"trade_item_id": "rice", "qty": 3}]},
        "favorites": [{"trade_item_id": "rice", "cached_name": "Arroz"}],
        "pantry": [{"custom_label": "Arroz"}],
    }
    trigger = """
        CREATE TRIGGER test_failed_merge BEFORE INSERT ON pantry_items BEGIN
            SELECT RAISE(ABORT, 'private database detail');
        END
    """
    with sqlite3.connect(db_path) as connection:
        connection.execute(trigger)
    failed = client.post(merge_url, headers=headers, json=payload)
    assert failed.status_code == 503
    assert "private database detail" not in failed.text
    assert "no-store" in failed.headers["Cache-Control"]
    assert client.get(f"{ACCOUNT}/lists", headers=headers).json() == []
    with sqlite3.connect(db_path) as connection:
        assert connection.execute("SELECT count(*) FROM favorites").fetchone() == (0,)
        connection.execute("DROP TRIGGER test_failed_merge")
    with ThreadPoolExecutor(max_workers=4) as pool:
        responses = list(pool.map(lambda _: client.post(merge_url, headers=headers, json=payload), range(4)))
    assert all(response.status_code == 200 for response in responses)
    states = [response.json() for response in responses]
    assert all(state == states[0] for state in states)
    assert len(states[0]["active_list"]["items"]) == len(states[0]["favorites"]) == len(states[0]["pantry"]) == 1


def test_openapi_contract_matches_public_routes_and_auth_security() -> None:
    spec = create_app().openapi()
    assert spec == json.loads(OPENAPI_PATH.read_text(encoding="utf-8"))
    assert "/metrics" not in spec["paths"]
    assert spec["paths"][f"{ACCOUNT}/merge"]["post"]["security"] == [
        {"BearerAuth": []}, {"CookieAuth": []}
    ]
    assert spec["components"]["securitySchemes"]["CookieAuth"]["name"] == "canastape_session"
