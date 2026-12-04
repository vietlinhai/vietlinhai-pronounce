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
PROFILE_FILE = Path(__file__).resolve().parent.parent / "ho-so.md"  # hồ sơ thật của anh Linh, dùng để viết câu trả lời mẫu


def profile_text() -> str:
    """Đọc mỗi lần chấm để anh sửa ho-so.md là có hiệu lực ngay, không cần khởi động lại app."""
    try:
        return PROFILE_FILE.read_text(encoding="utf-8").strip()[:6000]
    except OSError:
        return ""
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


CATEGORIES = ("thì động từ", "mạo từ", "giới từ", "hoà hợp chủ vị", "trật tự từ", "danh từ số ít số nhiều", "câu hỏi",
              "dịch kiểu tiếng Việt", "từ vựng chưa tự nhiên", "khác")
SEVERITIES = ("nặng", "vừa", "nhẹ")


def pattern_key(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(s).lower()).strip("-")[:60]


def _mistakes(d: dict) -> None:
    """Chuẩn hoá danh sách lỗi cấu trúc; bỏ mục thiếu trường chính thay vì làm hỏng cả nhận xét."""
    out = []
    for m in d.get("mistakes") or []:
        if not isinstance(m, dict):
            continue
        key, orig, corr, pat = pattern_key(m.get("pattern_key", "")), str(m.get("original") or "").strip(), \
            str(m.get("corrected") or "").strip(), str(m.get("pattern") or "").strip()
        if not (key and orig and corr and pat):
            continue
        cat = str(m.get("category") or "").strip().lower()
        sev = str(m.get("severity") or "").strip().lower()
        ex = m.get("examples") if isinstance(m.get("examples"), list) else []
        out.append({"original": orig[:300], "corrected": corr[:300], "pattern": pat[:200], "pattern_key": key,
                    "category": cat if cat in CATEGORIES else "khác", "severity": sev if sev in SEVERITIES else "vừa",
                    "explanation_vi": str(m.get("explanation_vi") or "").strip()[:1200],
                    "examples": [str(x).strip()[:300] for x in ex if str(x).strip()][:2]})
    d["mistakes"] = out[:5]


