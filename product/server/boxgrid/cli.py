from __future__ import annotations

import argparse
import json
import os
from datetime import date, timedelta
from pathlib import Path

from . import assignments, config, db
from . import shoes as shoes_service
from .activities import list_activities
from .api import load_profile
from .garmin_source import GarminSource, SyncAuthError, load_garmin_client
from .invites import create_invite
from .shoe_catalog import DEFAULT_CATALOG_DIR, import_catalog, load_catalog, validate_catalog
from .sync import sync_garmin


def format_sync_result(result: dict) -> str:
    errors = result.get("errors") or []
    return (
        f"同步完成：{result.get('activities', 0)} 次跑步，"
        f"{result.get('gear', 0)} 件装备；错误 {len(errors)} 条。"
    )


def format_invite(invite: dict) -> str:
    email = invite.get("email") or "任意邮箱"
    return (
        f"邀请码：{invite['code']}\n"
        f"邮箱：{email}\n"
        f"有效期至：{invite['expires_at']}"
    )


def _open_db(*, load_default_catalog: bool = True):
    settings = config.get_settings()
    conn = db.connect(settings.db_path)
    db.init_db(conn, load_default_catalog=load_default_catalog)
    return settings, conn


def _is_cn() -> bool:
    return os.environ.get("GARMIN_IS_CN", "").lower() in ("1", "true", "yes")


def cmd_sync(args: argparse.Namespace) -> int:
    settings, conn = _open_db()
    try:
        client = load_garmin_client(settings.garmin_token_dir, _is_cn())
    except SyncAuthError as exc:
        print(f"Garmin 登录失败：{exc}")
        return 1

    result = sync_garmin(
        conn,
        settings.default_user_id,
        GarminSource(client),
        args.since,
        args.until,
    )
    shoes_service.import_gear(conn, settings.default_user_id)
    assignments.assign_from_garmin_gear(conn, settings.default_user_id)
    shoes_service.recompute_mileage(conn, settings.default_user_id)

    print(format_sync_result(result))
    for error in (result.get("errors") or [])[:10]:
        print(" -", error)
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    settings, conn = _open_db()
    user_id = settings.default_user_id
    last_sync = conn.execute(
        "SELECT last_sync_at FROM connections WHERE user_id = ? AND provider = 'garmin'",
        (user_id,),
    ).fetchone()

    payload = {
        "profile": load_profile(conn, user_id),
        "last_sync": last_sync["last_sync_at"] if last_sync else None,
        "shoes": shoes_service.list_shoes(conn, user_id),
        "activities": list_activities(conn, user_id, limit=200),
        "unassigned": assignments.list_unassigned(conn, user_id, limit=50),
    }

    out = Path(args.out).expanduser()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"报告已写入 {out}")
    return 0


def cmd_invite(args: argparse.Namespace) -> int:
    settings, conn = _open_db()
    invite = create_invite(conn, args.email, args.days)
    print(format_invite(invite))
    return 0


def cmd_catalog(args: argparse.Namespace) -> int:
    directory = args.data or DEFAULT_CATALOG_DIR
    try:
        catalog = load_catalog(directory)
    except FileNotFoundError as exc:
        print(f"型号库文件缺失：{exc.filename}")
        return 1
    errors = validate_catalog(catalog)
    if args.catalog_action == "validate":
        if errors:
            for error in errors:
                print(error)
            return 1
        print(f"CSV 校验通过：{len(catalog.models)} 款型号")
        return 0
    if errors:
        for error in errors:
            print(error)
        return 1
    settings, conn = _open_db(load_default_catalog=False)
    try:
        counts = import_catalog(conn, directory)
    finally:
        conn.close()
    print(
        "导入完成："
        f"型号 {counts['models']}，别名 {counts['aliases']}，"
        f"测量 {counts['measurements']}，来源 {counts['sources']}。"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="boxgrid", description="盒练 M0 CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    sync = sub.add_parser("sync", help="同步 Garmin 活动与装备")
    sync.add_argument(
        "--since",
        default=(date.today() - timedelta(days=90)).isoformat(),
        help="起始日期 YYYY-MM-DD（默认 90 天前）",
    )
    sync.add_argument(
        "--until",
        default=date.today().isoformat(),
        help="结束日期 YYYY-MM-DD（默认今天）",
    )
    sync.set_defaults(func=cmd_sync)

    report = sub.add_parser("report", help="导出当前数据快照")
    report.add_argument("--out", default="product/var/m0-report.json")
    report.set_defaults(func=cmd_report)

    invite = sub.add_parser("invite", help="邀请码")
    invite_sub = invite.add_subparsers(dest="invite_command", required=True)
    invite_create = invite_sub.add_parser("create", help="创建邀请码")
    invite_create.add_argument("--email", default=None, help="限定邮箱；不填则任意邮箱")
    invite_create.add_argument("--days", type=int, default=7, help="有效期天数")
    invite_create.set_defaults(func=cmd_invite)

    catalog = sub.add_parser("catalog", help="校验或导入跑鞋型号 CSV")
    catalog_sub = catalog.add_subparsers(dest="catalog_command", required=True)
    for command in ("validate", "import"):
        child = catalog_sub.add_parser(command)
        child.add_argument("--data", type=Path, default=None)
        child.set_defaults(catalog_action=command)
    catalog.set_defaults(func=cmd_catalog)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
