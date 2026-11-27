import asyncio
import pytest
from server.config import Settings
from server.db import Database
from server.auth import AuthService
from server.mailer import Mailer
from server.guard import ResourceGuard


def make_stack(tmp_path, **overrides):
    s = Settings(
        db_path=str(tmp_path / "stk.db"),
        secret_key="test-secret-key-at-least-32-bytes-long",
        mail_mode="console",
        **overrides,
    )
    db = Database(s.db_path)
    return s, db, AuthService(s, db), Mailer(s, db), ResourceGuard(s, db)


def test_otp_lockout_and_global_daily_mail_fuse(tmp_path):
    _, db, auth, mailer, _ = make_stack(tmp_path, max_daily_emails=2, otp_email_cooldown_seconds=0)
    code1 = mailer.send_otp("a@edu.cn", "1.2.3.4")
    assert len(code1) == 6
    # 5 wrong attempts invalidate the code
    for _ in range(5):
        assert auth.verify_otp("a@edu.cn", "000000") is None
    assert auth.verify_otp("a@edu.cn", code1) is None

    mailer.send_otp("b@edu.cn", "1.2.3.4")
    with pytest.raises(RuntimeError, match="发信|daily"):
        mailer.send_otp("c@edu.cn", "1.2.3.4")


def test_api_key_lifecycle_hash_only_and_max_three(tmp_path):
    _, db, auth, _, _ = make_stack(tmp_path)
    uid = db.get_or_create_user("prof@edu.cn")
    keys = [auth.issue_api_key(uid, f"k{i}") for i in range(3)]
    assert keys[0][0].startswith("stk_live_")
    stored = db.list_api_keys(uid)
    assert all(keys[0][0] not in str(row) for row in stored)
    with pytest.raises(ValueError, match="3"):
        auth.issue_api_key(uid, "k4")

    assert auth.authenticate_bearer(keys[0][0]).user_id == uid
    db.revoke_api_key(uid, keys[0][1]["id"])
    assert auth.authenticate_bearer(keys[0][0]) is None


def test_guard_cache_hit_bypasses_heavy_quota_and_semaphore(tmp_path):
    _, db, _, _, guard = make_stack(tmp_path, guest_daily_heavy=1, max_concurrent_heavy=1)
    calls = {"n": 0}

    def heavy_work():
        calls["n"] += 1
        return {"ok": True, "n": calls["n"]}

    res1, cached1 = asyncio.run(
        guard.run_guarded("heavy", heavy_work, cache_key="sim:v1:seed42")
    )
    assert res1["n"] == 1 and cached1 is False
    res2, cached2 = asyncio.run(
        guard.run_guarded("heavy", heavy_work, cache_key="sim:v1:seed42")
    )
    assert res2["n"] == 1 and cached2 is True
    assert calls["n"] == 1
