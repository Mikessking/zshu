#!/usr/bin/env python3
"""把域名、Bundle ID 与 Team ID 一次性写入 iOS 工程。

在拿到正式域名和 Apple 账号信息后运行，避免手工改 6 处占位值：

    python clients/ios/scripts/configure.py \
        --domain app.example.com \
        --bundle-id com.yourcompany.zshu \
        --team-id ABCDE12345

默认只预览（--dry-run），确认后再去掉该参数写入文件。
"""

import argparse
import plistlib
import re
import sys
from pathlib import Path

IOS_DIR = Path(__file__).resolve().parents[1]
INFO_PLIST = IOS_DIR / "Zshu" / "Info.plist"
ENTITLEMENTS = IOS_DIR / "Zshu" / "Zshu.entitlements"
PROJECT_YML = IOS_DIR / "project.yml"
KEYCHAIN = IOS_DIR / "Zshu" / "KeychainStore.swift"

DOMAIN_RE = re.compile(r"^(?=.{1,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,}$")
BUNDLE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.-]*\.[A-Za-z0-9.-]+$")
TEAM_RE = re.compile(r"^[A-Z0-9]{10}$")
SCHEME_RE = re.compile(r"^[a-z][a-z0-9+.-]{1,30}$")


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="配置天枢 iOS 工程")
    parser.add_argument("--domain", required=True, help="HTTPS 域名，如 app.example.com")
    parser.add_argument("--bundle-id", required=True, help="Bundle ID，如 com.company.zshu")
    parser.add_argument("--team-id", default="", help="Apple Team ID（10 位大写字母数字）")
    parser.add_argument("--scheme", default="zshu", help="自定义深链 scheme，默认 zshu")
    parser.add_argument("--dry-run", action="store_true", help="只预览，不写入文件")
    return parser.parse_args(argv)


def validate(args) -> None:
    args.domain = args.domain.strip().lower()
    if args.domain.startswith(("http://", "https://")) or "/" in args.domain:
        raise SystemExit("域名不要包含协议或路径，只填主机名")
    if not DOMAIN_RE.match(args.domain):
        raise SystemExit("域名格式不正确：" + args.domain)
    if not BUNDLE_RE.match(args.bundle_id):
        raise SystemExit("Bundle ID 需要至少两段，如 com.company.zshu")
    if args.team_id and not TEAM_RE.match(args.team_id):
        raise SystemExit("Team ID 需要 10 位大写字母或数字")
    if not SCHEME_RE.match(args.scheme):
        raise SystemExit("scheme 只能使用小写字母、数字、+、-、.")


def update_plist(path: Path, bundle_id: str, domain: str, scheme: str) -> None:
    with path.open("rb") as handle:
        data = plistlib.load(handle)
    data["ZshuBaseURL"] = "https://" + domain
    data["ZshuUniversalLinkHost"] = domain
    data["ZshuDeepLinkScheme"] = scheme
    url_types = data.get("CFBundleURLTypes") or [{}]
    url_types[0]["CFBundleURLName"] = bundle_id
    url_types[0]["CFBundleURLSchemes"] = [scheme]
    data["CFBundleURLTypes"] = url_types
    with path.open("wb") as handle:
        plistlib.dump(data, handle, sort_keys=False)


def update_entitlements(path: Path, domain: str) -> None:
    with path.open("rb") as handle:
        data = plistlib.load(handle)
    data["com.apple.developer.associated-domains"] = ["applinks:" + domain]
    with path.open("wb") as handle:
        plistlib.dump(data, handle, sort_keys=False)


def update_project(path: Path, bundle_id: str, team_id: str) -> None:
    text = path.read_text(encoding="utf-8")
    text = re.sub(
        r"PRODUCT_BUNDLE_IDENTIFIER:\s*\S+",
        "PRODUCT_BUNDLE_IDENTIFIER: " + bundle_id,
        text,
    )
    if team_id:
        if re.search(r"DEVELOPMENT_TEAM:\s*.*", text):
            text = re.sub(r"DEVELOPMENT_TEAM:\s*.*", "DEVELOPMENT_TEAM: " + team_id, text)
        else:
            text = text.replace(
                "    SWIFT_VERSION: \"5.9\"",
                "    SWIFT_VERSION: \"5.9\"\n    DEVELOPMENT_TEAM: " + team_id,
            )
    path.write_text(text, encoding="utf-8")


def update_keychain(path: Path, bundle_id: str) -> None:
    text = path.read_text(encoding="utf-8")
    text = re.sub(r'private static let service = "[^"]*"',
                  'private static let service = "' + bundle_id + '"', text)
    path.write_text(text, encoding="utf-8")


def main(argv=None) -> int:
    args = parse_args(argv)
    validate(args)
    missing = [item.name for item in (INFO_PLIST, ENTITLEMENTS, PROJECT_YML, KEYCHAIN)
               if not item.exists()]
    if missing:
        print("缺少文件：" + "、".join(missing))
        return 1

    print("将写入以下配置：")
    print("  Base URL       https://" + args.domain)
    print("  Universal Link " + args.domain)
    print("  Bundle ID      " + args.bundle_id)
    print("  Team ID        " + (args.team_id or "（未填写，保留现有签名设置）"))
    print("  深链 scheme    " + args.scheme)
    print()
    if args.dry_run:
        print("dry-run：未修改文件。确认无误后去掉 --dry-run 重新运行。")
        return 0

    update_plist(INFO_PLIST, args.bundle_id, args.domain, args.scheme)
    update_entitlements(ENTITLEMENTS, args.domain)
    update_project(PROJECT_YML, args.bundle_id, args.team_id)
    update_keychain(KEYCHAIN, args.bundle_id)
    for item in (INFO_PLIST, ENTITLEMENTS, PROJECT_YML, KEYCHAIN):
        print("已更新 " + str(item.relative_to(IOS_DIR)))
    print()
    print("下一步：在 Mac 上运行 cd clients/ios && xcodegen generate")
    return 0


if __name__ == "__main__":
    sys.exit(main())
