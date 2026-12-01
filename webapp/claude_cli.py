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


# ---------------------------------------------------------------- các loại việc, mỗi loại một schema cố định
def _score(d: dict, *keys: str) -> None:
    for k in keys:
        d[k] = max(0, min(100, int(round(float(d[k])))))


def _list(d: dict, key: str, n: int) -> None:
    if not isinstance(d.get(key), list):
        raise ValueError(f"thiếu {key}")
    d[key] = d[key][:n]


async def eval_turn(question: str, answer: str, bad_words: list[dict]) -> dict:
    bad = "; ".join(
        f"{w['word']} ({w['accuracy']:.0f}" + (": " + " ".join("/" + p["ipa"] + "/" for p in w["bad_phonemes"]) if w["bad_phonemes"] else "") + ")"
        for w in bad_words
    ) or "(không có)"
    prompt = f"""Chấm câu trả lời phỏng vấn tiếng Anh nói của anh Linh (người Việt). Câu trả lời là chữ do Azure nhận dạng giọng nói chép lại, nên bỏ qua chính tả và dấu câu; chỉ chấm ngữ pháp, từ vựng, nội dung.

Câu hỏi: {question}
Câu trả lời: {answer}
Từ phát âm kém theo Azure (từ, điểm, âm kém IPA): {bad}

Trả về đúng một JSON theo schema:
{{"grammar": số 0-100 (ngữ pháp),
 "vocab": số 0-100 (từ vựng và độ tự nhiên),
 "content": số 0-100 (đúng trọng tâm câu hỏi, đủ ý, có ví dụ cụ thể),
 "errors": [{{"wrong": "cụm sai, chép nguyên văn", "right": "cách nói đúng, tự nhiên", "note": "giải thích rất ngắn bằng tiếng Việt"}}],
 "corrected": "cả câu trả lời viết lại tự nhiên kiểu Anh-Mỹ, giữ ý và độ dài gần như cũ",
 "pron_tips": [{{"word": "từ", "ipa": "/IPA chuẩn Anh-Mỹ/", "tip": "mẹo phát âm cho người Việt, 1 câu"}}],
 "comment": "1-2 câu tiếng Việt về nội dung: thiếu gì, nên thêm ví dụ gì"}}
Quy tắc: errors tối đa 5, chỉ lỗi thật, [] nếu không có lỗi. pron_tips chọn 1-3 từ sai nặng nhất trong danh sách Azure, [] nếu danh sách trống. Tiếng Việt ngắn gọn, gọi người học là "anh", không khen chung chung."""

    def check(d):
        _score(d, "grammar", "vocab", "content")
        _list(d, "errors", 5)
        _list(d, "pron_tips", 3)
        d["corrected"] = str(d["corrected"])
        d["comment"] = str(d.get("comment") or "")

    return await ask_json(prompt, check)


TOPICS = {
    "job": "a job interview",
    "ai": "AI and technology",
    "salary": "salary negotiation",
    "free": "a free, casual conversation",
}
LEVELS = {"easy": "easy (short, common questions)", "medium": "medium", "hard": "hard (probing, behavioral, tricky)"}


async def gen_questions(topic: str, n: int, level: str, notes: str) -> list[str]:
    prompt = f"""Write {n} English questions an interviewer or conversation partner would ask anh Linh (a Vietnamese professional practicing spoken English).
Topic: {TOPICS[topic]}. Difficulty: {LEVELS[level]}. Extra context from Linh (may be Vietnamese): {notes or "(none)"}.
Each question is one or two short spoken sentences, natural American English, ordered like a real conversation (warm-up first). No numbering.
Return JSON: {{"questions": ["...", "..."]}} with exactly {n} items."""

    def check(d):
        d["questions"] = [str(x).strip() for x in d["questions"] if str(x).strip()]
        if len(d["questions"]) < n:
            raise ValueError("thiếu câu hỏi")

    return (await ask_json(prompt, check))["questions"][:n]


async def followup(topic: str, level: str, notes: str, question: str, answer: str, planned: str) -> str:
    prompt = f"""You are interviewing anh Linh in English. Topic: {TOPICS.get(topic, topic)}. Difficulty: {LEVELS.get(level, level)}. Context: {notes or "(none)"}.
You asked: {question}
Linh answered (speech-to-text): {answer}
Your planned next question was: {planned}
Write the next question like a real interviewer digging deeper into Linh's answer (ask for a concrete example, a number, a reason, or challenge a claim). If the answer gives nothing to dig into, adapt the planned question. One or two short spoken sentences, natural American English.
Return JSON: {{"question": "..."}}"""

    def check(d):
        d["question"] = str(d["question"]).strip()
        if not d["question"]:
            raise ValueError("trống")

    return (await ask_json(prompt, check))["question"]


async def summarize(turns: list[dict]) -> dict:
    lines = []
    for t in turns:
        c = t.get("claude") or {}
        errs = "; ".join(f"{e.get('wrong')} -> {e.get('right')}" for e in c.get("errors", []))
        lines.append(f"- Q: {t['prompt']}\n  A: {t['recognized_text']}\n  Azure pron {t['pron']}, fluency {t['fluency']}; "
                     f"Claude grammar {c.get('grammar')}, vocab {c.get('vocab')}, content {c.get('content')}; lỗi: {errs or '-'}")
    prompt = """Đây là một buổi luyện trả lời phỏng vấn tiếng Anh của anh Linh (người Việt), từng câu kèm điểm và lỗi:
""" + "\n".join(lines) + """

Trả về đúng một JSON:
{"overall": "nhận xét tổng thể 3-5 câu tiếng Việt, gọi người học là anh, cụ thể, không khen chung chung",
 "top_grammar": ["tối đa 3 lỗi ngữ pháp hoặc diễn đạt lặp lại nhiều nhất, mỗi mục: lỗi -> cách sửa, ngắn"],
 "next_steps": ["2-3 việc cụ thể nên luyện buổi sau"]}"""

    def check(d):
        d["overall"] = str(d["overall"])
        _list(d, "top_grammar", 3)
        _list(d, "next_steps", 3)

    return await ask_json(prompt, check)


async def word_sentences(words: list[str]) -> list[dict]:
    prompt = f"""For each English word below, write one short natural American English sentence (6-10 words) that contains the word exactly as written.
Words: {", ".join(words)}
Return JSON: {{"items": [{{"word": "...", "sentence": "..."}}]}} in the same order."""

    def check(d):
        _list(d, "items", len(words))
        d["items"] = [{"word": str(i["word"]), "sentence": str(i["sentence"]).strip()} for i in d["items"] if i.get("sentence")]

    return (await ask_json(prompt, check))["items"]


if __name__ == "__main__":  # tự kiểm tra parse
    assert parse_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_json('Here: {"a": {"b": 2}} done') == {"a": {"b": 2}}
    print("ok")