async def eval_turn(question: str, answer: str, bad_words: list[dict], known_patterns: list[dict] = ()) -> dict:
    bad = "; ".join(
        f"{w['word']} ({w['accuracy']:.0f}" + (": " + " ".join("/" + p["ipa"] + "/" for p in w["bad_phonemes"]) if w["bad_phonemes"] else "") + ")"
        for w in bad_words
    ) or "(không có)"
    known = "\n".join(f"- {p['pattern_key']}: {p['pattern']}" for p in known_patterns) or "(sổ còn trống)"
    profile = profile_text() or "(không có hồ sơ, chỉ dựa vào ý anh vừa nói)"
    prompt = f"""Chấm câu trả lời phỏng vấn tiếng Anh nói của anh Linh (người Việt). Câu trả lời là chữ do Azure nhận dạng giọng nói chép lại, nên bỏ qua chính tả và dấu câu; chỉ chấm ngữ pháp, từ vựng, nội dung.

Câu hỏi: {question}
Câu trả lời: {answer}
Từ phát âm kém theo Azure (từ, điểm, âm kém IPA): {bad}

Hồ sơ thật của anh Linh (chỉ dùng các dữ kiện này cho câu trả lời mẫu, không bịa thêm kinh nghiệm hay con số):
<ho_so>
{profile}
</ho_so>

Các cấu trúc đã có trong Sổ cấu trúc câu của anh Linh (pattern_key: công thức):
{known}

Trả về đúng một JSON theo schema:
{{"grammar": số 0-100 (ngữ pháp),
 "vocab": số 0-100 (từ vựng và độ tự nhiên),
 "content": số 0-100 (đúng trọng tâm câu hỏi, đủ ý, có ví dụ cụ thể),
 "mistakes": [{{"original": "đoạn anh nói sai, chép nguyên văn",
   "corrected": "câu đúng, tự nhiên kiểu Anh-Mỹ",
   "pattern": "cấu trúc chuẩn dạng công thức, ví dụ S + have been + V-ing + for/since + time, I'm used to + V-ing, It depends on + N",
   "pattern_key": "khoá ngắn tiếng Anh viết thường nối bằng gạch ngang, ví dụ present-perfect-continuous, used-to-ving, article-a-an-the",
   "category": "một trong: {", ".join(CATEGORIES)}",
   "explanation_vi": "2-4 câu tiếng Việt dễ hiểu: vì sao dùng như vậy",
   "examples": ["2 câu ví dụ khác dùng đúng cấu trúc"],
   "severity": "nặng (gây hiểu sai) | vừa | nhẹ (chỉ chưa tự nhiên)"}}],
 "corrected": "cả câu trả lời viết lại tự nhiên kiểu Anh-Mỹ, giữ ý và độ dài gần như cũ",
 "model_answer": "câu trả lời mẫu hoàn hảo để anh tập nói theo: câu đầu trả lời thẳng câu hỏi; đủ ý mà câu hỏi cần; một ví dụ cụ thể lấy từ hồ sơ thật hoặc từ ý anh vừa nói; câu cuối chốt lại hoặc mời bước tiếp theo. Giọng nói tự nhiên kiểu Anh-Mỹ, ngôi thứ nhất, câu ngắn, từ thông dụng dễ phát âm, 60-110 từ, viết số bằng chữ, không gạch đầu dòng. Ý anh nói sai sự thật so với hồ sơ thì theo hồ sơ.",
 "pron_tips": [{{"word": "từ", "ipa": "/IPA chuẩn Anh-Mỹ/", "tip": "mẹo phát âm cho người Việt, 1 câu"}}],
 "comment": "1-2 câu tiếng Việt về nội dung: thiếu gì, nên thêm ví dụ gì"}}
Quy tắc mistakes: tối đa 5, chỉ lỗi ngữ pháp hoặc diễn đạt thật, [] nếu không có. Bỏ qua chỗ nghi do Azure nhận dạng sai chữ (từ lạ, vô nghĩa, đồng âm). Cùng một cấu trúc với mục đã có trong sổ thì dùng lại đúng pattern_key cũ, không tạo khoá mới trùng nghĩa.
pron_tips chọn 1-3 từ sai nặng nhất trong danh sách Azure, [] nếu danh sách trống. Tiếng Việt ngắn gọn, gọi người học là "anh", không khen chung chung."""

    def check(d):
        _score(d, "grammar", "vocab", "content")
        _mistakes(d)
        _list(d, "pron_tips", 3)
        d["corrected"] = str(d["corrected"])
        d["model_answer"] = str(d.get("model_answer") or "").strip()[:1500]
        d["comment"] = str(d.get("comment") or "")
        # giao diện và tổng kết buổi đọc "errors" dạng ngắn
        d["errors"] = [{"wrong": m["original"], "right": m["corrected"], "note": m["explanation_vi"].split(". ")[0]} for m in d["mistakes"]]

    return await ask_json(prompt, check)


async def review_prompts(patterns: list[dict]) -> list[dict]:
    """Mỗi cấu trúc một câu tiếng Việt để anh Linh dịch nói (bài ôn kiểu b)."""
    lines = "\n".join(f"{i + 1}. {p['pattern']} (ví dụ: {'; '.join(p.get('examples') or [])})" for i, p in enumerate(patterns))
    prompt = f"""Anh Linh (người Việt, làm marketing và nội dung về AI) đang ôn các cấu trúc câu tiếng Anh dưới đây.
Với MỖI cấu trúc, viết một câu tiếng Việt tự nhiên, ngắn (dưới 20 từ), về công việc hoặc đời sống hằng ngày, mà khi dịch sang tiếng Anh bắt buộc phải dùng đúng cấu trúc đó. Kèm câu tiếng Anh đáp án.
{lines}
Trả về JSON: {{"items": [{{"vi": "...", "en": "..."}}]}} đúng {len(patterns)} mục, cùng thứ tự."""

    def check(d):
        _list(d, "items", len(patterns))
        d["items"] = [{"vi": str(i["vi"]).strip(), "en": str(i["en"]).strip()} for i in d["items"]]
        if len(d["items"]) < len(patterns) or not all(i["vi"] and i["en"] for i in d["items"]):
            raise ValueError("thiếu câu")

    return (await ask_json(prompt, check))["items"]


