"""Gọi Claude Code chạy nền (`claude -p`) để dùng gói Max, không dùng API key. Trả JSON đã parse."""
from __future__ import annotations

import asyncio
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

WORKDIR = Path(tempfile.gettempdir()) / "vietlinhai-pronounce-claude"  # để Claude không đọc ngữ cảnh repo
SYSTEM = "You are a strict JSON generator for an English speaking-practice app. Reply with ONLY one JSON object, no markdown, no prose."
_sem: asyncio.Semaphore | None = None  # tối đa 2 lệnh claude cùng lúc


class ClaudeError(Exception):
    pass


def _run(prompt: str, model: str) -> str:
    exe = shutil.which("claude")
    if not exe:
        raise ClaudeError("Không tìm thấy lệnh claude trên máy.")
    WORKDIR.mkdir(exist_ok=True)
    cmd = [exe, "-p", "--model", model, "--tools", "", "--no-session-persistence", "--output-format", "json",
           "--strict-mcp-config", "--setting-sources", "project", "--system-prompt", SYSTEM]
    try:
        p = subprocess.run(cmd, input=prompt, capture_output=True, text=True, encoding="utf-8",
                           timeout=120, cwd=WORKDIR)
    except subprocess.TimeoutExpired:
        raise ClaudeError("Claude quá 120 giây chưa trả lời.") from None
    try:
        out = json.loads(p.stdout)
    except json.JSONDecodeError:
        raise ClaudeError(f"claude thoát mã {p.returncode}: {(p.stderr or p.stdout)[:200]}") from None
    if out.get("is_error"):
        raise ClaudeError(f"Claude báo lỗi: {str(out.get('result'))[:200]}")
    return out.get("result") or ""


def parse_json(text: str) -> dict:
    text = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", text.strip())
    a, b = text.find("{"), text.rfind("}")
    if a < 0 or b < a:
        raise ValueError("không có JSON")
    return json.loads(text[a : b + 1])


async def ask_json(prompt: str, check=None, model: str = "sonnet") -> dict:
    """Chạy claude, parse JSON; lỗi parse/kiểm tra thì thử lại đúng 1 lần."""
    global _sem
    _sem = _sem or asyncio.Semaphore(2)
    last = None
    for _ in range(2):
        async with _sem:
            text = await asyncio.to_thread(_run, prompt, model)
        try:
            data = parse_json(text)
            if check:
                check(data)
            return data
        except (ValueError, KeyError, TypeError) as e:
            last = e
    raise ClaudeError(f"Claude trả kết quả không đúng dạng JSON ({last}).")


if __name__ == "__main__":  # tự kiểm tra parse
    assert parse_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_json('Here: {"a": {"b": 2}} done') == {"a": {"b": 2}}
    print("ok")
