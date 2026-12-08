"""Web app luyện nói tiếng Anh. Chạy: .venv\\Scripts\\python.exe webapp\\app.py  -> http://localhost:8765"""
from __future__ import annotations

import asyncio
import datetime as dt
import difflib
import functools
import hashlib
import io
import logging
import tempfile
import wave
from pathlib import Path

import re
from collections import Counter, defaultdict

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse
from starlette.routing import Route

import azure_core as az
import claude_cli as cc
import db

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
REC_ROOT = ROOT / "recordings"
TTS_CACHE = db.DATA / "tts-cache"
SPEEDS = {"1": "0%", "0.85": "-15%", "0.7": "-30%"}
MIN_WORDS = 5  # câu trả lời tự do ít hơn số từ này -> "quá ngắn", không gửi Claude
MIN_REVIEW_WORDS = 3  # bài ôn cấu trúc: câu ngắn như "He doesn't like it" vẫn hợp lệ
QA_MODES = ("script", "free")

db.init()
# Việc Claude dở dang từ lần chạy trước sẽ không bao giờ xong -> đánh dấu lỗi để giao diện hiện nút thử lại.
db.exec_("UPDATE turns SET claude_status='error', claude=? WHERE claude_status='pending'", (db.js({"error": "App đã tắt giữa chừng."}),))
db.exec_("UPDATE sessions SET report=json_set(report, '$.claude_status', 'error') WHERE json_extract(report, '$.claude_status')='pending'")
_bg: set[asyncio.Task] = set()


def spawn(coro) -> None:
    task = asyncio.create_task(coro)
    _bg.add(task)
    task.add_done_callback(_bg.discard)


def err(msg: str, code: int = 400) -> JSONResponse:
    return JSONResponse({"error": msg}, status_code=code)


async def body_json(request: Request) -> dict:
    try:
        d = await request.json()
    except Exception:
        d = None
    if not isinstance(d, dict):
        raise az.FriendlyError("Dữ liệu gửi lên không hợp lệ.")
    return d


def handle(fn):
    """Bọc route: FriendlyError -> JSON {"error": "..."} tiếng Việt."""
    async def wrapper(request: Request):
        try:
            return await fn(request)
        except az.FriendlyError as e:
            return err(str(e))
    return wrapper


# ---------------------------------------------------------------- trang, giọng, TTS, hạn mức
async def index(_r):
    return FileResponse(HERE / "static" / "index.html", headers={"Cache-Control": "no-cache"})


async def static(request: Request):
    root = (HERE / "static").resolve()
    f = (root / request.path_params["name"]).resolve()
    if root not in f.parents or f.suffix not in (".css", ".js", ".woff2") or not f.is_file():
        return err("Không thấy file.", 404)
    return FileResponse(f, headers={"Cache-Control": "no-cache"})  # sửa code là trình duyệt lấy bản mới


async def voices(_r):
    return JSONResponse(az.VOICES)


async def usage(_r):
    return JSONResponse(db.get_usage())


@handle
async def tts(request: Request):
    text = (request.query_params.get("text") or "").strip()[:3000]
    voice = request.query_params.get("voice") or "en-US-AndrewNeural"
    rate = SPEEDS.get(request.query_params.get("speed") or "1")
    ipa = (request.query_params.get("ipa") or "").strip(" /")[:80]
    if not text:
        raise az.FriendlyError("Không có chữ để đọc.")
    if voice not in az.VOICE_IDS or rate is None:
        raise az.FriendlyError("Giọng hoặc tốc độ không hợp lệ.")
    TTS_CACHE.mkdir(parents=True, exist_ok=True)
    key = f"{text}|{voice}|{rate}" + (f"|{ipa}" if ipa else "")  # không có ipa thì giữ khoá cũ, cache cũ vẫn dùng được
    path = TTS_CACHE / (hashlib.sha256(key.encode()).hexdigest()[:32] + ".mp3")
    if not path.exists():
        data = await asyncio.to_thread(az.synthesize_mp3, text, voice, rate, ipa)
        db.add_usage(tts_chars=len(text))
        path.write_bytes(data)
    return FileResponse(path, media_type="audio/mpeg", headers={"Cache-Control": "max-age=86400"})


# ---------------------------------------------------------------- bộ câu hỏi
async def sets_list(_r):
    return JSONResponse(db.q("SELECT * FROM question_sets ORDER BY updated DESC"))


def _clean_set(d: dict) -> tuple[str, list[str]]:
    name = str(d.get("name") or "").strip()[:100]
    qs = [str(x).strip()[:500] for x in (d.get("questions") or []) if str(x).strip()]
    if not name or not qs:
        raise az.FriendlyError("Cần tên bộ và ít nhất một câu hỏi.")
    return name, qs


@handle
async def sets_create(request: Request):
    name, qs = _clean_set(await body_json(request))
    sid = db.exec_("INSERT INTO question_sets(name, questions, updated) VALUES (?,?,?)", (name, db.js(qs), db.now()))
    return JSONResponse({"id": sid})


@handle
async def sets_item(request: Request):
    sid = int(request.path_params["id"])
    if request.method == "DELETE":
        db.exec_("DELETE FROM question_sets WHERE id=?", (sid,))
    else:
        name, qs = _clean_set(await body_json(request))
        db.exec_("UPDATE question_sets SET name=?, questions=?, updated=? WHERE id=?", (name, db.js(qs), db.now(), sid))
    return JSONResponse({"ok": True})


# ---------------------------------------------------------------- buổi luyện + lượt
@handle
async def session_create(request: Request):
    d = await body_json(request)
    mode = d.get("mode")
    items = [str(x).strip() for x in (d.get("items") or []) if str(x).strip()]
    if mode not in ("script", "free", "shadow", "words", "pairs", "listen", "read") or not items:
        raise az.FriendlyError("Thiếu chế độ hoặc danh sách câu.")
    sid = db.exec_(
        "INSERT INTO sessions(started, mode, topic, settings, items) VALUES (?,?,?,?,?)",
        (db.now(), mode, str(d.get("topic") or "")[:200], db.js(d.get("settings") or {}), db.js(items)),
    )
    return JSONResponse({"id": sid})


def session_full(sid: int) -> dict | None:
    s = db.one("SELECT * FROM sessions WHERE id=?", (sid,))
    if s:
        s["turns"] = db.q("SELECT * FROM turns WHERE session_id=? ORDER BY id", (sid,))
        # lỗi cấu trúc của buổi theo Sổ cấu trúc câu, mắc nhiều nhất trước (tổng kết gắn link tới thẻ)
        # SQLite: có đúng một MAX() thì cột original, corrected lấy từ dòng lỗi mới nhất
        s["grammar_top"] = db.q("SELECT p.id, p.pattern, COUNT(*) AS n, m.original, m.corrected, MAX(m.id) AS last"
                                " FROM grammar_mistakes m JOIN grammar_patterns p ON p.id=m.pattern_id WHERE m.session_id=?"
                                " GROUP BY p.id ORDER BY n DESC, last DESC LIMIT 3", (sid,))
    return s


async def session_get(request: Request):
    s = session_full(int(request.path_params["id"]))
    return JSONResponse(s) if s else err("Không thấy buổi luyện.", 404)


async def turn_get(request: Request):
    t = db.one("SELECT * FROM turns WHERE id=?", (int(request.path_params["id"]),))
    return JSONResponse(t) if t else err("Không thấy lượt.", 404)


def _check_wav(data: bytes) -> None:
    try:
        with wave.open(io.BytesIO(data), "rb") as w:
            ok = w.getnchannels() == 1 and w.getsampwidth() == 2 and w.getframerate() == 16000
            secs = w.getnframes() / 16000
    except (wave.Error, EOFError):
        ok, secs = False, 0
    if not ok:
        raise az.FriendlyError("File ghi âm không đúng WAV PCM 16 kHz mono.")
    if secs < 0.3:
        raise az.FriendlyError("Bản ghi quá ngắn, mời anh nói lại.")


