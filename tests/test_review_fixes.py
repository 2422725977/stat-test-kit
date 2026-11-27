import asyncio
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from server.config import Settings
from server.main import create_app
from stat_test_kit.core.anova import run_oneway_anova
from stat_test_kit.core.t_test import run_two_sample_t


def test_identical_constant_groups_raise_clean_value_error():
    with pytest.raises(ValueError, match="零方差|完全相同|zero variance"):
        run_two_sample_t([5.0, 5.0, 5.0, 5.0], [5.0, 5.0, 5.0, 5.0], method="auto")

    with pytest.raises(ValueError, match="零方差|完全相同|zero variance"):
        run_oneway_anova({"A": [5.0] * 4, "B": [5.0] * 4, "C": [5.0] * 4}, method="auto")


def test_auto_anova_routes_large_zero_variance_group_to_kruskal():
    rng = np.random.default_rng(99)
    res = run_oneway_anova(
        {
            "恒定组": [5.0] * 32,
            "对照A": rng.normal(6.0, 1.0, 32),
            "对照B": rng.normal(7.5, 1.2, 32),
        },
        method="auto",
    )
    assert res.method_id == "kruskal_wallis"
    assert np.isfinite(res.statistic) and np.isfinite(res.p_value)


def test_csrf_rejects_null_origin_on_auth_and_compute_cookie_routes(tmp_path):
    settings = Settings(
        db_path=str(tmp_path / "csrf.db"),
        secret_key="test-csrf-secret-key-at-least-32-chars!!",
        mail_mode="console",
    )
    client = TestClient(create_app(settings))
    client.post("/api/v1/auth/send-code", json={"email": "u@edu.cn"})
    code = client.app.state.mailer.last_console_code("u@edu.cn")
    assert client.post("/api/v1/auth/verify-code", json={"email": "u@edu.cn", "code": code}).status_code == 200

    # Sandboxed iframe sends Origin: null -> must be rejected 403
    r_key = client.post("/api/v1/auth/api-keys", json={"name": "x"}, headers={"Origin": "null"})
    assert r_key.status_code == 403

    r_comp = client.post(
        "/api/v1/tests/t-test",
        json={"mode": "two_sample", "group1": [1, 2, 3], "group2": [4, 5, 6]},
        headers={"Origin": "null"},
    )
    assert r_comp.status_code == 403


def test_guest_cache_hit_allows_teacher_high_nsim_classroom_share(tmp_path):
    settings = Settings(
        db_path=str(tmp_path / "cache.db"),
        secret_key="test-cache-secret-key-at-least-32-chars!",
        mail_mode="console",
        guest_max_sim=2000,
        user_max_sim=10000,
        guest_daily_heavy=1,
    )
    app = create_app(settings)
    teacher = TestClient(app)
    teacher.post("/api/v1/auth/send-code", json={"email": "prof@edu.cn"})
    code = app.state.mailer.last_console_code("prof@edu.cn")
    teacher.post("/api/v1/auth/verify-code", json={"email": "prof@edu.cn", "code": code})

    sim_body = {"n": 25, "alpha": 0.05, "n_sim": 4000, "seed": 777}
    r_prof = teacher.post("/api/v1/sim/type1-error", json=sim_body)
    assert r_prof.status_code == 200 and r_prof.headers["X-Cache-Status"] == "MISS"

    # Guest student opens shared URL with n_sim=4000 (> guest_max_sim=2000) -> gets cached HIT!
    student = TestClient(app)
    r_stu = student.post("/api/v1/sim/type1-error", json=sim_body)
    assert r_stu.status_code == 200
    assert r_stu.headers["X-Cache-Status"] == "HIT"
    assert r_stu.headers["X-Quota-Remaining-Heavy"] == "1"


