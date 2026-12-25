"""M1b spike: Garmin web login -> CAS ticket -> DI token (or JWT_WEB fallback).

Run from product/server:
    uv run --with playwright python scripts/garmin_ticket_spike.py

A Chrome window opens. Log in to Garmin yourself; this script only reads the
post-login redirect URL and cookies. It never sees your password.
"""

from __future__ import annotations

import os
import re
import time
from urllib.parse import urlencode
from pathlib import Path

from garminconnect import Garmin
from playwright.sync_api import sync_playwright

DOMAIN = "garmin.cn" if os.environ.get("GARMIN_IS_CN", "").lower() in ("1", "true", "yes") else "garmin.com"
IS_CN = DOMAIN == "garmin.cn"
TOKEN_OUT = Path("/tmp/boxgrid-garmin-tokens.json")


def _service_url(url: str) -> str:
    return url.split("?", 1)[0]


def _exchange(ticket: str, service_url: str) -> Garmin | None:
    g = Garmin(is_cn=IS_CN)
    try:
        g.client._exchange_service_ticket(ticket, service_url=service_url)
    except Exception as exc:
        print(f"  exchange failed ({service_url}): {type(exc).__name__}: {str(exc)[:240]}")
        return None
    return g


def _probe(g: Garmin, label: str) -> bool:
    try:
        profile = g.get_user_profile()
        print(f"  {label}: profile ok, id={profile.get('id')}")
        gear = g.get_gear(str(profile.get("id"))) or []
        print(f"  {label}: gear count={len(gear)}")
        activities = g.get_activities_by_date("2026-09-01", "2026-12-31") or []
        print(f"  {label}: activities count={len(activities)}")
        return True
    except Exception as exc:
        print(f"  {label}: API failed: {type(exc).__name__}: {str(exc)[:240]}")
        return False


def main() -> int:
    captured: dict[str, str] = {}

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=False, channel="chrome", args=["--start-maximized"]
        )
        context = browser.new_context(no_viewport=True)
        page = context.new_page()

        def route_handler(route):
            url = route.request.url
            if "ticket=" in url:
                captured.setdefault("url", url)
                route.abort()
            else:
                route.continue_()

        context.route("**/*", route_handler)
        sso = f"https://sso.{DOMAIN}/sso"
        embed = f"{sso}/embed"
        params = urlencode({
            "id": "gauth-widget",
            "embedWidget": "true",
            "gauthHost": embed,
            "service": embed,
            "source": embed,
            "redirectAfterAccountLoginUrl": embed,
            "redirectAfterAccountCreationUrl": embed,
        })
        signin = f"{sso}/signin?{params}"
        print(f"打开 {signin}", flush=True)
        print("请在弹出的 Chrome 里登录 Garmin；有 2FA 也在这里完成。", flush=True)
        try:
            page.goto(signin, wait_until="domcontentloaded", timeout=60000)
        except Exception as exc:
            print(f"打开登录页失败：{type(exc).__name__}: {str(exc)[:300]}", flush=True)
            browser.close()
            return 1
        page.bring_to_front()

        deadline = time.time() + 900
        last_note = 0.0
        while time.time() < deadline and "ticket" not in captured and "url" not in captured:
            page.wait_for_timeout(500)
            if time.time() - last_note > 30:
                print("等待登录中…（Chrome 窗口应在前台）", flush=True)
                last_note = time.time()
            current = page.url
            if "ticket=" in current:
                captured["url"] = current
                break
            try:
                content = page.content()
                match = re.search(r"ticket=(ST-[^\"'&<>]+)", content)
                if match:
                    captured["ticket"] = match.group(1)
                    captured["service"] = embed
                    break
            except Exception:
                pass

        cookies = context.cookies()
        browser.close()

    print("\n登录窗口已关闭。")
    if "ticket" not in captured and "url" not in captured:
        print("没有抓到 ticket。")
    else:
        if "ticket" in captured:
            ticket = captured["ticket"]
            service_url = captured["service"]
        else:
            url = captured["url"]
            ticket_match = re.search(r"ticket=([^&]+)", url)
            ticket = ticket_match.group(1) if ticket_match else ""
            service_url = _service_url(url)
        print(f"抓到 ticket（长度 {len(ticket)}），service={service_url}")
        candidates = [
            service_url,
            f"https://connect.{DOMAIN}/app",
            f"https://connect.{DOMAIN}/modern/",
            f"https://sso.{DOMAIN}/sso/embed",
            f"https://mobile.integration.{DOMAIN}/gcm/ios",
        ]
        seen = set()
        for svc in candidates:
            if svc in seen:
                continue
            seen.add(svc)
            print(f"尝试 DI exchange：{svc}")
            g = _exchange(ticket, svc)
            if g is not None:
                if _probe(g, "DI token"):
                    g.client.dump(str(TOKEN_OUT))
                    print(f"成功：token 已写入 {TOKEN_OUT}（不要提交）")
                    return 0

    jwt = next((c["value"] for c in cookies if c["name"] == "JWT_WEB"), None)
    if not jwt:
        print("没有 JWT_WEB cookie，无法走 cookie fallback。")
        return 1
    print(f"尝试 JWT_WEB cookie fallback（长度 {len(jwt)}）")
    g = Garmin(is_cn=IS_CN)
    g.client.jwt_web = jwt
    if _probe(g, "JWT_WEB"):
        print("成功：JWT_WEB 可用。WebView 可以按这个路径抓 cookie。")
        return 0
    print("JWT_WEB 也不可用。")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