@handle
async def assess(request: Request):
    form = await request.form()
    sid, q_idx = int(form.get("session_id") or 0), int(form.get("q_idx") or 0)
    sess = db.one("SELECT id, mode, settings FROM sessions WHERE id=?", (sid,))
    if not sess:
        raise az.FriendlyError("Không thấy buổi luyện.")
    review = sess["mode"] == "review"
    fix = fix_source(sid, q_idx, form.get("fix_of"))  # nói lại câu đã sửa: chấm Azure theo câu mẫu, không gọi Claude
    wb = (sess["settings"] or {}).get("wb")  # buổi luyện Sổ từ phát âm
    if (review or wb) and not 0 <= q_idx < len(sess["settings"]["review" if review else "wb"]):
        raise az.FriendlyError("Không thấy câu này trong buổi.")
    item = sess["settings"]["review"][q_idx] if review else None
    upload = form.get("audio")
    data = await upload.read() if upload else b""
    if len(data) > 25_000_000:
        raise az.FriendlyError("Bản ghi quá dài (tối đa khoảng 10 phút).")
    _check_wav(data)
    prompt = str(form.get("prompt") or "")[:5000]
    ref = fix["claude"]["corrected"] if fix else item["ref"] if review else wb[q_idx]["text"] if wb else str(form.get("reference_text") or "")[:5000]  # bài ôn, sổ từ, câu đã sửa: câu mẫu lấy từ server
    day = REC_ROOT / dt.date.today().isoformat()
    day.mkdir(parents=True, exist_ok=True)
    wav = day / f"web-{dt.datetime.now():%H%M%S}-s{sid}-q{q_idx}.wav"
    wav.write_bytes(data)

    res = await asyncio.to_thread(az.assess, wav, ref, lambda s: db.add_usage(stt_seconds=s))
    s = res["sentence"]
    short = not ref and len(res["recognized_text"].split()) < (MIN_REVIEW_WORDS if review else MIN_WORDS)
    status = "too_short" if short else "ok"
    want_claude = (sess["mode"] in QA_MODES or (review and not ref)) and not short and not fix
    tid = db.exec_(
        "INSERT INTO turns(session_id, q_idx, prompt, reference_text, recognized_text, azure, pron, accuracy, fluency,"
        " prosody, completeness, status, claude_status, wav, created) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (sid, q_idx, prompt, ref or None, res["recognized_text"], db.js(res), s["pron_score"], s["accuracy"],
         s["fluency"], s["prosody"], s["completeness"], status, "pending" if want_claude else "none",
         str(wav.relative_to(ROOT)), db.now()),
    )
    if want_claude:
        spawn(claude_turn(tid))
    elif review and ref:  # bài a: đúng cấu trúc = nói đủ các từ của câu đúng, không chèn từ lạ
        t = db.one("SELECT * FROM turns WHERE id=?", (tid,))
        ok = (s["completeness"] or 0) >= 90 and not any(w["error_type"] == "Insertion" for w in res["words"])
        db.exec_("UPDATE turns SET claude=?, claude_status='done' WHERE id=?",
                 (db.js(review_result(t, item, ok, {"corrected": ref})), tid))
    t = db.one("SELECT * FROM turns WHERE id=?", (tid,))
    if fix:  # câu mẫu đã đúng ngữ pháp nên ngữ pháp mặc định 100; chỉ chấm phát âm, trôi chảy, đầy đủ
        db.exec_("UPDATE turns SET claude=?, claude_status='done' WHERE id=?", (db.js(fix_result(fix, t)), tid))
    elif wb:
        res_wb = await asyncio.to_thread(wb_practice, t, wb[q_idx])  # có thể chấm Azure lần hai (đoạn tách) nên chạy ngoài vòng sự kiện
        db.exec_("UPDATE turns SET claude=?, claude_status='done' WHERE id=?", (db.js(res_wb), tid))
    elif record_word_errors(t):
        spawn(lookup_words())
    return JSONResponse(db.one("SELECT * FROM turns WHERE id=?", (tid,)))


# ---------------------------------------------------------------- nói lại câu đã sửa (không gọi Claude)
def is_fix(t: dict) -> bool:
    return bool((t.get("claude") or {}).get("fix_of"))


def fix_source(sid: int, q_idx: int, raw) -> dict | None:
    """Lượt Claude đã chấm mà anh bấm "Nói lại câu đã sửa"; câu mẫu lấy từ lượt này ở server, không tin chữ client gửi."""
    if not raw:
        return None
    src = db.one("SELECT * FROM turns WHERE id=? AND session_id=? AND q_idx=?", (int(raw) if str(raw).isdigit() else 0, sid, q_idx))
    c = (src or {}).get("claude") or {}
    if not src or src["claude_status"] != "done" or not c.get("mistakes") or is_fix(src) or not str(c.get("corrected") or "").strip():
        raise az.FriendlyError("Lượt này không có câu đã sửa để nói lại.")
    return src


def fix_result(src: dict, t: dict) -> dict:
    a = t["azure"]["sentence"]
    return {"fix_of": src["id"], "grammar": 100, "corrected": src["claude"]["corrected"], "pron": t["pron"], "fluency": a["fluency"],
            "completeness": a["completeness"], "prev_pron": src["pron"]}


# ---------------------------------------------------------------- Claude chạy nền
def low_conf_words(words: list[dict]) -> list[str]:
    """Từ Azure chép mà nghi nghe nhầm: độ tin cậy dưới 0.6 (nếu Azure trả) hoặc độ chính xác phát âm dưới 50."""
    out = []
    for w in words:
        if w.get("error_type") in ("Omission", "Insertion") or not w.get("word"):
            continue
        conf, acc = w.get("confidence"), w.get("accuracy")
        if (conf is not None and conf < 0.6) or (acc is not None and acc < 50):
            out.append(w["word"])
    return out[:12]


def prev_attempt(t: dict) -> dict | None:
    """Lần nói trước đã được Claude chấm (kiểu mới, có danh sách lỗi) của đúng câu hỏi này, để chấm lần nói lại."""
    for p in db.q("SELECT id, recognized_text, claude, claude_status FROM turns WHERE session_id=? AND q_idx=? AND id<? AND status='ok'"
                  " AND claude_status='done' ORDER BY id DESC", (t["session_id"], t["q_idx"], t["id"])):
        c = p["claude"] or {}
        if not is_fix(p) and isinstance(c.get("mistakes"), list) and c.get("corrected"):
            return {"id": p["id"], "answer": p["recognized_text"], "corrected": c["corrected"], "mistakes": c["mistakes"],
                    "scores": {k: c.get(k) for k in ("grammar", "vocab", "content")}}
    return None


def compare_with_prev(prev: dict, res: dict) -> dict:
    """So lỗi lần này với lần trước bằng code: cùng pattern_key hoặc cùng đoạn sai thì là còn lỗi, không thì đã sửa được."""
    norm = lambda m: (m.get("pattern_key"), " ".join(cc.norm_words(m.get("original", ""))))
    still = lambda m, ms: any(m.get("pattern_key") == x.get("pattern_key") or norm(m)[1] == norm(x)[1] for x in ms)
    old, new = prev["mistakes"], res["mistakes"]
    return {"prev_turn": prev["id"], "prev": prev["scores"], "similarity": res.get("similarity"),
            "fixed": [m["original"] for m in old if not still(m, new)], "remaining": [m["original"] for m in old if still(m, new)],
            "new": [m["original"] for m in new if not still(m, old)]}


def bad_words(words: list[dict], n: int = 6) -> list[dict]:
    ws = [w for w in words if w.get("accuracy") is not None and w["accuracy"] < 80 and w["error_type"] not in ("Omission", "Insertion")]
    return sorted(ws, key=lambda w: w["accuracy"])[:n]


async def claude_turn(tid: int) -> None:
    t = db.one("SELECT t.*, s.mode, s.settings FROM turns t JOIN sessions s ON s.id=t.session_id WHERE t.id=?", (tid,))
    try:
        if t["mode"] == "review":
            it = t["settings"]["review"][t["q_idx"]]
            res = await cc.grade_pattern(it["pattern"], it["task"], t["recognized_text"])
            res = review_result(t, it, res["correct"], res)
        else:
            known = db.q("SELECT pattern_key, pattern FROM grammar_patterns ORDER BY last_mistake DESC LIMIT 150")
            prev = prev_attempt(t)
            res = await cc.eval_turn(t["prompt"], t["recognized_text"], bad_words(t["azure"]["words"]), known, prev, low_conf_words(t["azure"]["words"]))
            if prev and res.get("similarity") is not None:
                res["compare"] = compare_with_prev(prev, res)
            res["n_saved"] = record_mistakes(t, res["mistakes"])
        db.exec_("UPDATE turns SET claude=?, claude_status='done' WHERE id=?", (db.js(res), tid))
    except Exception as e:  # Claude lỗi gì cũng chỉ ảnh hưởng phần nhận xét, điểm Azure vẫn giữ
        db.exec_("UPDATE turns SET claude=?, claude_status='error' WHERE id=?", (db.js({"error": str(e)[:300]}), tid))


# ---------------------------------------------------------------- Sổ cấu trúc câu + ôn ngắt quãng
TOPIC_VI = {"job": "Phỏng vấn xin việc", "ai": "AI và công nghệ", "salary": "Thương lượng lương", "free": "Trao đổi tự do"}
SEV_RANK = {"nặng": 0, "vừa": 1, "nhẹ": 2}
INTERVALS = (1, 3, 7, 14, 30)  # đạt lần 1, 2, 3... thì ôn lại sau ngần ấy ngày
KNOWN_AFTER = 4  # đạt 4 lần liên tiếp ở 4 ngày khác nhau -> Thuộc
REVIEW_PRON = 70


def record_mistakes(t: dict, mistakes: list[dict]) -> int:
    """Ghi lỗi của một lượt vào sổ, gộp theo pattern_key. Chấm lại lượt này thì thay lỗi cũ, không nhân đôi."""
    today = dt.date.today().isoformat()
    old = [r["pattern_id"] for r in db.q("SELECT pattern_id FROM grammar_mistakes WHERE turn_id=?", (t["id"],))]
    db.exec_("DELETE FROM grammar_mistakes WHERE turn_id=?", (t["id"],))
    topic = "Phỏng vấn" if t["mode"] == "script" else TOPIC_VI.get((t["settings"] or {}).get("topic"), "Giao tiếp")
    touched = set(old)
    for m in mistakes:
        p = db.one("SELECT * FROM grammar_patterns WHERE pattern_key=?", (m["pattern_key"],))
        if not p:  # ngày tạo = ngày của lượt nói (nạp lượt cũ thì giữ ngày gốc)
            pid = db.exec_("INSERT INTO grammar_patterns(pattern_key, pattern, category, explanation_vi, examples, severity, due, created)"
                           " VALUES (?,?,?,?,?,?,?,?)", (m["pattern_key"], m["pattern"], m["category"], m["explanation_vi"],
                                                         db.js(m["examples"]), m["severity"], today, t["created"]))
        else:
            pid = p["id"]
            sev = min(p["severity"] or "nhẹ", m["severity"], key=SEV_RANK.get)
            db.exec_("UPDATE grammar_patterns SET severity=? WHERE id=?", (sev, pid))
            if t["created"][:10] >= (p["last_pass_day"] or ""):  # lỗi cũ nạp lại, xảy ra trước lần ôn đạt gần nhất, không làm tụt lịch
                # nói sai lại: Thuộc -> Đang học, mọi cấu trúc về lại đầu lịch và ôn ngay hôm nay
                db.exec_("UPDATE grammar_patterns SET streak=0, due=?, status=CASE WHEN status='known' THEN 'learning' ELSE status END"
                         " WHERE id=?", (today, pid))
        db.exec_("INSERT INTO grammar_mistakes(pattern_id, turn_id, session_id, original, corrected, severity, prompt, topic, created)"
                 " VALUES (?,?,?,?,?,?,?,?,?)", (pid, t["id"], t["session_id"], m["original"], m["corrected"], m["severity"],
                                                 t["prompt"], topic, t["created"]))
        touched.add(pid)
    for pid in touched:
        db.exec_("UPDATE grammar_patterns SET n_mistakes=(SELECT COUNT(*) FROM grammar_mistakes WHERE pattern_id=?),"
                 " last_mistake=(SELECT MAX(created) FROM grammar_mistakes WHERE pattern_id=?) WHERE id=?", (pid, pid, pid))
    db.exec_("DELETE FROM grammar_patterns WHERE n_mistakes=0 AND n_reviews=0")  # cấu trúc chỉ sinh ra từ lần chấm cũ đã bị thay
    return len(mistakes)


