#!/usr/bin/env python3
"""对运行中的 StreamVault 服务做只读冒烟检查（自动完成访问密码登录）。

用法：python scripts/smoke_api.py --base http://127.0.0.1:8000 [--password streamvault] [--with-live-discover]
"""
from __future__ import annotations

import argparse
import sys


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--password", default="streamvault", help="访问密码（默认 streamvault；服务关闭鉴权时忽略）")
    parser.add_argument("--with-live-discover", action="store_true", help="同时请求直播推荐（会产生一次现网请求）")
    args = parser.parse_args()
    try:
        import httpx
    except Exception as exc:
        print(f"缺少 httpx：{exc}")
        return 2
    base = args.base.rstrip("/")
    checks = [
        ("GET", "/api/health"),
        ("GET", "/api/auth/status"),
        ("GET", "/api/overview"),
        ("GET", "/api/system/status"),
        ("GET", "/api/works?limit=5"),
        ("GET", "/api/tasks?limit=5"),
        ("GET", "/api/rules"),
        ("GET", "/api/live/sessions?limit=5"),
        ("GET", "/api/subscriptions"),
        ("GET", "/api/identities"),
        ("GET", "/api/risk"),
        ("GET", "/api/storage/status"),
        ("GET", "/"),
    ]
    if args.with_live_discover:
        checks.append(("GET", "/api/live/discover?platform=douyin&limit=3"))
    failed = 0
    with httpx.Client(timeout=30.0) as client:
        # 1) 公开探活与鉴权状态
        try:
            status = client.get(base + "/api/auth/status")
            status.raise_for_status()
            info = status.json()
            print(f"[OK] GET /api/auth/status -> 200 enabled={info.get('enabled')} authenticated={info.get('authenticated')}")
            if info.get("enabled") and not info.get("authenticated"):
                res = client.post(base + "/api/auth/login", json={"password": args.password})
                if res.status_code != 200:
                    print(f"[FAIL] POST /api/auth/login -> {res.status_code} {res.text[:160]}")
                    print("\n完成：登录失败，无法继续冒烟检查")
                    return 1
                print("[OK] POST /api/auth/login -> 200（会话 Cookie 已保存）")
        except Exception as exc:
            print(f"[FAIL] 鉴权状态/登录检查 -> {exc}")
            return 1
        # 2) 受保护接口
        for method, path in checks:
            try:
                res = client.request(method, base + path)
                ok = res.status_code == 200
                brief = res.text[:110].replace("\n", " ") if ok else res.text[:160].replace("\n", " ")
                print(f"[{'OK' if ok else 'FAIL'}] {method} {path} -> {res.status_code} {brief}")
                if not ok:
                    failed += 1
            except Exception as exc:
                print(f"[FAIL] {method} {path} -> {exc}")
                failed += 1
    print(f"\n完成：{len(checks) - failed}/{len(checks)} 通过")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
