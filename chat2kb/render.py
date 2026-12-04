"""把会话渲染成 Markdown 知识库。"""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

from .parser import Conversation

ANSWER_SNIP = 800   # 每条 AI 回答保留多少字
THINK_SNIP = 300    # 每条思考保留多少字
MAX_SOURCES = 12    # 每条回答最多列多少条参考来源

# 敏感信息扫描模式（只报告，不修改）
SENSITIVE_PATTERNS = [
    ("API Key / Token", re.compile(r"(?i)\b(sk-[A-Za-z0-9_\-]{16,}|ghp_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16})")),
    ("疑似密码", re.compile(r"(?i)(password|passwd|pwd|密码)\s*[:=：]\s*\S{4,}")),
    ("邮箱", re.compile(r"[\w.+-]+@[\w-]+\.[\w.]{2,}")),
    ("手机号", re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")),
    ("身份证号", re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)")),
    ("私钥", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("内网地址", re.compile(r"\b(?:10|192\.168|172\.(?:1[6-9]|2\d|3[01]))\.\d{1,3}\.\d{1,3}\b")),
]


def _safe_filename(name: str) -> str:
    """把会话标题变成安全的文件名。"""
    name = re.sub(r'[\\/:*?"<>|\r\n\t]', "_", name).strip()
    name = re.sub(r"\s+", " ", name)
    return name[:60] or "untitled"


def _day(ts: str) -> str:
    return (ts or "")[:10]


def scan_sensitive(text: str) -> dict[str, int]:
    hits: dict[str, int] = {}
    for label, pattern in SENSITIVE_PATTERNS:
        found = pattern.findall(text)
        if found:
            hits[label] = len(found)
    return hits


def render_conversation(conv: Conversation, seq: int) -> str:
    """单个会话的 Markdown。"""
    lines: list[str] = []
    lines.append(f"# {conv.title}")
    lines.append("")
    lines.append(f"> 会话 {seq} · {_day(conv.created_at)} · "
                 f"{conv.question_count} 问 · 正文 {conv.body_chars:,} 字 · "
                 f"思考 {conv.think_chars:,} 字")
    lines.append("")

    turn = 0
    for msg in conv.messages:
        if msg.role == "user":
            turn += 1
            lines.append(f"## Q{turn}")
            lines.append("")
            lines.append(msg.content or "(空)")
            lines.append("")
        elif msg.role == "assistant":
            lines.append("### A")
            lines.append("")
            body = msg.content or ""
            if len(body) > ANSWER_SNIP:
                lines.append(body[:ANSWER_SNIP] + "\n\n…（后略）")
            else:
                lines.append(body or "(空)")
            if msg.thinking:
                think = msg.thinking
                if len(think) > THINK_SNIP:
                    think = think[:THINK_SNIP] + "…"
                lines.append("")
                lines.append("<details><summary>思考过程</summary>")
                lines.append("")
                lines.append(think)
                lines.append("")
                lines.append("</details>")
            if msg.sources:
                lines.append("")
                lines.append("**参考来源**")
                shown = msg.sources[:MAX_SOURCES]
                for src in shown:
                    title = src.get("title") or src["url"]
                    lines.append(f"- [{title}]({src['url']})")
                rest = len(msg.sources) - len(shown)
                if rest > 0:
                    lines.append(f"- …（另有 {rest} 条，见 `data/normalized.json`）")
            lines.append("")
        elif msg.role == "system":
            lines.append("> 系统：" + (msg.content or "").replace("\n", " "))
            lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def render_index(convs: list[Conversation]) -> str:
    lines = [
        "# 对话索引",
        "",
        f"> 共 {len(convs)} 条会话 · 生成于 {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        "",
        "| # | 标题 | 日期 | 轮数 | 正文 | 思考 | 文件 |",
        "|--:|:--|:--|--:|--:|--:|:--|",
    ]
    for i, c in enumerate(convs, 1):
        fname = f"{i:03d}_{_safe_filename(c.title)}.md"
        lines.append(
            f"| {i} | {c.title} | {_day(c.created_at)} | {c.question_count} | "
            f"{c.body_chars:,} | {c.think_chars:,} | [打开](conversations/{fname}) |"
        )
    lines.append("")
    return "\n".join(lines)


def render_report(convs: list[Conversation], meta: dict) -> str:
    total_body = sum(c.body_chars for c in convs)
    total_think = sum(c.think_chars for c in convs)
    total_q = sum(c.question_count for c in convs)
    dates = [c.created_at for c in convs if c.created_at]

    # 按月统计
    by_month: dict[str, int] = {}
    for c in convs:
        month = _day(c.created_at)[:7]
        if month:
            by_month[month] = by_month.get(month, 0) + 1

    # 敏感扫描
    sensitive: dict[str, int] = {}
    for c in convs:
        blob = "\n".join(m.content + "\n" + m.thinking for m in c.messages)
        for label, count in scan_sensitive(blob).items():
            sensitive[label] = sensitive.get(label, 0) + count

    lines = [
        "# 导入报告",
        "",
        f"> 生成于 {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        "",
        "## 总量",
        "",
        "| 指标 | 数值 |",
        "|:--|--:|",
        f"| 会话数 | {len(convs)} |",
        f"| 提问数 | {total_q:,} |",
        f"| 正文 | {total_body:,} 字 |",
        f"| AI 思考 | {total_think:,} 字 |",
        f"| 合计 | {total_body + total_think:,} 字 |",
    ]
    if dates:
        lines += [
            f"| 最早 | {_day(min(dates))} |",
            f"| 最新 | {_day(max(dates))} |",
        ]

    lines += ["", "## 按月分布", "", "| 月份 | 会话数 |", "|:--|--:|"]
    for month in sorted(by_month):
        lines.append(f"| {month} | {by_month[month]} |")

    lines += ["", "## 最长的 10 条", "", "| 标题 | 轮数 | 正文 |", "|:--|--:|--:|"]
    for c in sorted(convs, key=lambda x: -x.body_chars)[:10]:
        lines.append(f"| {c.title} | {c.question_count} | {c.body_chars:,} |")

    lines += ["", "## 敏感信息扫描", ""]
    if sensitive:
        lines.append("> ⚠️ 以下为**扫描结果**，工具不会修改原文。请自行决定是否处理后再分享。")
        lines += ["", "| 类型 | 出现次数 |", "|:--|--:|"]
        for label, count in sorted(sensitive.items(), key=lambda x: -x[1]):
            lines.append(f"| {label} | {count} |")
    else:
        lines.append("未命中预设的敏感模式。")

    lines += ["", "## 说明", "",
              "- AI 回答在 Markdown 中按 800 字截断，完整内容见 `data/normalized.json`",
              "- 思考过程默认折叠（`<details>`）",
              "- 本工具**本地处理**，不联网、不上传"]
    lines.append("")
    return "\n".join(lines)


def render_normalized(convs: list[Conversation]) -> str:
    payload = []
    for c in convs:
        payload.append({
            "id": c.id,
            "title": c.title,
            "created_at": c.created_at,
            "updated_at": c.updated_at,
            "messages": [
                {
                    "role": m.role,
                    "content": m.content,
                    **({"thinking": m.thinking} if m.thinking else {}),
                    **({"sources": m.sources} if m.sources else {}),
                }
                for m in c.messages
            ],
        })
    return json.dumps(payload, ensure_ascii=False, indent=2)


def build(convs: list[Conversation], meta: dict, out_dir: str | Path) -> dict:
    """生成整棵知识库目录，返回文件统计。"""
    out = Path(out_dir)
    conv_dir = out / "conversations"
    data_dir = out / "data"
    conv_dir.mkdir(parents=True, exist_ok=True)
    data_dir.mkdir(parents=True, exist_ok=True)

    # 每个会话一个文件
    for i, conv in enumerate(convs, 1):
        fname = f"{i:03d}_{_safe_filename(conv.title)}.md"
        (conv_dir / fname).write_text(
            render_conversation(conv, i), encoding="utf-8", newline="\n"
        )

    (out / "index.md").write_text(render_index(convs), encoding="utf-8", newline="\n")
    (out / "report.md").write_text(render_report(convs, meta), encoding="utf-8", newline="\n")
    (data_dir / "normalized.json").write_text(
        render_normalized(convs), encoding="utf-8", newline="\n"
    )

    return {
        "conversations": len(convs),
        "files": len(convs) + 3,
        "out_dir": str(out),
    }