def srs_next(p: dict, passed: bool, today: dt.date) -> dict:
    """Lịch ôn sau một lượt ôn: đạt thì giãn 1, 3, 7, 14, 30 ngày; sai thì về 1 ngày."""
    if not passed:
        return {"streak": 0, "status": "learning", "due": (today + dt.timedelta(days=1)).isoformat(), "last_pass_day": p["last_pass_day"]}
    if p["last_pass_day"] == today.isoformat():  # đạt thêm lần nữa trong cùng ngày không tính
        return {k: p[k] for k in ("streak", "status", "due", "last_pass_day")}
    streak = p["streak"] + 1
    return {"streak": streak, "status": "known" if streak >= KNOWN_AFTER else "learning",
            "due": (today + dt.timedelta(days=INTERVALS[min(streak, len(INTERVALS)) - 1])).isoformat(), "last_pass_day": today.isoformat()}


def review_result(t: dict, it: dict, structure_ok: bool, extra: dict) -> dict:
    """Kết quả một lần ôn. Chỉ lần chấm đầu tiên của mỗi câu trong buổi mới đổi lịch ôn (nói lại cho đạt thì không tính)."""
    passed = structure_ok and (t["pron"] or 0) >= REVIEW_PRON
    res = {**extra, "kind": it["kind"], "structure_ok": structure_ok, "passed": passed}
    first = not any((x["claude"] or {}).get("srs") for x in db.q(
        "SELECT claude FROM turns WHERE session_id=? AND q_idx=? AND id<>? AND claude_status='done'", (t["session_id"], t["q_idx"], t["id"])))
    p = db.one("SELECT * FROM grammar_patterns WHERE id=?", (it["pattern_id"],))
    if first and p:
        nx = srs_next(p, passed, dt.date.today())
        db.exec_("UPDATE grammar_patterns SET streak=?, status=?, due=?, last_pass_day=?, n_reviews=n_reviews+1 WHERE id=?",
                 (nx["streak"], nx["status"], nx["due"], nx["last_pass_day"], p["id"]))
        res["srs"] = nx
    return res


# Nạp lượt cũ vào sổ: lượt hỏi đáp chấm trước khi có sổ (schema cũ chỉ có errors/corrected) hoặc Claude lỗi, chưa có khoá "mistakes".
BACKFILL_SQL = ("SELECT t.id FROM turns t JOIN sessions s ON s.id=t.session_id WHERE s.mode IN ('script','free') AND t.status='ok'"
                " AND t.claude_status<>'pending' AND TRIM(COALESCE(t.recognized_text,''))<>''"
                " AND json_extract(COALESCE(t.claude,'{}'), '$.mistakes') IS NULL AND json_extract(COALESCE(t.claude,'{}'), '$.fix_of') IS NULL ORDER BY t.id")
BF = {"running": False, "done": 0, "failed": 0, "total": 0}


async def backfill_turn(tid: int) -> int:
    """Phân tích lại một lượt bằng đúng prompt mới rồi ghi vào sổ với ngày giờ, chủ đề gốc.
    Giữ nguyên điểm và nhận xét cũ, chỉ thêm khoá mistakes (đánh dấu đã nạp)."""
    t = db.one("SELECT t.*, s.mode, s.settings FROM turns t JOIN sessions s ON s.id=t.session_id WHERE t.id=?", (tid,))
    known = db.q("SELECT pattern_key, pattern FROM grammar_patterns ORDER BY last_mistake DESC LIMIT 150")
    res = await cc.eval_turn(t["prompt"], t["recognized_text"], bad_words((t["azure"] or {}).get("words", [])), known)
    n = record_mistakes(t, res["mistakes"])
    old = t["claude"] if isinstance(t["claude"], dict) else {}
    db.exec_("UPDATE turns SET claude=? WHERE id=?", (db.js({**old, "mistakes": res["mistakes"], "n_saved": n, "backfilled": db.now()}), tid))
    return n


async def backfill_all(ids: list[int]) -> None:
    """Chạy nền; cc.ask_json đã giới hạn 2 lệnh claude cùng lúc. Lượt lỗi thì bỏ qua, lần bấm sau thử lại."""
    async def one(tid):
        try:
            await backfill_turn(tid)
        except Exception:
            BF["failed"] += 1
        BF["done"] += 1
    try:
        await asyncio.gather(*(one(i) for i in ids))
    finally:
        BF["running"] = False


async def grammar_backfill(request: Request):
    """GET: số lượt cũ chưa nạp + tiến độ. POST: bắt đầu nạp (không tự chạy lúc khởi động để khỏi tốn hạn mức gói Max)."""
    if request.method == "POST" and not BF["running"]:
        ids = [r["id"] for r in db.q(BACKFILL_SQL)]
        if ids:
            BF.update(running=True, done=0, failed=0, total=len(ids))
            spawn(backfill_all(ids))
    return JSONResponse({**BF, "pending": len(db.q(BACKFILL_SQL))})


def rescore_grammar(apply: bool) -> dict:
    """Điểm ngữ pháp các lượt cũ tính lại bằng công thức mới từ `mistakes` đã lưu (không gọi Claude).
    Lượt chấm trước khi có Sổ cấu trúc chỉ có `errors` (không có mức nặng/vừa/nhẹ): coi mỗi lỗi là "vừa".
    shortcut: lỗi cũ có thể lẫn gợi ý diễn đạt (Claude cũ chưa tách), nên điểm tính lại của lượt đó có thể thấp hơn thực tế; chấm lại lượt để chính xác.
    apply=False chỉ đếm."""
    changed, legacy, sessions = 0, 0, set()
    for t in db.q("SELECT id, session_id, claude FROM turns WHERE claude_status='done' AND claude IS NOT NULL"):
        c = t["claude"]
        if not isinstance(c, dict) or "vocab" not in c or "grammar" not in c or c.get("fix_of"):
            continue
        old_style = not isinstance(c.get("mistakes"), list)
        legacy += old_style
        new = cc.grammar_score(c.get("errors") or [] if old_style else c["mistakes"])  # errors không có severity -> mặc định "vừa"
        if c["grammar"] == new and c.get("grammar_by_code"):
            continue
        changed += 1
        sessions.add(t["session_id"])
        if apply:
            c.setdefault("grammar_old", c["grammar"])
            c["grammar"], c["grammar_by_code"] = new, True
            db.exec_("UPDATE turns SET claude=? WHERE id=?", (db.js(c), t["id"]))
    n_sessions = 0
    for sid in sessions if apply else ():
        s = session_full(sid)
        if s and s["report"] and s["report"].get("score") is not None:  # buổi đã tổng kết: tính lại điểm buổi, giữ nhận xét của Claude
            db.exec_("UPDATE sessions SET report=? WHERE id=?", (db.js({**s["report"], **local_report(s, s["turns"])}), sid))
            n_sessions += 1
    return {"changed": changed, "legacy": legacy, "sessions": n_sessions}


async def grammar_rescore(request: Request):
    return JSONResponse(rescore_grammar(request.method == "POST"))


async def scales(_r):
    return JSONResponse(cc.SCALES)


@handle
async def phrases(request: Request):
    """Danh sách cụm từ gợi ý cho Azure (tên riêng, thuật ngữ). PUT {"text": "mỗi dòng một cụm"} lưu danh sách của anh."""
    if request.method == "PUT":
        az.save_custom_phrases(str((await body_json(request)).get("text") or ""))
    return JSONResponse({"custom": az.custom_phrases(), "defaults": az.DEFAULT_PHRASES, "profile": az.profile_phrases()})


async def grammar_list(_r):
    ps = db.q("SELECT * FROM grammar_patterns ORDER BY last_mistake DESC")
    by: dict[int, list] = defaultdict(list)
    for m in db.q("SELECT m.*, t.wav IS NOT NULL AS has_wav FROM grammar_mistakes m LEFT JOIN turns t ON t.id=m.turn_id ORDER BY m.created DESC"):
        by[m["pattern_id"]].append(m)
    for p in ps:
        p["mistakes"] = by[p["id"]]
    return JSONResponse({"patterns": ps, "today": dt.date.today().isoformat()})


def due_patterns(n: int) -> list[dict]:
    """Cấu trúc đến hạn, ưu tiên lỗi nặng rồi mắc nhiều."""
    ps = db.q("SELECT * FROM grammar_patterns WHERE due<=? ORDER BY n_mistakes DESC, due", (dt.date.today().isoformat(),))
    return sorted(ps, key=lambda p: SEV_RANK.get(p["severity"], 1))[:n]


