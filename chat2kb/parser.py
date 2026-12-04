"""解析 DeepSeek 官方导出包。

官方导出结构（zip）::

    manifest.json
    user.json
    chat_session_index.json
    chat_sessions/<uuid>.json

每个会话文件::

    {
      "id": "...",
      "title": "...",
      "pinned": false,
      "inserted_at": "2025-11-26T15:11:06.054Z",
      "updated_at": "...",
      "messages": [
        {
          "id": 1,
          "role": "USER" | "ASSISTANT",
          "fragments": [
            {"type": "REQUEST", "content": "..."},
            {"type": "RESPONSE", "content": "..."},
            {"type": "THINK", "content": "...", "elapsed_secs": 1.2},
            {"type": "TOOL_SEARCH", "queries": [...], "results": [...]},
            {"type": "TOOL_OPEN", "url": "...", "title": "..."},
            {"type": "CONTENT_RISK", "content": "...", "style": "..."}
          ]
        }
      ]
    }
"""

from __future__ import annotations

import json
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class Message:
    role: str                 # "user" | "assistant" | "system" | "tool"
    content: str = ""         # 正文（REQUEST / RESPONSE）
    thinking: str = ""        # 思考过程（THINK）
    sources: list[dict] = field(default_factory=list)  # 联网引用
    time: str = ""


@dataclass
class Conversation:
    id: str
    title: str
    created_at: str
    updated_at: str
    messages: list[Message] = field(default_factory=list)

    @property
    def char_count(self) -> int:
        return sum(len(m.content) + len(m.thinking) for m in self.messages)

    @property
    def body_chars(self) -> int:
        return sum(len(m.content) for m in self.messages)

    @property
    def think_chars(self) -> int:
        return sum(len(m.thinking) for m in self.messages)

    @property
    def question_count(self) -> int:
        return sum(1 for m in self.messages if m.role == "user" and m.content.strip())


ROLE_MAP = {
    "user": "user",
    "assistant": "assistant",
    "system": "system",
}


def _clean(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    return str(value).strip()


def _parse_message(raw: dict) -> Message | None:
    role = ROLE_MAP.get(_clean(raw.get("role")).lower(), _clean(raw.get("role")).lower())
    body: list[str] = []
    thinking: list[str] = []
    sources: list[dict] = []
    seen_urls: set[str] = set()

    for frag in raw.get("fragments") or []:
        if not isinstance(frag, dict):
            continue
        ftype = _clean(frag.get("type")).upper()
        if ftype in {"REQUEST", "RESPONSE"}:
            text = _clean(frag.get("content"))
            if text:
                body.append(text)
        elif ftype == "THINK":
            text = _clean(frag.get("content"))
            if text:
                thinking.append(text)
        elif ftype == "TOOL_SEARCH":
            for item in frag.get("results") or []:
                if not isinstance(item, dict):
                    continue
                url = _clean(item.get("url") or item.get("link"))
                if url and url not in seen_urls:
                    seen_urls.add(url)
                    sources.append({"url": url, "title": _clean(item.get("title"))})
        elif ftype == "TOOL_OPEN":
            url = _clean(frag.get("url"))
            if url and url not in seen_urls:
                seen_urls.add(url)
                sources.append({"url": url, "title": _clean(frag.get("title"))})
        # CONTENT_RISK 及其他类型：忽略

    content = "\n\n".join(body).strip()
    think = "\n\n".join(thinking).strip()
    if not content and not think:
        return None
    return Message(role=role, content=content, thinking=think, sources=sources)


def _parse_conversation(raw: dict) -> Conversation | None:
    messages = []
    for m in raw.get("messages") or []:
        if isinstance(m, dict):
            parsed = _parse_message(m)
            if parsed:
                messages.append(parsed)
    if not messages:
        return None
    return Conversation(
        id=_clean(raw.get("id")),
        title=_clean(raw.get("title")) or "(无标题)",
        created_at=_clean(raw.get("inserted_at")),
        updated_at=_clean(raw.get("updated_at")),
        messages=messages,
    )


def load_export(zip_path: str | Path) -> tuple[list[Conversation], dict]:
    """读取导出 ZIP，返回 (会话列表, 元信息)。

    异常：FileNotFoundError / zipfile.BadZipFile
    """
    zip_path = Path(zip_path)
    if not zip_path.exists():
        raise FileNotFoundError(f"找不到导出包: {zip_path}")

    conversations: list[Conversation] = []
    meta: dict[str, Any] = {}

    with zipfile.ZipFile(zip_path) as zf:
        names = zf.namelist()

        # 账号信息
        if "user.json" in names:
            try:
                meta["user"] = json.loads(zf.read("user.json").decode("utf-8"))
            except (json.JSONDecodeError, UnicodeDecodeError):
                meta["user"] = {}

        # 会话索引（总览用）
        if "chat_session_index.json" in names:
            try:
                meta["session_index"] = json.loads(
                    zf.read("chat_session_index.json").decode("utf-8")
                )
            except (json.JSONDecodeError, UnicodeDecodeError):
                meta["session_index"] = []

        # 会话正文
        for name in sorted(names):
            if not name.startswith("chat_sessions/") or not name.endswith(".json"):
                continue
            try:
                raw = json.loads(zf.read(name).decode("utf-8"))
            except (json.JSONDecodeError, UnicodeDecodeError):
                continue
            if not isinstance(raw, dict):
                continue
            conv = _parse_conversation(raw)
            if conv:
                conversations.append(conv)

    conversations.sort(key=lambda c: (c.created_at or "9999", c.title))
    return conversations, meta