async def grade_pattern(pattern: str, task: str, answer: str) -> dict:
    """Chấm bài ôn kiểu b/c: anh Linh có dùng đúng cấu trúc không."""
    prompt = f"""Anh Linh (người Việt) đang ôn cấu trúc câu tiếng Anh: {pattern}
Đề bài: {task}
Anh nói (chữ do Azure nhận dạng giọng nói chép lại, bỏ qua chính tả và dấu câu; bỏ qua lỗi nghi do nhận dạng sai chữ): {answer}

Trả về JSON:
{{"correct": true nếu anh dùng đúng cấu trúc và câu đúng ngữ pháp ở phần dùng cấu trúc, false nếu không dùng hoặc dùng sai,
 "feedback": "1-2 câu tiếng Việt: đúng hay sai chỗ nào, gọi người học là anh",
 "corrected": "câu của anh viết lại đúng và tự nhiên kiểu Anh-Mỹ, có dùng cấu trúc"}}"""

    def check(d):
        if not isinstance(d.get("correct"), bool):
            raise ValueError("thiếu correct")
        d["feedback"], d["corrected"] = str(d.get("feedback") or ""), str(d.get("corrected") or "")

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


def _practice_ctx(patterns: list[str], words: list[str]) -> str:
    return (f"Cấu trúc câu anh Linh đang học (ưu tiên dùng): {'; '.join(patterns) or '(không có)'}\n"
            f"Từ anh Linh hay đọc sai (ưu tiên dùng): {', '.join(words) or '(không có)'}")


async def gen_dictation(topic: str, level: str, patterns: list[str], words: list[str], n: int = 10) -> list[str]:
    """Câu cho bài nghe chép chính tả."""
    prompt = f"""Write {n} English sentences for a dictation exercise (listen, then type) for anh Linh, a Vietnamese professional.
Topic: {TOPICS[topic]}. Difficulty: {LEVELS[level]} (easy: 6-10 words, common words; medium: 10-16 words; hard: 15-25 words, linking sounds, numbers spelled out).
{_practice_ctx(patterns, words)}
Use as many of those structures and words as fit naturally; spread them across sentences. Natural spoken American English, one sentence each, no numbering, no quotes, spell numbers as words.
Return JSON: {{"sentences": ["...", "..."]}} with exactly {n} items."""

    def check(d):
        d["sentences"] = [str(x).strip()[:400] for x in d["sentences"] if str(x).strip()]
        if len(d["sentences"]) < n:
            raise ValueError("thiếu câu")

    return (await ask_json(prompt, check))["sentences"][:n]


STYLES = {"linkedin": "a LinkedIn post", "email": "a work email", "script": "a short video script spoken to camera", "story": "a short personal story"}


async def gen_passage(topic: str, level: str, style: str, patterns: list[str], words: list[str]) -> str:
    """Đoạn văn cho bài đọc to."""
    prompt = f"""Write {STYLES[style]} in natural American English for anh Linh (a Vietnamese professional working in marketing and AI content) to read aloud.
Topic: {TOPICS[topic]}. Difficulty: {LEVELS[level]}. Length: 6-10 sentences, every sentence ends with . ! or ?
{_practice_ctx(patterns, words)}
Use some of those structures and words where they fit naturally. No title, no hashtags, no emoji, no bullet points.
Return JSON: {{"text": "..."}}"""

    def check(d):
        d["text"] = str(d["text"]).strip()[:3000]
        if len(d["text"].split()) < 20:
            raise ValueError("đoạn quá ngắn")

    return (await ask_json(prompt, check))["text"]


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