@handle
async def grammar_review(request: Request):
    """Tạo buổi ôn: mỗi câu một cấu trúc, đổi kiểu bài theo số lần đã ôn (a nói lại câu đúng, b dịch nói, c tự đặt câu)."""
    d = await body_json(request)
    ids = [int(x) for x in d.get("pattern_ids") or [] if str(x).isdigit()][:30]
    ps = [p for p in (db.one("SELECT * FROM grammar_patterns WHERE id=?", (i,)) for i in ids) if p] if ids \
        else due_patterns(max(1, min(30, int(d.get("count") or 10))))
    if not ps:
        raise az.FriendlyError("Hôm nay không có cấu trúc nào đến hạn ôn.")
    items = []
    for p in ps:
        kind = "abc"[p["n_reviews"] % 3]
        m = db.one("SELECT original, corrected FROM grammar_mistakes WHERE pattern_id=? ORDER BY RANDOM() LIMIT 1", (p["id"],))
        if kind == "a" and not m:
            kind = "c"
        items.append({"pattern_id": p["id"], "kind": kind, "pattern": p["pattern"], "category": p["category"],
                      "text": m["original"] if kind == "a" else p["pattern"], "ref": m["corrected"] if kind == "a" else "",
                      "task": f"Nói lại cho đúng câu sai: {m['original']}" if kind == "a" else f"Tự đặt một câu mới dùng cấu trúc {p['pattern']}"})
    need = [i for i in items if i["kind"] == "b"]
    if need:
        try:
            for it, v in zip(need, await cc.review_prompts([{"pattern": i["pattern"], "examples": db.one(
                    "SELECT examples FROM grammar_patterns WHERE id=?", (i["pattern_id"],))["examples"]} for i in need])):
                it.update(text=v["vi"], ref_en=v["en"], task=f"Dịch sang tiếng Anh câu: {v['vi']} (đáp án gợi ý: {v['en']})")
        except cc.ClaudeError:  # Claude lỗi thì đổi sang tự đặt câu, buổi ôn vẫn chạy
            for it in need:
                it.update(kind="c", text=it["pattern"])
    sid = db.exec_("INSERT INTO sessions(started, mode, topic, settings, items) VALUES (?,?,?,?,?)",
                   (db.now(), "review", f"{len(items)} cấu trúc", db.js({"review": items}), db.js([i["text"] for i in items])))
    return JSONResponse({"id": sid})


@handle
async def turn_retry(request: Request):
    tid = int(request.path_params["id"])
    t = db.one("SELECT t.status, t.claude, s.mode, s.settings, t.q_idx FROM turns t JOIN sessions s ON s.id=t.session_id WHERE t.id=?", (tid,))
    if t and (is_fix(t) or t["mode"] == "review" and t["settings"]["review"][t["q_idx"]]["kind"] == "a"):
        t = None  # bài nói lại câu đúng, nói lại câu đã sửa: chỉ chấm bằng Azure
    if not t or t["status"] != "ok" or t["mode"] not in (*QA_MODES, "review"):
        raise az.FriendlyError("Lượt này không cần Claude chấm.")
    db.exec_("UPDATE turns SET claude_status='pending', claude=NULL WHERE id=?", (tid,))
    spawn(claude_turn(tid))
    return JSONResponse({"ok": True})


@handle
async def gen_questions(request: Request):
    d = await body_json(request)
    topic, level, n = d.get("topic"), d.get("level"), int(d.get("count") or 5)
    if topic not in cc.TOPICS or level not in cc.LEVELS or n not in (5, 10, 15):
        raise az.FriendlyError("Chủ đề, mức độ hoặc số câu không hợp lệ.")
    try:
        qs = await cc.gen_questions(topic, n, level, str(d.get("notes") or "")[:500])
    except cc.ClaudeError as e:
        raise az.FriendlyError(f"Claude chưa soạn được câu hỏi: {e} Bấm lại để thử.") from None
    return JSONResponse({"questions": qs})


@handle
async def gen_text(request: Request):
    """Claude soạn 10 câu nghe chép (kind=dictation) hoặc một đoạn đọc to (kind=passage), ưu tiên cấu trúc đang học và từ hay sai."""
    d = await body_json(request)
    kind, topic, level, style = d.get("kind"), d.get("topic"), d.get("level"), d.get("style")
    if kind not in ("dictation", "passage") or topic not in cc.TOPICS or level not in cc.LEVELS or kind == "passage" and style not in cc.STYLES:
        raise az.FriendlyError("Chủ đề, mức độ hoặc loại văn bản không hợp lệ.")
    pats = [p["pattern"] for p in db.q("SELECT pattern FROM grammar_patterns WHERE status<>'known' ORDER BY due, n_mistakes DESC LIMIT 8")]
    words = [w["word"] for w in words_due(15)]
    try:
        if kind == "dictation":
            return JSONResponse({"sentences": await cc.gen_dictation(topic, level, pats, words)})
        return JSONResponse({"text": await cc.gen_passage(topic, level, style, pats, words)})
    except cc.ClaudeError as e:
        raise az.FriendlyError(f"Claude chưa soạn được: {e} Bấm lại để thử.") from None


def dict_check(ref: str, typed: str) -> dict:
    """So câu gõ lại với câu gốc theo từng từ (bỏ hoa thường, dấu câu).
    shortcut: "I'm" khác "I am", "10" khác "ten"; câu Claude sinh đã viết số bằng chữ, cần thì thêm bảng quy đổi."""
    R, T = ref.split(), typed.split()
    a, b = [norm_word(x) for x in R], [norm_word(x) for x in T]
    out = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == "equal":
            out += [{"w": w, "t": "ok"} for w in R[i1:i2]]
            continue
        typ = T[j1:j2]
        for k, w in enumerate(R[i1:i2]):  # từ gốc gõ sai thì kèm chữ anh gõ, gõ thiếu thì "miss"
            out.append({"w": w, "t": "wrong", "typed": typ[k]} if k < len(typ) else {"w": w, "t": "miss"})
        out += [{"w": w, "t": "extra"} for w in typ[i2 - i1:]]
    ok = sum(1 for x in out if x["t"] == "ok")
    return {"words": out, "correct": ok, "total": len(R), "score": round(100 * ok / max(1, len(R), len(T)), 1)}


@handle
async def dictation(request: Request):
    """Lưu một câu chép chính tả thành một lượt (status dict, không có ghi âm). Mỗi câu chỉ chấm một lần vì chấm xong là lộ câu."""
    d = await body_json(request)
    sid, q_idx, typed = int(d.get("session_id") or 0), int(d.get("q_idx") or 0), str(d.get("typed") or "").strip()[:1000]
    sess = db.one("SELECT id, mode, items FROM sessions WHERE id=?", (sid,))
    if not sess or sess["mode"] != "listen" or not 0 <= q_idx < len(sess["items"]):
        raise az.FriendlyError("Không thấy câu này trong buổi nghe.")
    if not typed:
        raise az.FriendlyError("Anh chưa gõ gì.")
    if db.one("SELECT 1 FROM turns WHERE session_id=? AND q_idx=? AND status='dict'", (sid, q_idx)):
        raise az.FriendlyError("Câu này đã kiểm tra rồi.")
    ref = sess["items"][q_idx]
    tid = db.exec_("INSERT INTO turns(session_id, q_idx, prompt, reference_text, recognized_text, status, claude, claude_status, created)"
                   " VALUES (?,?,?,?,?,?,?,?,?)", (sid, q_idx, ref, ref, typed, "dict", db.js(dict_check(ref, typed)), "done", db.now()))
    return JSONResponse(db.one("SELECT * FROM turns WHERE id=?", (tid,)))


@handle
async def followup(request: Request):
    d = await body_json(request)
    sess = db.one("SELECT * FROM sessions WHERE id=?", (int(d.get("session_id") or 0),))
    if not sess:
        raise az.FriendlyError("Không thấy buổi luyện.")
    st = sess["settings"] or {}
    try:
        q = await cc.followup(st.get("topic", ""), st.get("level", "medium"), st.get("notes", ""),
                              str(d.get("question"))[:500], str(d.get("answer"))[:3000], str(d.get("planned"))[:500])
    except cc.ClaudeError as e:
        raise az.FriendlyError(str(e)) from None
    return JSONResponse({"question": q})


# ---------------------------------------------------------------- tổng kết buổi
def avg(xs) -> float | None:
    xs = [x for x in xs if x is not None]
    return round(sum(xs) / len(xs), 1) if xs else None


def final_turns(turns: list[dict]) -> list[dict]:
    """Mỗi câu lấy lượt hợp lệ có điểm cao nhất (bằng điểm thì lấy lần sau); chưa có lượt hợp lệ thì lấy lượt cuối.
    Lượt nói lại câu đã sửa (đọc theo câu mẫu) không tính điểm buổi."""
    by: dict[int, dict] = {}
    for t in turns:
        if is_fix(t):
            continue
        cur = by.get(t["q_idx"])
        if cur is None or cur["status"] != "ok" or (t["status"] == "ok" and (turn_score(t) or 0) >= (turn_score(cur) or 0)):
            by[t["q_idx"]] = t
    return [by[k] for k in sorted(by)]


def lang_score(t: dict) -> float | None:
    c = t.get("claude") or {}
    return avg([c.get(k) for k in ("grammar", "vocab", "content")]) if t["claude_status"] == "done" and not is_fix(t) else None


def turn_score(t: dict) -> float | None:
    lang = lang_score(t)
    return round(0.5 * t["pron"] + 0.5 * lang, 1) if lang is not None and t["pron"] is not None else t["pron"]


