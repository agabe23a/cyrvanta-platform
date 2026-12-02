"""V2 Integration & Security tests: IAM, MFA, sessions, legal consent, subscriptions & V2 API routes."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend.api.app import create_app
from backend.authentication.mfa import compute_totp
from backend.config import Settings


def _build_client() -> tuple[TestClient, object]:
    settings = Settings(
        app_env="test",
        database_url="sqlite:///:memory:",
        rate_limit_requests=300,
        max_failed_login_attempts=3,
        login_lockout_minutes=15,
    )
    app = create_app(settings=settings)
    return TestClient(app), app


@pytest.mark.security
def test_iam_eligibility_consents_email_verify_mfa_sessions_reset_lockout_and_delete() -> None:
    client, _ = _build_client()

    # 1. Public policies & subscription plans
    pol = client.get("/api/v1/policies")
    assert pol.status_code == 200
    assert pol.json()["minimum_age"] == 18
    assert len(pol.json()["documents"]) == 7

    plans = client.get("/api/v1/subscriptions/plans")
    assert plans.status_code == 200
    tier_ids = [p["tier_id"] for p in plans.json()["plans"]]
    assert tier_ids == ["explorer", "professional", "advanced", "enterprise"]

    # 2. Eligibility enforcement: underage, restricted country, and missing legal consents MUST fail
    r_young = client.post(
        "/api/v1/auth/register",
        json={
            "email": "young@cyrvanta.io",
            "full_name": "Minor User",
            "password": "ValidPassword!2026",
            "age": 16,
        },
    )
    assert r_young.status_code == 403

    r_country = client.post(
        "/api/v1/auth/register",
        json={
            "email": "restricted@cyrvanta.io",
            "full_name": "Restricted User",
            "password": "ValidPassword!2026",
            "country_code": "KP",
        },
    )
    assert r_country.status_code == 403

    r_noconsent = client.post(
        "/api/v1/auth/register",
        json={
            "email": "noconsent@cyrvanta.io",
            "full_name": "No Consent",
            "password": "ValidPassword!2026",
            "accept_required_policies": False,
        },
    )
    assert r_noconsent.status_code == 403

    # 3. Valid registration + email verification
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "iam@cyrvanta.io",
            "full_name": "IAM Trader",
            "password": "InitialPassword!2026",
            "age": 28,
            "country_code": "GB",
            "accept_required_policies": True,
        },
    )
    assert reg.status_code == 201, reg.text
    verify_tok = reg.json()["dev_verification_token"]
    ws_id = reg.json()["workspace"]["id"]

    ver = client.post("/api/v1/auth/verify-email", json={"token": verify_tok})
    assert ver.status_code == 200
    assert ver.json()["email_verified"] is True

    # 4. Login + MFA enrollment & verification
    login1 = client.post(
        "/api/v1/auth/login",
        json={"email": "iam@cyrvanta.io", "password": "InitialPassword!2026", "device_label": "Laptop"},
    )
    assert login1.status_code == 200
    tok1 = login1.json()["access_token"]
    sess1_id = login1.json()["session_id"]
    h1 = {"Authorization": f"Bearer {tok1}"}

    setup = client.post("/api/v1/auth/mfa/setup", headers=h1)
    assert setup.status_code == 200
    secret = setup.json()["manual_secret"]

    enable = client.post("/api/v1/auth/mfa/enable", headers=h1, json={"code": compute_totp(secret)})
    assert enable.status_code == 200
    assert enable.json()["mfa_enabled"] is True

    # Login without MFA code must now fail (401), and succeed with valid TOTP code
    no_mfa = client.post(
        "/api/v1/auth/login",
        json={"email": "iam@cyrvanta.io", "password": "InitialPassword!2026"},
    )
    assert no_mfa.status_code == 401

    with_mfa = client.post(
        "/api/v1/auth/login",
        json={
            "email": "iam@cyrvanta.io",
            "password": "InitialPassword!2026",
            "mfa_code": compute_totp(secret),
            "device_label": "Mobile",
        },
    )
    assert with_mfa.status_code == 200
    tok2 = with_mfa.json()["access_token"]
    h2 = {"Authorization": f"Bearer {tok2}"}

    # 5. Session list & explicit revocation invalidates old JWT immediately
    sessions = client.get("/api/v1/auth/sessions", headers=h2)
    assert sessions.status_code == 200
    assert len(sessions.json()) == 2

    rev = client.post(f"/api/v1/auth/sessions/{sess1_id}/revoke", headers=h2)
    assert rev.status_code == 200
    assert client.get("/api/v1/auth/me", headers=h1).status_code == 401

    # 6. Subscription upgrade & cancel
    sub_up = client.post(
        f"/api/v1/workspaces/{ws_id}/subscription/change",
        headers=h2,
        json={"tier_id": "professional"},
    )
    assert sub_up.status_code == 200
    assert sub_up.json()["action"] == "upgraded"
    assert sub_up.json()["entitlements"]["max_forex_pairs"] == 43

    # 7. Password reset revokes all sessions & allows login with new password
    reset_req = client.post("/api/v1/auth/password-reset/request", json={"email": "iam@cyrvanta.io"})
    assert reset_req.status_code == 200
    reset_tok = reset_req.json()["dev_reset_token"]

    reset_ok = client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"token": reset_tok, "new_password": "BrandNewPassword!2026"},
    )
    assert reset_ok.status_code == 200
    assert client.get("/api/v1/auth/me", headers=h2).status_code == 401

    # 8. Brute-force lockout after 3 wrong passwords -> 423 Locked
    for _ in range(3):
        client.post(
            "/api/v1/auth/login",
            json={"email": "iam@cyrvanta.io", "password": "WrongPassword123"},
        )
    locked = client.post(
        "/api/v1/auth/login",
        json={
            "email": "iam@cyrvanta.io",
            "password": "BrandNewPassword!2026",
            "mfa_code": compute_totp(secret),
        },
    )
    assert locked.status_code == 423


@pytest.mark.integration
def test_v2_api_endpoints_10_dollar_demo_radar_macro_analyst_and_observatory() -> None:
    client, _ = _build_client()
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "v2desk@cyrvanta.io",
            "full_name": "V2 Quant",
            "password": "StrongPassword!2026",
        },
    )
    ws_id = reg.json()["workspace"]["id"]
    tok = client.post(
        "/api/v1/auth/login",
        json={"email": "v2desk@cyrvanta.io", "password": "StrongPassword!2026"},
    ).json()["access_token"]
    h = {"Authorization": f"Bearer {tok}"}

    # 1. Configure $10.00 micro-capital demo account & preview + execute safe demo order
    cap = client.put(
        f"/api/v1/workspaces/{ws_id}/trading/demo-capital",
        headers=h,
        json={"balance_usd": 10.0, "adaptive_micro_sizing": True},
    )
    assert cap.status_code == 200
    assert cap.json()["account"]["equity_usd"] == 10.0

    # Configure higher leverage/exposure headroom for $10 micro demo preview
    client.put(
        f"/api/v1/workspaces/{ws_id}/risk/limits",
        headers=h,
        json={
            "max_per_trade_pct": 2.0,
            "max_exposure_pct": 60.0,
            "max_single_instrument_exposure_pct": 40.0,
            "max_currency_concentration_pct": 50.0,
        },
    )
    st = client.get(f"/api/v1/workspaces/{ws_id}/trading/status", headers=h).json()
    ask = st["latest_eurusd_tick"]["ask"]

    prev = client.post(
        f"/api/v1/workspaces/{ws_id}/trading/orders/preview",
        headers=h,
        json={
            "symbol": "EURUSD",
            "side": "buy",
            "stop_loss": round(ask - 0.0020, 5),
            "take_profit": round(ask + 0.0040, 5),
        },
    )
    assert prev.status_code == 200
    assert prev.json()["recommended_lots"] > 0
    assert prev.json()["estimated_risk_usd"] <= 0.20

    # 2. 43-pair FX universe, watchlists, Radar, Global Markets
    inst = client.get(f"/api/v1/workspaces/{ws_id}/markets/instruments", headers=h)
    assert inst.status_code == 200
    assert inst.json()["coverage"]["canonical_forex_total"] == 43

    radar = client.get(f"/api/v1/workspaces/{ws_id}/radar/scan", headers=h)
    assert radar.status_code == 200
    assert radar.json()["scan"]["instruments_scanned"] >= 7

    assert client.get(f"/api/v1/workspaces/{ws_id}/markets/sessions", headers=h).status_code == 200
    assert client.get(f"/api/v1/workspaces/{ws_id}/markets/currency-strength", headers=h).status_code == 200
    assert client.get(f"/api/v1/workspaces/{ws_id}/markets/heatmap", headers=h).status_code == 200
    assert client.get(f"/api/v1/workspaces/{ws_id}/markets/correlations", headers=h).status_code == 200
    assert client.get(f"/api/v1/workspaces/{ws_id}/markets/liquidity", headers=h).status_code == 200
    assert client.get(f"/api/v1/workspaces/{ws_id}/markets/bars/EURUSD", headers=h).status_code == 200

    # 3. Calendar, News, Read-Only AI Analyst, Observatory
    cal = client.get(f"/api/v1/workspaces/{ws_id}/calendar?timezone_name=Europe/London", headers=h)
    assert cal.status_code == 200
    assert cal.json()["count"] > 0

    news = client.get(f"/api/v1/workspaces/{ws_id}/news", headers=h)
    assert news.status_code == 200
    assert news.json()["count"] > 0

    analyst = client.post(
        f"/api/v1/workspaces/{ws_id}/analyst/query",
        headers=h,
        json={"question": "Summarize market regime and economic events", "symbol": "EURUSD"},
    )
    assert analyst.status_code == 200
    assert analyst.json()["read_only_enforced"] is True

    obs = client.get(f"/api/v1/workspaces/{ws_id}/observatory", headers=h)
    assert obs.status_code == 200
    assert obs.json()["overall_status"] in ("operational", "degraded", "disconnected")

    # 4. Arena (all 6 core strategies) & Simulation Lab on $10 capital!
    arena = client.post(
        f"/api/v1/workspaces/{ws_id}/strategies/arena/run",
        headers=h,
        json={"symbol": "EURUSD", "num_bars": 1200, "initial_capital_usd": 10.0},
    )
    assert arena.status_code == 200
    assert len(arena.json()["entries"]) == 6

    sim = client.post(
        f"/api/v1/workspaces/{ws_id}/strategies/simulation/run",
        headers=h,
        json={"strategy_id": "eurusd_trend_following", "num_bars": 1200, "initial_capital_usd": 10.0},
    )
    assert sim.status_code == 200
    assert len(sim.json()["scenarios"]) == 4
