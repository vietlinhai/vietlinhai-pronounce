"""Web app luyện nói tiếng Anh. Chạy: .venv\\Scripts\\python.exe webapp\\app.py  -> http://localhost:8765"""
from __future__ import annotations

import asyncio
import datetime as dt
import hashlib
import io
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
    return FileResponse(HERE / "static" / "index.html")


async def voices(_r):
    return JSONResponse(az.VOICES)


async def usage(_r):
    return JSONResponse(db.get_usage())


@handle
async def tts(request: Request):
    text = (request.query_params.get("text") or "").strip()[:3000]
    voice = request.query_params.get("voice") or "en-US-AndrewNeural"
    rate = SPEEDS.get(request.query_params.get("speed") or "1")
    if not text:
        raise az.FriendlyError("Không có chữ để đọc.")
    if voice not in az.VOICE_IDS or rate is None:
        raise az.FriendlyError("Giọng hoặc tốc độ không hợp lệ.")
    TTS_CACHE.mkdir(parents=True, exist_ok=True)
    path = TTS_CACHE / (hashlib.sha256(f"{text}|{voice}|{rate}".encode()).hexdigest()[:32] + ".mp3")
    if not path.exists():
        data = await asyncio.to_thread(az.synthesize_mp3, text, voice, rate)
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
    if mode not in ("script", "free", "shadow", "words", "pairs") or not items:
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
    sess = db.one("SELECT id, mode FROM sessions WHERE id=?", (sid,))
    if not sess:
        raise az.FriendlyError("Không thấy buổi luyện.")
    upload = form.get("audio")
    data = await upload.read() if upload else b""
    if len(data) > 25_000_000:
        raise az.FriendlyError("Bản ghi quá dài (tối đa khoảng 10 phút).")
    _check_wav(data)
    prompt = str(form.get("prompt") or "")[:5000]
    ref = str(form.get("reference_text") or "")[:5000]
    day = REC_ROOT / dt.date.today().isoformat()
    day.mkdir(parents=True, exist_ok=True)
    wav = day / f"web-{dt.datetime.now():%H%M%S}-s{sid}-q{q_idx}.wav"
    wav.write_bytes(data)

    res = await asyncio.to_thread(az.assess, wav, ref, lambda s: db.add_usage(stt_seconds=s))
    s = res["sentence"]
    short = not ref and len(res["recognized_text"].split()) < MIN_WORDS
    status = "too_short" if short else "ok"
    want_claude = sess["mode"] in QA_MODES and not short
    tid = db.exec_(
        "INSERT INTO turns(session_id, q_idx, prompt, reference_text, recognized_text, azure, pron, accuracy, fluency,"
        " prosody, completeness, status, claude_status, wav, created) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (sid, q_idx, prompt, ref or None, res["recognized_text"], db.js(res), s["pron_score"], s["accuracy"],
         s["fluency"], s["prosody"], s["completeness"], status, "pending" if want_claude else "none",
         str(wav.relative_to(ROOT)), db.now()),
    )
    if want_claude:
        spawn(claude_turn(tid))
    return JSONResponse(db.one("SELECT * FROM turns WHERE id=?", (tid,)))


# ---------------------------------------------------------------- Claude chạy nền
def bad_words(words: list[dict], n: int = 6) -> list[dict]:
    ws = [w for w in words if w.get("accuracy") is not None and w["accuracy"] < 80 and w["error_type"] not in ("Omission", "Insertion")]
    return sorted(ws, key=lambda w: w["accuracy"])[:n]


async def claude_turn(tid: int) -> None:
    t = db.one("SELECT * FROM turns WHERE id=?", (tid,))
    try:
        res = await cc.eval_turn(t["prompt"], t["recognized_text"], bad_words(t["azure"]["words"]))
        db.exec_("UPDATE turns SET claude=?, claude_status='done' WHERE id=?", (db.js(res), tid))
    except Exception as e:  # Claude lỗi gì cũng chỉ ảnh hưởng phần nhận xét, điểm Azure vẫn giữ
        db.exec_("UPDATE turns SET claude=?, claude_status='error' WHERE id=?", (db.js({"error": str(e)[:300]}), tid))


@handle
async def turn_retry(request: Request):
    tid = int(request.path_params["id"])
    t = db.one("SELECT t.status, s.mode FROM turns t JOIN sessions s ON s.id=t.session_id WHERE t.id=?", (tid,))
    if not t or t["status"] != "ok" or t["mode"] not in QA_MODES:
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
    """Mỗi câu lấy lượt cuối cùng hợp lệ (nói lại thì lấy lần sau)."""
    by: dict[int, dict] = {}
    for t in turns:
        if t["status"] == "ok" or by.get(t["q_idx"], {}).get("status") != "ok":
            by[t["q_idx"]] = t
    return [by[k] for k in sorted(by)]