def phoneme_errors(turns: list[dict], n: int = 3) -> list[dict]:
    cnt, ex = Counter(), defaultdict(list)
    for t in turns:
        for w in bad_words((t.get("azure") or {}).get("words", []), 99):
            for p in w["bad_phonemes"]:
                cnt[p["ipa"]] += 1
                if w["word"] not in ex[p["ipa"]]:
                    ex[p["ipa"]].append(w["word"])
    return [{"ipa": k, "count": c, "words": ex[k][:4]} for k, c in cnt.most_common(n)]


def local_report(sess: dict, turns: list[dict]) -> dict:
    ok = [t for t in final_turns(turns) if t["status"] == "ok"]
    qa = sess["mode"] in QA_MODES
    a = {k: avg([t[k] for t in ok]) for k in ("pron", "accuracy", "fluency", "prosody", "completeness")}
    for k in ("grammar", "vocab", "content"):
        a[k] = avg([t["claude"].get(k) for t in ok if t["claude_status"] == "done"])
    lang = avg([a["grammar"], a["vocab"], a["content"]]) if qa else None
    a["lang"] = lang
    if qa:
        formula = "Điểm buổi = 50% Phát âm (điểm tổng Azure trung bình) + 50% Ngôn ngữ (trung bình ngữ pháp, từ vựng, nội dung của Claude)"
        if lang is None:
            formula += ". Chưa có điểm Claude nên tạm chỉ tính phát âm"
    else:
        formula = "Điểm buổi = điểm tổng phát âm Azure trung bình các câu"
    formula += ". Mỗi câu lấy lần nói có điểm cao nhất"
    score = round(0.5 * a["pron"] + 0.5 * lang, 1) if lang is not None and a["pron"] is not None else a["pron"]
    n_done = len(ok)
    if sess["mode"] == "listen":  # mỗi câu = trung bình điểm chép chính tả và điểm nói lại
        dic = {t["q_idx"]: t["claude"]["score"] for t in turns if t["status"] == "dict"}
        pron = {t["q_idx"]: t["pron"] for t in ok}
        per = [avg([dic.get(k), pron.get(k)]) for k in set(dic) | set(pron)]
        a["dict"], score, n_done = avg(dic.values()), avg(per), len(per)
        formula = "Mỗi câu = trung bình điểm chép chính tả (tỉ lệ từ gõ đúng) và điểm phát âm khi nói lại (lần cao nhất); điểm buổi = trung bình các câu"
    scored = sorted((t for t in ok if turn_score(t) is not None), key=turn_score)
    brief = lambda t: {"q_idx": t["q_idx"], "prompt": t["prompt"], "score": turn_score(t)}
    grammar = [f"{e.get('wrong')} → {e.get('right')}" for t in ok if t["claude_status"] == "done" for e in t["claude"].get("errors", [])]
    # tốc độ đọc cả buổi: tổng số từ / tổng thời gian nói, thời gian mỗi câu suy từ số từ/phút Azure đo
    nw = [(sum(1 for w in t["azure"]["words"] if w["error_type"] not in ("Omission", "Insertion")), (t["azure"].get("prosody_feedback") or {}).get("wpm"))
          for t in ok if t.get("azure")]
    mins = sum(n / w for n, w in nw if w)
    return {
        "score": score, "formula": formula, "avg": a, "n_items": len(sess["items"] or []), "n_done": n_done,
        "best": brief(scored[-1]) if scored else None, "worst": brief(scored[0]) if len(scored) > 1 else None,
        "pron_errors": phoneme_errors(ok), "grammar_local": grammar[:3],
        "wpm": round(sum(n for n, w in nw if w) / mins) if mins else None,
        "wb_words": [r["word"] for r in db.q("SELECT DISTINCT w.word FROM pron_word_events e JOIN pron_words w ON w.id=e.word_id"
                                             " WHERE e.session_id=? AND e.kind='error' AND w.status<>'ignored' ORDER BY w.word", (sess["id"],))],
    }


async def claude_report(sid: int) -> None:
    for _ in range(75):  # chờ các nhận xét từng câu xong (tối đa ~150 giây)
        if not db.one("SELECT 1 FROM turns WHERE session_id=? AND claude_status='pending'", (sid,)):
            break
        await asyncio.sleep(2)
    s = session_full(sid)
    rep = local_report(s, s["turns"])
    ok = [t for t in final_turns(s["turns"]) if t["status"] == "ok"]
    try:
        rep["claude"] = await cc.summarize(ok)
        rep["claude_status"] = "done"
    except Exception as e:
        rep["claude"], rep["claude_status"] = {"error": str(e)[:300]}, "error"
    db.exec_("UPDATE sessions SET report=? WHERE id=?", (db.js(rep), sid))


@handle
async def session_finish(request: Request):
    sid = int(request.path_params["id"])
    s = session_full(sid)
    if not s:
        raise az.FriendlyError("Không thấy buổi luyện.")
    rep = local_report(s, s["turns"])
    has_ok = any(t["status"] == "ok" for t in s["turns"])
    rep["claude_status"] = "pending" if s["mode"] in QA_MODES and has_ok else "none"
    db.exec_("UPDATE sessions SET report=?, finished=? WHERE id=?", (db.js(rep), db.now(), sid))
    if rep["claude_status"] == "pending":
        spawn(claude_report(sid))
    return JSONResponse(session_full(sid))


@handle
async def finish_old(_r):
    """Tổng kết các buổi cũ chưa tổng kết: chỉ tính số liệu, không gọi Claude. Giờ kết thúc = lúc nói lượt cuối."""
    rows = db.q("SELECT s.id, MAX(t.created) AS last FROM sessions s JOIN turns t ON t.session_id=s.id WHERE s.report IS NULL GROUP BY s.id")
    for r in rows:
        s = session_full(r["id"])
        rep = local_report(s, s["turns"]) | {"claude_status": "none"}
        db.exec_("UPDATE sessions SET report=?, finished=COALESCE(finished, ?) WHERE id=?", (db.js(rep), r["last"], r["id"]))
    return JSONResponse({"n": len(rows)})


# ---------------------------------------------------------------- lịch sử + tiến bộ
async def sessions_list(request: Request):
    mode = request.query_params.get("mode") or ""
    rows = db.q(
        "SELECT s.id, s.started, s.mode, s.topic, s.items, s.report, COUNT(t.id) AS n_turns, AVG(t.pron) AS pron"
        " FROM sessions s JOIN turns t ON t.session_id=s.id WHERE (?='' OR s.mode=?)"
        " GROUP BY s.id ORDER BY s.started DESC LIMIT 300",
        (mode, mode),
    )
    for r in rows:
        r["n_items"] = len(r.pop("items") or [])
        rep = r.pop("report") or {}
        r["score"] = rep.get("score")
    return JSONResponse(rows)


WORD_RE = re.compile(r"[^\w']+")


def weak_words(turns: list[dict], n: int) -> list[dict]:
    cnt, acc = Counter(), defaultdict(list)
    for t in turns:
        for w in bad_words((t.get("azure") or {}).get("words", []), 99):
            k = WORD_RE.sub("", (w["word"] or "").lower())
            if k:
                cnt[k] += 1
                acc[k].append(w["accuracy"])
    return [{"word": k, "count": c, "avg_accuracy": avg(acc[k])} for k, c in cnt.most_common(n)]


def ok_turns() -> list[dict]:
    return db.q("SELECT t.*, s.started FROM turns t JOIN sessions s ON s.id=t.session_id WHERE t.status='ok' ORDER BY t.id")


# ---------------------------------------------------------------- Sổ từ phát âm
WB_ACC = 70  # nói sai = độ chính xác dưới 70 hoặc Azure báo Mispronunciation
WB_PASS = 85  # luyện: từ đơn và từ trong câu đều từ 85 mới tính đạt
WB_PAD = 0.15  # giây đệm hai đầu khi tách đoạn từ trong câu để chấm lại
WB_STREAK = 3  # đạt 3 lượt liên tiếp, ở ít nhất 2 ngày khác nhau -> Đã đúng
WB_SKIP = {"the", "and", "uhm", "umm", "hmm", "erm", "huh", "yeah", "okay"}  # cộng mọi từ dưới 3 chữ cái (a, an, um, uh...)
SENT_RE = re.compile(r"(?<=[.!?])\s+")


def norm_word(w: str | None) -> str:
    return WORD_RE.sub("", (w or "").lower())


def sentence_with(text: str, k: str) -> str:
    """Câu (trong đoạn anh nói) có chứa từ k."""
    return next((s.strip()[:300] for s in SENT_RE.split(text or "") if k in map(norm_word, s.split())), "")


def is_name(text: str, k: str) -> bool:
    """Từ chỉ xuất hiện viết hoa giữa câu là tên riêng (Azure viết hoa tên người, tên hãng): không ghi vào sổ."""
    toks = re.findall(r"[\w']+|[.!?]", text or "")
    hits = [i for i, x in enumerate(toks) if x.lower() == k]
    return k != "i" and bool(hits) and all(toks[i][0].isupper() and i > 0 and toks[i - 1] not in ".!?" for i in hits)