def test_guard_rechecks_cache_after_semaphore_preventing_stampede(tmp_path):
    settings = Settings(
        db_path=str(tmp_path / "stampede.db"),
        secret_key="test-stampede-secret-key-at-least-32-ch!",
        max_concurrent_heavy=1,
    )
    app = create_app(settings)
    guard = app.state.guard
    calls = {"count": 0}

    def slow_sim():
        import time
        calls["count"] += 1
        time.sleep(0.08)
        return {"val": 42}

    async def run_both():
        return await asyncio.gather(
            guard.run_guarded("heavy", slow_sim, cache_key="same:seed"),
            guard.run_guarded("heavy", slow_sim, cache_key="same:seed"),
        )

    (r1, hit1), (r2, hit2) = asyncio.run(run_both())
    assert calls["count"] == 1
    assert r1 == r2 == {"val": 42}
    assert sorted([hit1, hit2]) == [False, True]


def test_pydantic_422_returns_human_readable_message_field(tmp_path):
    settings = Settings(
        db_path=str(tmp_path / "val.db"),
        secret_key="test-val-secret-key-at-least-32-chars!!!",
    )
    client = TestClient(create_app(settings))
    r = client.post("/api/v1/tests/t-test", json={"mode": "two_sample", "alpha": 0.9})
    assert r.status_code == 422
    body = r.json()
    assert body["code"] == "validation_error"
    assert isinstance(body["message"], str) and len(body["message"]) > 0


def test_smtp_mode_rejects_default_or_short_secret_key():
    s = Settings(
        mail_mode="smtp",
        smtp_host="smtp.example.com",
        smtp_username="u",
        smtp_password="p",
        smtp_from="u@example.com",
        secret_key="dev-insecure-secret-key-change-me-32bytes",
    )
    with pytest.raises(ValueError, match="SECRET_KEY"):
        s.validate_startup()

    s2 = Settings(
        mail_mode="smtp",
        smtp_host="smtp.example.com",
        smtp_username="u",
        smtp_password="p",
        smtp_from="u@example.com",
        secret_key="change-me-to-a-strong-32-char-random-secret-key",
    )
    with pytest.raises(ValueError, match="SECRET_KEY"):
        s2.validate_startup()


def test_trusted_proxy_uses_rightmost_xff_and_sets_secure_cookie(tmp_path):
    settings = Settings(
        db_path=str(tmp_path / "proxy.db"),
        secret_key="test-proxy-secret-key-at-least-32-chars!",
        trust_proxy_headers=True,
        ip_burst_per_minute=2,
    )
    client = TestClient(create_app(settings))
    # Attacker spoofs left-most IP while reverse proxy appends real IP 203.0.113.9 on the right
    r1 = client.get("/api/v1/quota", headers={"X-Forwarded-Proto": "https", "X-Forwarded-For": "1.1.1.1, 203.0.113.9"})
    assert r1.status_code == 200
    assert "secure" in r1.headers.get("set-cookie", "").lower()

    payload = {"mode": "two_sample", "group1": [1, 2, 3, 4], "group2": [5, 6, 7, 8]}
    assert client.post("/api/v1/tests/t-test", json=payload, headers={"X-Forwarded-For": "1.1.1.1, 203.0.113.9"}).status_code == 200
    assert client.post("/api/v1/tests/t-test", json=payload, headers={"X-Forwarded-For": "2.2.2.2, 203.0.113.9"}).status_code == 200
    # 3rd request from same real IP (despite changing spoofed left-most IP) hits burst cap 2
    assert client.post("/api/v1/tests/t-test", json=payload, headers={"X-Forwarded-For": "3.3.3.3, 203.0.113.9"}).status_code == 429


def test_frontend_and_compose_fixes_present():
    root = Path(__file__).resolve().parent.parent
    app_js = (root / "web/js/app.js").read_text(encoding="utf-8")
    render_js = (root / "web/js/render.js").read_text(encoding="utf-8")
    api_js = (root / "web/js/api.js").read_text(encoding="utf-8")
    compose = (root / "docker-compose.yml").read_text(encoding="utf-8")

    # Chi-square grid preserves state on resize
    assert "captureChiGridState" in app_js
    # Simulation metrics use explicit rate vs scalar formatting (no blanket (0,1)->%)
    assert "METRIC_META" in render_js
    # api.js safely extracts FastAPI array detail
    assert "Array.isArray(errData.detail)" in api_js
    # docker-compose uses named volume to preserve appuser ownership
    assert "stk_data:/app/data" in compose
