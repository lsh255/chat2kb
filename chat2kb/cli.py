"""命令行入口。"""

from __future__ import annotations

import argparse
import sys
import zipfile
from pathlib import Path

from . import __version__
from .parser import load_export
from .render import build


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="chat2kb",
        description="把 DeepSeek 官方导出的 ZIP 变成 Markdown 知识库。",
    )
    parser.add_argument("export", help="DeepSeek 官方导出 ZIP 路径")
    parser.add_argument(
        "-o", "--out", default="./knowledge",
        help="输出目录（默认 ./knowledge）",
    )
    parser.add_argument("--version", action="version", version=f"chat2kb {__version__}")
    args = parser.parse_args(argv)

    try:
        conversations, meta = load_export(args.export)
    except FileNotFoundError as exc:
        print(f"[错误] {exc}", file=sys.stderr)
        return 1
    except zipfile.BadZipFile:
        print("[错误] 不是有效的 ZIP 文件。请确认是 DeepSeek 官方导出的压缩包。", file=sys.stderr)
        return 1

    if not conversations:
        print("[错误] 压缩包里没有找到任何会话。", file=sys.stderr)
        print("       请确认导出包含 chat_sessions/*.json 目录。", file=sys.stderr)
        return 1

    result = build(conversations, meta, args.out)

    total_body = sum(c.body_chars for c in conversations)
    total_think = sum(c.think_chars for c in conversations)
    total_q = sum(c.question_count for c in conversations)

    print(f"[OK] 导入 {result['conversations']} 条会话 / {total_q} 问")
    print(f"     正文 {total_body:,} 字 + 思考 {total_think:,} 字 = {total_body + total_think:,} 字")
    print(f"     输出 {result['files']} 个文件 → {result['out_dir']}")
    print()
    print("     下一步：打开 index.md 看总览，report.md 看统计与敏感扫描。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