def record_word_errors(t: dict) -> int:
    """Ghi các từ Azure chấm sai của một lượt nói vào Sổ từ. Từ đã có thì mất chuỗi đạt, Đã đúng mở lại Cần luyện. Trả số từ mới."""
    text, new, seen = t["reference_text"] or t["recognized_text"] or "", 0, set()
    for w in (t["azure"] or {}).get("words", []):
        if w.get("accuracy") is None or w["error_type"] in ("Omission", "Insertion"):
            continue
        k = norm_word(w["word"])
        if not (w["accuracy"] < WB_ACC or w["error_type"] == "Mispronunciation") or len(k) < 3 or k in WB_SKIP \
                or k in seen or not k.isalpha() and "'" not in k or is_name(text, k):
            continue
        seen.add(k)
        p = db.one("SELECT id, status FROM pron_words WHERE word=?", (k,))
        if p and p["status"] == "ignored":
            continue
        if p:
            db.exec_("UPDATE pron_words SET streak=0, streak_day=NULL, status='learning' WHERE id=?", (p["id"],))
        else:
            new += 1
        pid = p["id"] if p else db.exec_("INSERT INTO pron_words(word, created) VALUES (?,?)", (k, t["created"]))
        db.exec_("INSERT INTO pron_word_events(word_id, turn_id, session_id, kind, score, phonemes, text, created) VALUES (?,?,?,?,?,?,?,?)",
                 (pid, t["id"], t["session_id"], "error", w["accuracy"], db.js(w.get("bad_phonemes") or []), sentence_with(text, k), t["created"]))
    return new


_lookup_running = False


async def lookup_words() -> None:
    """Hỏi Claude IPA, âm tiết, nghĩa, mẹo cho từ mới vào sổ, mỗi lần 15 từ, mỗi từ tối đa 3 lần thử."""
    global _lookup_running
    if _lookup_running:
        return
    _lookup_running = True
    try:
        while rows := db.q("SELECT id, word FROM pron_words WHERE ipa IS NULL AND status<>'ignored' AND info_tries<3 ORDER BY id LIMIT 15"):
            db.exec_(f"UPDATE pron_words SET info_tries=info_tries+1 WHERE id IN ({','.join('?' * len(rows))})", [r["id"] for r in rows])
            try:
                info = await cc.word_info([r["word"] for r in rows])
            except cc.ClaudeError:
                continue
            for r in rows:
                i = info.get(r["word"])
                if i and not i["valid"]:
                    db.exec_("UPDATE pron_words SET status='ignored' WHERE id=?", (r["id"],))
                elif i:
                    db.exec_("UPDATE pron_words SET ipa=?, syllables=?, meaning_vi=?, tip_vi=?, sentence=? WHERE id=?",
                             (i["ipa"], db.js(i["syllables"]), i["meaning_vi"], i["tip_vi"], i["sentence"], r["id"]))
    finally:
        _lookup_running = False


def wb_next(p: dict, passed: bool, today: dt.date) -> dict:
    """Luật "đúng thì thôi": đạt 3 lượt liên tiếp, ở ít nhất 2 ngày khác nhau thì Đã đúng; một lượt chưa đạt là về 0."""
    if not passed:
        return {"streak": 0, "streak_day": None, "status": "learning", "last_pass_day": p["last_pass_day"]}
    d, streak = today.isoformat(), p["streak"] + 1
    first = p["streak_day"] or d  # ngày bắt đầu chuỗi đạt hiện tại
    return {"streak": streak, "streak_day": first, "status": "mastered" if streak >= WB_STREAK and first < d else "near", "last_pass_day": d}


def wb_flat(phs: list[dict] | None) -> bool:
    """Azure không tách được từng âm: mọi âm của từ có cùng một điểm (thường đúng bằng điểm cả từ)."""
    sc = [p.get("score") for p in phs or []]
    return len(sc) >= 2 and None not in sc and len(set(sc)) == 1


def wb_pass(score: float, flat: bool, clip_score: float | None) -> str | None:
    """Luật đạt (cả bước 1 và bước 2), không có luật nào khác:
    - điểm trong câu (hoặc từ đơn) >= WB_PASS -> "sent";
    - HOẶC trong câu bị flat (Azure chỉ cho điểm cả từ) VÀ chấm tách riêng đoạn đó >= WB_PASS -> "clip".
    Không flat thì Azure đã chấm được từng âm trong câu, điểm tách cao cũng không tính."""
    if score >= WB_PASS:
        return "sent"
    if flat and clip_score is not None and clip_score >= WB_PASS:
        return "clip"
    return None


def wb_clip(t: dict, w: dict, word: str) -> dict | None:
    """Tách đoạn wav của từ trong câu (đệm WB_PAD hai đầu) rồi chấm lại riêng từ đó.
    None = lượt cũ không có mốc thời gian: bỏ qua. Lỗi khi cắt hoặc chấm: ghi log, trả clip_error để màn hình báo."""
    if w.get("offset") is None or not w.get("duration") or not t.get("wav"):
        return None
    try:
        with tempfile.TemporaryDirectory() as d:  # chấm xong là xoá
            clip = Path(d) / "clip.wav"
            az.cut_wav(ROOT / t["wav"], clip, w["offset"] - WB_PAD, w["offset"] + w["duration"] + WB_PAD)
            r = az.assess(clip, word, lambda s: db.add_usage(stt_seconds=s))
        cw = next((x for x in r["words"] if norm_word(x["word"]) == word and x["error_type"] not in ("Insertion", "Omission")), None)
        if not cw or cw.get("accuracy") is None:
            raise az.FriendlyError("Azure không nghe thấy từ trong đoạn tách.")
        return {"clip_score": cw["accuracy"], "clip_phonemes": cw.get("phonemes") or []}
    except Exception as e:
        logging.getLogger("wordbook").warning("chấm tách lượt %s từ %r lỗi: %r", t.get("id"), word, e)
        return {"clip_score": None, "clip_error": str(e) or type(e).__name__}


def wb_practice(t: dict, it: dict) -> dict:
    """Chấm một lần luyện Sổ từ. Mỗi buổi tính một lượt cho mỗi từ: đọc từ đơn đến khi đạt (đọc lại bao nhiêu cũng được),
    rồi lần ĐẦU đọc câu chứa từ quyết định lượt đó đạt hay không. Đọc câu trước mà đạt thì tính luôn cả từ đơn."""
    w = next((x for x in t["azure"]["words"] if norm_word(x["word"]) == it["word"] and x["error_type"] != "Insertion"), {})
    score = w.get("accuracy") or 0
    res = {"wb": it["kind"], "word": it["word"], "score": score, "phonemes": w.get("phonemes") or []}
    if it["kind"] == "sent":
        res["flat"] = wb_flat(res["phonemes"])
        if score < WB_PASS and (clip := wb_clip(t, w, it["word"])):
            res.update(clip)
    by = wb_pass(score, res.get("flat", False), res.get("clip_score"))
    res["passed"] = bool(by)
    if by == "clip":
        res["passed_by"] = "clip"
    db.exec_("INSERT INTO pron_word_events(word_id, turn_id, session_id, kind, score, phonemes, text, created, clip_score) VALUES (?,?,?,?,?,?,?,?,?)",
             (it["word_id"], t["id"], t["session_id"], it["kind"], score, db.js(w.get("bad_phonemes") or []), it["text"], t["created"], res.get("clip_score")))
    if it["kind"] == "sent":
        word_ok = res["passed"] or db.one("SELECT 1 FROM pron_word_events WHERE session_id=? AND word_id=? AND kind='word' AND score>=?",
                                          (t["session_id"], it["word_id"], WB_PASS))
        first = not any((x["claude"] or {}).get("srs") for x in db.q(
            "SELECT claude FROM turns WHERE session_id=? AND q_idx=? AND id<>? AND claude_status='done'", (t["session_id"], t["q_idx"], t["id"])))
        p = db.one("SELECT * FROM pron_words WHERE id=?", (it["word_id"],))
        res["need_word"] = not word_ok
        if word_ok and first and p:
            nx = wb_next(p, res["passed"], dt.date.today())
            db.exec_("UPDATE pron_words SET streak=?, streak_day=?, status=?, last_pass_day=? WHERE id=?",
                     (nx["streak"], nx["streak_day"], nx["status"], nx["last_pass_day"], p["id"]))
            res["srs"] = nx
    return res


def words_due(n: int = 999) -> list[dict]:
    """Từ cần luyện hôm nay: chưa Đã đúng và hôm nay chưa đạt lượt nào, sai nhiều trước."""
    return db.q("SELECT w.*, (SELECT COUNT(*) FROM pron_word_events e WHERE e.word_id=w.id AND e.kind='error') AS n_errors"
                " FROM pron_words w WHERE status IN ('learning','near') AND (last_pass_day IS NULL OR last_pass_day<?)"
                " ORDER BY n_errors DESC, w.id LIMIT ?", (dt.date.today().isoformat(), n))


async def wordbook_list(_r):
    db.exec_("UPDATE pron_words SET info_tries=2 WHERE ipa IS NULL AND info_tries>=3 AND status<>'ignored'")  # mỗi lần mở sổ thử lại 1 lần
    if db.one("SELECT 1 FROM pron_words WHERE ipa IS NULL AND status<>'ignored'"):
        spawn(lookup_words())
    today = dt.date.today().isoformat()
    ev: dict[int, list] = defaultdict(list)
    for e in db.q("SELECT word_id, turn_id, kind, score, phonemes, text, created FROM pron_word_events ORDER BY id"):
        ev[e["word_id"]].append(e)
    ws = db.q("SELECT * FROM pron_words WHERE status<>'ignored'")
    for w in ws:
        es = ev[w["id"]]
        errs, prac = [e for e in es if e["kind"] == "error"], [e for e in es if e["kind"] != "error"]
        cnt = Counter((p["ipa"], bool(p.get("final"))) for e in es for p in e["phonemes"] or [])
        w.update(n_errors=len(errs), last_error=errs[-1]["created"] if errs else None, n_practice=len(prac),
                 best_recent=max((e["score"] for e in prac[-6:]), default=None),  # điểm cao nhất 6 lần luyện gần nhất
                 phonemes=[{"ipa": i, "final": f, "count": c} for (i, f), c in cnt.most_common(6)],
                 said=[{"text": e["text"], "turn_id": e["turn_id"], "score": e["score"], "created": e["created"]} for e in errs[::-1] if e["text"]][:5],
                 due=w["status"] in ("learning", "near") and (w["last_pass_day"] or "") < today)
    return JSONResponse({"words": ws, "today": today})


