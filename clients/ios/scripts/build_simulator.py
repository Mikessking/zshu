#!/usr/bin/env python3
"""在 macOS / 云端 Mac 上生成工程并做模拟器编译。

用法：
    python3 clients/ios/scripts/build_simulator.py --dry-run
    python3 clients/ios/scripts/build_simulator.py
    python3 clients/ios/scripts/build_simulator.py --destination "platform=iOS Simulator,name=iPhone 15"

只做编译验证，不签名、不打包；真机与 TestFlight 需要证书与 Team ID。
"""

import argparse
import platform
import shutil
import subprocess
import sys
from pathlib import Path

IOS_DIR = Path(__file__).resolve().parents[1]


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="编译天枢 iOS 模拟器版本")
    parser.add_argument(
        "--destination",
        default="generic/platform=iOS Simulator",
        help="xcodebuild 目标；默认通用模拟器",
    )
    parser.add_argument("--dry-run", action="store_true", help="只打印命令，不执行")
    return parser.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    commands = [
        ["xcodegen", "generate"],
        [
            "xcodebuild",
            "-project", "Zshu.xcodeproj",
            "-scheme", "Zshu",
            "-sdk", "iphonesimulator",
            "-destination", args.destination,
            "-configuration", "Debug",
            "CODE_SIGNING_ALLOWED=NO",
            "build",
        ],
    ]

    if not args.dry_run and platform.system() != "Darwin":
        print("× 模拟器编译需要在 macOS + Xcode 环境运行")
        return 1
    if not args.dry_run:
        missing = [name for name in ("xcodegen", "xcodebuild") if not shutil.which(name)]
        if missing:
            print("× 缺少命令：" + "、".join(missing))
            print("  XcodeGen 安装：brew install xcodegen")
            return 1

    for command in commands:
        print("$ " + " ".join(command))
        if args.dry_run:
            continue
        try:
            subprocess.run(command, cwd=str(IOS_DIR), check=True)
        except subprocess.CalledProcessError as exc:
            return exc.returncode or 1
    if args.dry_run:
        print("dry-run：未执行任何命令。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
