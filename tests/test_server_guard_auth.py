from fastapi.testclient import TestClient
from server.config import Settings
from server.main import create_app


def make_client(tmp_path, **overrides):
    settings = Settings(
        db_path=str(tmp_path / "api.db"),
        secret_key="integration-test-secret-key-32-bytes",
        mail_mode="console",
        **overrides,
    )
    return TestClient(create_app(settings)), settings


def test_guest_quota_exhaustion_upgrade_via_otp_and_bearer_api_key(tmp_path):
    client, _ = make_client(tmp_path, guest_daily_light=2, user_daily_light=10)
    payload = {"mode": "two_sample", "group1": [10, 12, 11, 13, 14], "group2": [15, 16, 17, 15, 18]}

    # Invalid input (422) must NOT consume quota
    bad = client.post("/api/v1/tests/t-test", json={"mode": "two_sample", "group1": [1], "group2": [2]})
    assert bad.status_code == 422

    # 2 valid guest requests succeed, 3rd returns 429 quota_exceeded
    assert client.post("/api/v1/tests/t-test", json=payload).status_code == 200
    r2 = client.post("/api/v1/tests/t-test", json=payload)
    assert r2.status_code == 200 and r2.headers["X-Quota-Remaining-Light"] == "0"
    r3 = client.post("/api/v1/tests/t-test", json=payload)
    assert r3.status_code == 429 and r3.json()["code"] == "quota_exceeded"

    # OTP login upgrades session to registered user quota
    send = client.post("/api/v1/auth/send-code", json={"email": "stu@edu.cn"})
    assert send.status_code == 200
    code = client.app.state.mailer.last_console_code("stu@edu.cn")
    assert client.post("/api/v1/auth/verify-code", json={"email": "stu@edu.cn", "code": code}).status_code == 200
    assert client.post("/api/v1/tests/t-test", json=payload).status_code == 200

    # Cross-origin cookie mutation blocked by CSRF (403)
    csrf_blocked = client.post(
        "/api/v1/auth/api-keys",
        json={"name": "evil"},
        headers={"Origin": "https://evil.example"},
    )
    assert csrf_blocked.status_code == 403

    # Same-origin API key creation succeeds, and Bearer token works cleanly in a fresh cookie-less client
    created = client.post(
        "/api/v1/auth/api-keys",
        json={"name": "lab-script"},
        headers={"Origin": "http://testserver"},
    )
    assert created.status_code == 201
    token = created.json()["api_key"]
    bare = TestClient(client.app)
    r_api = bare.post(
        "/api/v1/tests/t-test",
        json=payload,
        headers={"Authorization": f"Bearer {token}", "Origin": "https://external.app"},
    )
    assert r_api.status_code == 200


def test_deterministic_sim_cache_and_proxy_spoof_ignored(tmp_path):
    client, _ = make_client(tmp_path, guest_daily_heavy=1, trust_proxy_headers=False, ip_burst_per_minute=2)
    sim_body = {"n": 25, "alpha": 0.05, "n_sim": 500, "seed": 42}
    r1 = client.post("/api/v1/sim/type1-error", json=sim_body)
    assert r1.status_code == 200 and r1.headers["X-Cache-Status"] == "MISS"
    # Second identical seed call hits cache and does NOT trigger heavy quota exhaustion
    r2 = client.post("/api/v1/sim/type1-error", json=sim_body)
    assert r2.status_code == 200 and r2.headers["X-Cache-Status"] == "HIT"
    # Spoofing X-Forwarded-For does not bypass ip_burst_per_minute=2
    r3 = client.post(
        "/api/v1/sim/type1-error",
        json=sim_body,
        headers={"X-Forwarded-For": "9.9.9.9"},
    )
    assert r3.status_code == 429


def test_all_compute_and_export_endpoints_smoke(tmp_path):
    client, _ = make_client(tmp_path)
    assert client.get("/api/v1/health").json()["status"] == "ok"
    assert len(client.get("/api/v1/examples").json()) >= 5

    chi = client.post("/api/v1/tests/chi-square", json={"mode": "independence", "observed": [[20, 10], [10, 25]]})
    assert chi.status_code == 200 and chi.json()["method_id"] == "chi2"

    an = client.post(
        "/api/v1/tests/anova",
        json={"groups": {"A": [10, 11, 12, 11], "B": [15, 16, 17, 16], "C": [10, 12, 11, 10]}},
    )
    assert an.status_code == 200 and len(an.json()["post_hoc"]) == 3

    bt = client.post("/api/v1/tests/bootstrap", json={"data": [10, 12, 14, 15, 19, 22], "n_boot": 400, "seed": 42})
    assert bt.status_code == 200 and bt.json()["n_boot"] == 400

    ss = client.post("/api/v1/sim/sample-size", json={"mode": "two_sample", "effect_size_d": 0.5, "target_power": 0.8})
    assert ss.status_code == 200 and ss.json()["required_n"] == 64

    card = client.post("/api/v1/export/card", json={"result": an.json(), "format": "markdown"})
    assert card.status_code == 200 and "APA" in card.text

    png = client.post("/api/v1/export/plot", json={"result": an.json(), "chart_kind": "primary", "format": "png"})
    assert png.status_code == 200 and png.content.startswith(b"\x89PNG\r\n\x1a\n")