@handle
async def wordbook_practice(request: Request):
    """Tạo buổi luyện Sổ từ: mỗi từ 2 bước, đọc từ đơn rồi đọc trong một câu ngắn.
    Câu Claude viết trước (câu anh từng nói là chữ Azure chép lại, hay méo khi từ đó bị đọc sai), chưa có thì lấy câu anh từng nói."""
    d = await body_json(request)
    ids = [int(x) for x in d.get("word_ids") or [] if str(x).isdigit()][:30]
    n = max(1, min(30, int(d.get("count") or 10)))
    ws = [w for w in (db.one("SELECT * FROM pron_words WHERE id=?", (i,)) for i in ids) if w]
    if not ids or d.get("count"):  # bấm một thẻ: bắt đầu từ từ đó, nối các từ cần luyện khác phía sau cho đủ count
        ws += [w for w in words_due(n + len(ws)) if w["id"] not in ids][:max(0, n - len(ws))]
    if not ws:
        raise az.FriendlyError("Hôm nay không còn từ nào cần luyện.")
    steps, info = [], {}
    for w in ws:
        said = [e["text"] for e in db.q("SELECT text FROM pron_word_events WHERE word_id=? AND kind='error' AND text<>'' ORDER BY id DESC", (w["id"],))]
        sent = w["sentence"] or next((s for s in said if 4 <= len(s.split()) <= 15), None) or f"Can you say {w['word']} for me?"
        base = {"word_id": w["id"], "word": w["word"]}
        steps += [{**base, "kind": "word", "text": w["word"]}, {**base, "kind": "sent", "text": sent}]
        bad = Counter(p["ipa"] for e in db.q("SELECT phonemes FROM pron_word_events WHERE word_id=?", (w["id"],)) for p in e["phonemes"] or [])
        info[w["id"]] = {k: w[k] for k in ("ipa", "syllables", "meaning_vi", "tip_vi", "status", "streak")} | {"bad": [i for i, _ in bad.most_common(4)]}
    sid = db.exec_("INSERT INTO sessions(started, mode, topic, settings, items) VALUES (?,?,?,?,?)",
                   (db.now(), "words", ", ".join(w["word"] for w in ws)[:200], db.js({"wb": steps, "info": info}), db.js([s["text"] for s in steps])))
    return JSONResponse({"id": sid})


def streak_of(days) -> int:
    """Số ngày luyện liên tiếp tính tới hôm nay (hoặc hôm qua nếu hôm nay chưa luyện)."""
    days, today, n = set(days), dt.date.today(), 0
    day = today if today in days else today - dt.timedelta(days=1)
    while day in days:
        n, day = n + 1, day - dt.timedelta(days=1)
    return n


async def home(_r):
    turns = ok_turns()
    today = dt.date.today().isoformat()
    secs = sum(wav_secs(t["wav"]) for t in db.q("SELECT wav FROM turns WHERE created LIKE ?", (today + "%",)))
    last = db.one("SELECT s.id, s.mode, s.topic, s.started, s.items, s.finished, COUNT(t.id) AS n_turns FROM sessions s"
                  " JOIN turns t ON t.session_id=s.id GROUP BY s.id ORDER BY s.started DESC LIMIT 1")
    if last:  # resume = câu đầu tiên chưa nói, để nút Luyện tiếp mở đúng câu đang dở
        n = last["n_items"] = len(last.pop("items") or [])
        said = {t["q_idx"] for t in db.q("SELECT q_idx, claude FROM turns WHERE session_id=? AND status<>'dict'", (last["id"],)) if not is_fix(t)}
        if last["mode"] == "words":  # buổi luyện từ: mỗi từ 2 câu (từ đơn, trong câu); từ đã đọc câu thì coi như xong
            said = {q for s in said if s % 2 for q in (s - 1, s)}
        last["resume"] = next((i for i in range(n) if i not in said), max(0, n - 1))
    done = defaultdict(set)  # hạn mức mỗi ngày: từ / cấu trúc đã tính lượt hôm nay (đạt hay chưa đạt đều tính là đã làm)
    for e in srs_events():
        if e["day"] == today:
            done[e["kind"]].add(e["id"])
    return JSONResponse({
        "words_done": len(done["word"]), "grammar_done": len(done["pattern"]),
        "streak": streak_of(dt.date.fromisoformat(t["started"][:10]) for t in turns),
        "minutes_today": round(secs / 60, 1),
        "turns_today": sum(1 for t in turns if t["created"].startswith(today)),
        "weak_words": weak_words(turns, 8),
        "grammar_due": db.one("SELECT COUNT(*) AS n FROM grammar_patterns WHERE due<=?", (today,))["n"],
        "words_due": [{"id": w["id"], "word": w["word"], "n_errors": w["n_errors"]} for w in words_due()],
        "last": last,
    })


# ---------------------------------------------------------------- màn Tiến độ: tuần / tháng / quý / năm
@functools.lru_cache(maxsize=None)
def wav_secs(rel: str | None) -> float:
    """Độ dài một file ghi âm (file không đổi sau khi ghi nên nhớ lại). File đã bị xoá tay thì tính 0."""
    try:
        return az.wav_seconds(ROOT / rel) if rel else 0.0
    except (OSError, EOFError, wave.Error):
        return 0.0


def parse_day(s: str | None) -> dt.date:
    try:
        return dt.date.fromisoformat(s or "")
    except ValueError:
        return dt.date.today()


def add_months(d: dt.date, n: int) -> dt.date:
    y, m = divmod(d.month - 1 + n, 12)
    return dt.date(d.year + y, m + 1, 1)