def lang_score(t: dict) -> float | None:
    c = t.get("claude") or {}
    return avg([c.get(k) for k in ("grammar", "vocab", "content")]) if t["claude_status"] == "done" else None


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
            formula += ". Chưa có điểm Claude nên tạm chỉ tính phát âm."
    else:
        formula = "Điểm buổi = điểm tổng phát âm Azure trung bình các câu"
    score = round(0.5 * a["pron"] + 0.5 * lang, 1) if lang is not None and a["pron"] is not None else a["pron"]
    scored = sorted((t for t in ok if turn_score(t) is not None), key=turn_score)
    brief = lambda t: {"q_idx": t["q_idx"], "prompt": t["prompt"], "score": turn_score(t)}
    grammar = [f"{e.get('wrong')} → {e.get('right')}" for t in ok if t["claude_status"] == "done" for e in t["claude"].get("errors", [])]
    return {
        "score": score, "formula": formula, "avg": a, "n_items": len(sess["items"] or []), "n_done": len(ok),
        "best": brief(scored[-1]) if scored else None, "worst": brief(scored[0]) if len(scored) > 1 else None,
        "pron_errors": phoneme_errors(ok), "grammar_local": grammar[:3],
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


@handle
async def word_sentences(request: Request):
    words = [str(w).strip()[:40] for w in (await body_json(request)).get("words", []) if str(w).strip()][:20]
    if not words:
        raise az.FriendlyError("Chưa có từ nào.")
    try:
        return JSONResponse({"items": await cc.word_sentences(words)})
    except cc.ClaudeError as e:
        raise az.FriendlyError(f"Claude chưa viết được câu: {e}") from None


async def weak_words_api(request: Request):
    return JSONResponse(weak_words(ok_turns(), int(request.query_params.get("n") or 10)))


async def progress(_r):
    turns = ok_turns()
    by_sess = defaultdict(list)
    for t in turns:
        by_sess[t["session_id"]].append(t)
    series = [{"date": ts[0]["started"], "pron": avg(t["pron"] for t in ts), "fluency": avg(t["fluency"] for t in ts),
               "accuracy": avg(t["accuracy"] for t in ts)} for ts in by_sess.values()]
    series.sort(key=lambda x: x["date"])

    # Âm sai: so tỉ lệ (lần sai / 100 từ) nửa cũ với nửa mới của lịch sử để biết đang giảm hay tăng.
    half = len(turns) // 2
    parts = (turns[:half], turns[half:]) if half else ([], turns)
    rates = []
    for part in parts:
        n_words = sum(len((t["azure"] or {}).get("words", [])) for t in part) or 1
        rates.append({p["ipa"]: p["count"] * 100 / n_words for p in phoneme_errors(part, 999)})
    phonemes = [{**p, "old_rate": round(rates[0].get(p["ipa"], 0), 2) if half else None, "new_rate": round(rates[1].get(p["ipa"], 0), 2)}
                for p in phoneme_errors(turns, 15)]

    days = sorted({dt.date.fromisoformat(t["started"][:10]) for t in turns})
    today, streak = dt.date.today(), 0
    day = today if today in days else today - dt.timedelta(days=1)
    while day in days:
        streak, day = streak + 1, day - dt.timedelta(days=1)
    weeks = []
    for i in range(7, -1, -1):
        start = today - dt.timedelta(days=today.weekday() + 7 * i)
        n = sum(1 for ts in by_sess.values() if start <= dt.date.fromisoformat(ts[0]["started"][:10]) < start + dt.timedelta(days=7))
        weeks.append({"week": start.isoformat(), "sessions": n})
    return JSONResponse({"series": series, "phonemes": phonemes, "words": weak_words(turns, 15), "weeks": weeks,
                         "streak": streak, "days": len(days), "sessions": len(by_sess)})


async def recording(request: Request):
    t = db.one("SELECT wav FROM turns WHERE id=?", (int(request.path_params["id"]),))
    path = (ROOT / t["wav"]).resolve() if t and t["wav"] else None
    if not path or not path.is_file() or REC_ROOT.resolve() not in path.parents:
        return err("Không thấy file ghi âm.", 404)
    return FileResponse(path, media_type="audio/wav")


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
    Route("/api/progress", progress),
    Route("/api/weak-words", weak_words_api),
    Route("/api/word-sentences", word_sentences, methods=["POST"]),
    Route("/api/sessions/{id:int}", session_get),
    Route("/api/sessions/{id:int}/finish", session_finish, methods=["POST"]),
    Route("/api/turns/{id:int}", turn_get),
    Route("/api/turns/{id:int}/claude", turn_retry, methods=["POST"]),
    Route("/api/assess", assess, methods=["POST"]),
    Route("/api/questions", gen_questions, methods=["POST"]),
    Route("/api/followup", followup, methods=["POST"]),
    Route("/api/recording/{id:int}", recording),
]
app = Starlette(routes=routes)

if __name__ == "__main__":
    import threading
    import webbrowser

    threading.Timer(1.5, webbrowser.open, ["http://localhost:8765"]).start()
    uvicorn.run(app, host="127.0.0.1", port=8765, log_level="warning")
