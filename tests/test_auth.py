from __future__ import annotations

import time

from streamkeeper.core.auth import AuthManager, DEFAULT_PASSWORD, hash_password, verify_password_hash


async def test_password_hash_roundtrip():
    encoded = hash_password("s3cret-pass")
    assert encoded.startswith("pbkdf2_sha256$")
    assert verify_password_hash("s3cret-pass", encoded)
    assert not verify_password_hash("wrong", encoded)
    assert not verify_password_hash("x", "broken")


async def test_auth_manager_default_login_cookie_and_password_change(db, settings):
    mgr = AuthManager(settings, db)
    await mgr.init()
    ok, code, locked = await mgr.login(DEFAULT_PASSWORD, ip="127.0.0.1")
    assert ok and code == "" and locked == 0
    ok, code, _ = await mgr.login("not-the-password", ip="127.0.0.1")
    assert not ok and code == "BAD_PASSWORD"
    token = mgr.issue_token()
    assert mgr.verify_token(token)
    assert mgr.is_authenticated(token)
    assert not mgr.verify_token(token + "tamper")
    assert not mgr.verify_token("")
    # 过期 token
    old = mgr.issue_token(now=time.time() - 30 * 86400)
    assert not mgr.verify_token(old)
    # 修改密码后旧 token 因 secret 轮换失效
    changed, msg = await mgr.change_password(DEFAULT_PASSWORD, "new-pass-123")
    assert changed and msg == ""
    ok, _, _ = await mgr.login("new-pass-123", ip="127.0.0.1")
    assert ok
    assert not mgr.verify_token(token)
    assert mgr.verify_token(mgr.issue_token())
    # 重启恢复（secret/密码哈希持久化）
    mgr2 = AuthManager(settings, db)
    await mgr2.init()
    ok, _, _ = await mgr2.login("new-pass-123", ip="127.0.0.1")
    assert ok


async def test_login_lockout_after_repeated_failures(db, settings):
    mgr = AuthManager(settings, db)
    await mgr.init()
    for _ in range(5):
        ok, code, _ = await mgr.login("nope", ip="127.0.0.9")
        assert not ok and code == "BAD_PASSWORD"
    assert mgr.check_locked("127.0.0.9") > 0
    # 锁定期间即使密码正确也拒绝
    ok, code, locked = await mgr.login(DEFAULT_PASSWORD, ip="127.0.0.9")
    assert not ok and code == "AUTH_LOCKED" and locked > 0
    # 其它 IP 不受影响
    ok, _, _ = await mgr.login(DEFAULT_PASSWORD, ip="127.0.0.10")
    assert ok