def period(kind: str, d: dt.date) -> tuple[dt.date, dt.date, dt.date]:
    """(đầu kỳ, hết kỳ không tính, đầu kỳ trước) của tuần (thứ Hai), tháng, quý hoặc năm chứa ngày d."""
    if kind == "week":
        a = d - dt.timedelta(days=d.weekday())
        return a, a + dt.timedelta(days=7), a - dt.timedelta(days=7)
    k = {"month": 1, "quarter": 3, "year": 12}[kind]
    a = dt.date(d.year, (d.month - 1) // k * k + 1, 1)
    return a, add_months(a, k), add_months(a, -k)


def srs_events() -> list[dict]:
    """Các lượt ôn cấu trúc / luyện Sổ từ có tính vào lịch (claude.srs), theo thời gian.
    became = lượt vừa lên Thuộc / Đã đúng.
    shortcut: không thấy lúc nói sai làm Thuộc tụt về Đang học (việc đó không ghi lượt), nên lên Thuộc lần hai không đếm; cần thì thêm bảng sự kiện trạng thái."""
    last, out = {}, []
    for t in db.q("SELECT t.id, t.q_idx, t.claude, t.created, s.mode, s.settings FROM turns t JOIN sessions s ON s.id=t.session_id"
                  " WHERE t.claude_status='done' AND s.mode IN ('review', 'words') ORDER BY t.id"):
        c, review = t["claude"] or {}, t["mode"] == "review"
        items = (t["settings"] or {}).get("review" if review else "wb") or []
        if not c.get("srs") or t["q_idx"] >= len(items):
            continue
        it, top = items[t["q_idx"]], "known" if review else "mastered"
        key = ("pattern", it["pattern_id"]) if review else ("word", it["word_id"])
        out.append({"kind": key[0], "id": key[1], "name": it["pattern"] if review else it["word"], "day": t["created"][:10],
                    "turn_id": t["id"], "passed": bool(c.get("passed")), "status": c["srs"]["status"],
                    "became": c["srs"]["status"] == top and last.get(key) != top})
        last[key] = c["srs"]["status"]
    return out


def longest_streak(days: list[str]) -> int:
    best = run = 0
    prev = None
    for d in sorted(dt.date.fromisoformat(x) for x in days):
        run = run + 1 if prev and d - prev == dt.timedelta(days=1) else 1
        best, prev = max(best, run), d
    return best


# Mỗi chế độ luyện thuộc đúng một nhóm kỹ năng (một màu trên biểu đồ). Thêm chế độ mới thì xếp vào đây; selftest kiểm tra đủ mọi chế độ của app.js.
SKILLS = {"pv": "Phỏng vấn", "gt": "Giao tiếp", "doc": "Đọc to, Nhại giọng, Nghe", "tu": "Luyện sửa lỗi"}
SKILL_OF = {"script": "pv", "free": "gt", "read": "doc", "shadow": "doc", "listen": "doc", "words": "tu", "pairs": "tu", "review": "tu"}
SUBSCORES = {"accuracy": "Độ chính xác", "fluency": "Độ trôi chảy", "prosody": "Ngữ điệu", "completeness": "Độ đầy đủ"}
DOW, DOW_S = ("Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ nhật"), ("T2", "T3", "T4", "T5", "T6", "T7", "CN")
dm = lambda d: d.strftime("%d/%m")


def scored_turns(a: str, b: str) -> list[dict]:
    """Lượt nói có chấm điểm trong [a, b): bỏ lượt hỏng, quá ngắn, chép chính tả. Giờ là giờ máy lúc ghi (máy anh để giờ Việt Nam)."""
    return db.q("SELECT t.id, t.session_id, t.pron, t.accuracy, t.fluency, t.prosody, t.completeness, t.claude, t.claude_status, t.created,"
                " s.mode, s.topic FROM turns t JOIN sessions s ON s.id=t.session_id"
                " WHERE t.status='ok' AND t.pron IS NOT NULL AND t.created>=? AND t.created<? ORDER BY t.created, t.id", (a, b))


def split_units(kind: str, a: dt.date, b: dt.date) -> list[tuple[dt.date, dt.date]]:
    """Đơn vị của kỳ: từng ngày (tuần, tháng), từng tuần thứ Hai cắt theo kỳ (quý), từng tháng (năm)."""
    nxt = {"week": lambda x: x + dt.timedelta(days=1), "month": lambda x: x + dt.timedelta(days=1),
           "quarter": lambda x: x + dt.timedelta(days=7 - x.weekday()), "year": lambda x: add_months(x, 1)}[kind]
    out, x = [], a
    while x < b:
        y = min(nxt(x), b)
        out.append((x, y))
        x = y
    return out


def top_of(rows: list[dict], key: str, n: int) -> list[dict]:
    cnt = Counter((r["id"], r[key]) for r in rows)
    return [{"id": i, key: k, "n": c} for (i, k), c in cnt.most_common(n)]


def unit_summary(ts: list[dict], errs: list[dict], words: list[dict]) -> dict:
    """Lượt theo nhóm kỹ năng, điểm TB (phát âm theo lượt, ngôn ngữ theo lượt có chấm Claude), số buổi, giờ đầu–cuối, lỗi cấu trúc, từ sai."""
    mix = Counter(SKILL_OF[t["mode"]] for t in ts)
    return {"n": len(ts), "mix": {k: mix[k] for k in SKILLS if mix[k]},
            "pa": avg(t["pron"] for t in ts), "nn": avg(lang_score(t) for t in ts),
            "sessions": len({t["session_id"] for t in ts}), "days": len({t["created"][:10] for t in ts}),
            "first": ts[0]["created"][11:16] if ts else None, "last": ts[-1]["created"][11:16] if ts else None,
            "n_errs": len({e["id"] for e in errs}), "n_words": len({w["id"] for w in words}),
            "errs": top_of(errs, "pattern", 3), "words": top_of(words, "word", 8)}


def by_key(ts: list[dict], key) -> dict:
    out = defaultdict(list)
    for t in ts:
        out[key(t)].append(t)
    return out


def range_report(kind: str, d: dt.date, today: dt.date) -> dict:
    a, b, pa = period(kind, d)
    A, B = a.isoformat(), b.isoformat()
    ts = scored_turns(A, B)
    errs = db.q("SELECT m.created, p.id, p.pattern FROM grammar_mistakes m JOIN grammar_patterns p ON p.id=m.pattern_id"
                " WHERE m.created>=? AND m.created<? ORDER BY m.id", (A, B))
    words = db.q("SELECT e.created, w.id, w.word FROM pron_word_events e JOIN pron_words w ON w.id=e.word_id"
                 " WHERE e.kind='error' AND w.status<>'ignored' AND e.created>=? AND e.created<? ORDER BY e.id", (A, B))
    units = []
    for x, y in split_units(kind, a, b):
        X, Y = x.isoformat(), y.isoformat()
        inside = lambda r: X <= r["created"] < Y
        u_ts = [t for t in ts if inside(t)]
        u = {"start": X, "end": Y, "future": x > today, "today": x <= today < y,
             **unit_summary(u_ts, [e for e in errs if inside(e)], [w for w in words if inside(w)])}
        if kind in ("week", "month"):
            u.update(lab=f"{DOW_S[x.weekday()]} · {x.day}/{x.month}" if kind == "week" else str(x.day),
                     title=f"{DOW[x.weekday()]}, {x.day}/{x.month}", big=x.day)
            u["rows"] = [{"id": sid, "mode": s[0]["mode"], "skill": SKILL_OF[s[0]["mode"]], "topic": s[0]["topic"], "time": s[0]["created"][11:16],
                          "n": len(s), "pa": avg(t["pron"] for t in s), "nn": avg(lang_score(t) for t in s)}
                         for sid, s in by_key(u_ts, lambda t: t["session_id"]).items()]
        else:
            last = y - dt.timedelta(days=1)
            if kind == "quarter":
                w = x.isocalendar()[1]
                u.update(lab=f"T{w}", title=f"Tuần {w} · {dm(x)} – {dm(last)}", big=w)
            else:
                u.update(lab=f"Th{x.month}", title=f"Tháng {x.month} · {dm(x)} – {dm(last)}", big=x.month)
            u["rows"] = []
            for day, s in by_key(u_ts, lambda t: t["created"][:10]).items():
                dd, mix = dt.date.fromisoformat(day), Counter(SKILL_OF[t["mode"]] for t in s)
                u["rows"].append({"date": day, "lab": f"{DOW_S[dd.weekday()]} {dd.day}/{dd.month}", "skill": mix.most_common(1)[0][0], "n": len(s),
                                  "sessions": [{"mode": g[0]["mode"], "topic": g[0]["topic"]} for g in by_key(s, lambda t: t["session_id"]).values()],
                                  "pa": avg(t["pron"] for t in s), "nn": avg(lang_score(t) for t in s)})
        units.append(u)
    prev = scored_turns(pa.isoformat(), A)
    days_on = sorted({t["created"][:10] for t in ts})
    subs = [(v, SUBSCORES[k]) for k in SUBSCORES if (v := avg(t[k] for t in ts)) is not None]
    week_no = a.isocalendar()[1]
    label = {"week": f"Tuần {week_no} · {dm(a)} – {dm(b - dt.timedelta(days=1))}", "month": f"Tháng {a.month} / {a.year}",
             "quarter": f"Quý {(a.month - 1) // 3 + 1} / {a.year}", "year": f"Năm {a.year}"}[kind]
    return {
        "unit": kind, "date": A, "end": B, "label": label, "today": today.isoformat(), "skills": SKILLS,
        "prev_date": pa.isoformat(), "next_date": B, "has_next": b <= today,
        "has_prev": bool(db.one("SELECT 1 FROM turns WHERE status='ok' AND pron IS NOT NULL AND created<? LIMIT 1", (A,))),
        "total": unit_summary(ts, errs, words), "units": units,
        "kpi": {"days": len(days_on), "span_days": (b - a).days, "streak": longest_streak(days_on), "prev_n": len(prev),
                "prev_nn": avg(lang_score(t) for t in prev), "weak": {"name": min(subs)[1], "v": min(subs)[0]} if subs else None},
    }


async def progress_range(request: Request):
    """Màn Tiến độ: một tuần, tháng, quý hoặc năm chứa ngày date, chia theo ngày / tuần / tháng."""
    kind = request.query_params.get("unit")
    if kind not in ("week", "month", "quarter", "year"):
        return err("Kỳ không hợp lệ.")
    return JSONResponse(range_report(kind, parse_day(request.query_params.get("date")), dt.date.today()))


async def recording(request: Request):
    t = db.one("SELECT wav FROM turns WHERE id=?", (int(request.path_params["id"]),))
    path = (ROOT / t["wav"]).resolve() if t and t["wav"] else None
    if not path or not path.is_file() or REC_ROOT.resolve() not in path.parents:
        return err("Không thấy file ghi âm.", 404)
    return FileResponse(path, media_type="audio/wav")


if not db.one("SELECT 1 FROM pron_word_events LIMIT 1"):  # lần đầu có Sổ từ: ghi luôn các từ sai trong lịch sử cũ
    for _t in db.q("SELECT * FROM turns WHERE azure IS NOT NULL ORDER BY id"):
        record_word_errors(_t)

routes = [
    Route("/", index),
    Route("/api/voices", voices),
    Route("/api/usage", usage),
    Route("/api/tts", tts),
    Route("/api/sets", sets_list, methods=["GET"]),
    Route("/api/sets", sets_create, methods=["POST"]),
    Route("/api/sets/{id:int}", sets_item, methods=["PUT", "DELETE"]),
    Route("/api/sessions", session_create, methods=["POST"]),
    Route("/api/sessions", sessions_list, methods=["GET"]),
    Route("/api/sessions/finish-old", finish_old, methods=["POST"]),
    Route("/api/progress/range", progress_range),
    Route("/api/home", home),
    Route("/api/wordbook", wordbook_list),
    Route("/api/wordbook/practice", wordbook_practice, methods=["POST"]),
    Route("/api/sessions/{id:int}", session_get),
    Route("/api/sessions/{id:int}/finish", session_finish, methods=["POST"]),
    Route("/api/turns/{id:int}", turn_get),
    Route("/api/turns/{id:int}/claude", turn_retry, methods=["POST"]),
    Route("/api/assess", assess, methods=["POST"]),
    Route("/api/questions", gen_questions, methods=["POST"]),
    Route("/api/followup", followup, methods=["POST"]),
    Route("/api/gen-text", gen_text, methods=["POST"]),
    Route("/api/dictation", dictation, methods=["POST"]),
    Route("/api/recording/{id:int}", recording),
    Route("/api/grammar", grammar_list),
    Route("/api/grammar/review", grammar_review, methods=["POST"]),
    Route("/api/grammar/backfill", grammar_backfill, methods=["GET", "POST"]),
    Route("/api/grammar/rescore", grammar_rescore, methods=["GET", "POST"]),
    Route("/api/scales", scales),
    Route("/api/phrases", phrases, methods=["GET", "PUT"]),
    Route("/static/{name:path}", static),
]
app = Starlette(routes=routes)

if __name__ == "__main__":
    import threading
    import webbrowser

    threading.Timer(1.5, webbrowser.open, ["http://localhost:8765"]).start()
    uvicorn.run(app, host="127.0.0.1", port=8765, log_level="warning")