async def week_note(stats: dict) -> str:
    """Nhận xét tuần ngắn cho màn Tiến độ, dựa trên số liệu tuần này và tuần trước."""
    prompt = f"""Số liệu một tuần luyện nói tiếng Anh của anh Linh (người Việt) trong app luyện nói, kèm tuần trước để so sánh (JSON):
{json.dumps(stats, ensure_ascii=False)}
Ý nghĩa: minutes = số phút nói, pron = điểm phát âm Azure trung bình (0-100), lang = điểm ngôn ngữ Claude trung bình (ngữ pháp, từ vựng, nội dung),
known_new = số cấu trúc câu mới thuộc, mastered_new = số từ mới đọc đúng, top_grammar = lỗi cấu trúc mắc nhiều nhất, top_words = từ đọc sai nhiều nhất, days = từng ngày.

Viết nhận xét tuần 3-5 câu tiếng Việt, gọi người học là anh: tuần này tiến hay lùi ở đâu (dựa đúng số liệu), nên tập trung lỗi nào, tuần sau làm gì cụ thể.
Không khen chung chung, không bịa số liệu không có ở trên. Trả về JSON: {{"text": "..."}}"""

    def check(d):
        d["text"] = str(d["text"]).strip()
        if not d["text"]:
            raise ValueError("trống")

    return (await ask_json(prompt, check))["text"]


async def word_info(words: list[str]) -> dict[str, dict]:
    """Thông tin cho Sổ từ phát âm, hỏi một lần khi từ mới vào sổ. Trả {từ: info}; từ Claude bỏ sót thì không có trong kết quả."""
    prompt = f"""Anh Linh (người Việt) đọc sai các từ tiếng Anh dưới đây khi luyện nói (Azure nhận dạng giọng nói và chấm phát âm).
Với MỖI từ, trả thông tin phát âm kiểu Anh-Mỹ:
{chr(10).join("- " + w for w in words)}

Trả về JSON: {{"items": [{{"word": "từ, giữ nguyên như trên",
  "valid": false nếu không phải từ tiếng Anh thật, là âm đệm (um, uh), hoặc là tên riêng lạ nhiều khả năng do Azure nhận dạng sai; true nếu là từ thật đáng luyện,
  "ipa": "/phiên âm IPA Anh-Mỹ có dấu trọng âm ˈ/",
  "syllables": [{{"text": "chữ của âm tiết", "ipa": "IPA của âm tiết, không dấu gạch chéo"}}],
  "meaning_vi": "nghĩa tiếng Việt ngắn, dưới 8 từ",
  "tip_vi": "mẹo phát âm cho người Việt, 1-2 câu, chỉ rõ âm hay sai (âm cuối, âm /θ/, trọng âm...)",
  "sentence": "một câu tiếng Anh tự nhiên 6-10 từ chứa đúng từ này"}}]}}
Từ có 1 âm tiết thì syllables có 1 mục."""

    def check(d):
        _list(d, "items", len(words) + 5)
        out = {}
        for i in d["items"]:
            w = str(i.get("word") or "").strip().lower()
            if not w:
                continue
            if i.get("valid") is False:
                out[w] = {"valid": False}
                continue
            syl = [{"text": str(s.get("text") or "")[:20], "ipa": str(s.get("ipa") or "").strip(" /")[:30]}
                   for s in i.get("syllables") or [] if isinstance(s, dict) and s.get("text")]
            out[w] = {"valid": True, "ipa": str(i["ipa"]).strip()[:60], "syllables": syl[:8], "meaning_vi": str(i.get("meaning_vi") or "")[:100],
                      "tip_vi": str(i.get("tip_vi") or "")[:400], "sentence": str(i.get("sentence") or "").strip()[:200]}
        d["items"] = out

    return (await ask_json(prompt, check))["items"]


if __name__ == "__main__":  # tự kiểm tra parse
    assert parse_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_json('Here: {"a": {"b": 2}} done') == {"a": {"b": 2}}
    print("ok")
