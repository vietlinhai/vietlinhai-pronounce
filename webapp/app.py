"""Web app luyện nói tiếng Anh. Chạy: .venv\\Scripts\\python.exe webapp\\app.py  -> http://localhost:8765"""
from __future__ import annotations

import asyncio
import datetime as dt
import hashlib
import io
import wave
from pathlib import Path

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Route

import azure_core as az
import db

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
REC_ROOT = ROOT / "recordings"
TTS_CACHE = db.DATA / "tts-cache"
SPEEDS = {"1": "0%", "0.85": "-15%", "0.7": "-30%"}
MIN_WORDS = 5  # câu trả lời tự do ít hơn số từ này -> "quá ngắn", không gửi Claude

db.init()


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
    text = (request.query_params.get("text") or "").strip()[:1000]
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
    prompt = str(form.get("prompt") or "")[:1000]
    ref = str(form.get("reference_text") or "")[:1000]
    day = REC_ROOT / dt.date.today().isoformat()
    day.mkdir(parents=True, exist_ok=True)
    wav = day / f"web-{dt.datetime.now():%H%M%S}-s{sid}-q{q_idx}.wav"
    wav.write_bytes(data)

    res = await asyncio.to_thread(az.assess, wav, ref, lambda s: db.add_usage(stt_seconds=s))
    s = res["sentence"]
    short = not ref and len(res["recognized_text"].split()) < MIN_WORDS
    status = "too_short" if short else "ok"
    tid = db.exec_(
        "INSERT INTO turns(session_id, q_idx, prompt, reference_text, recognized_text, azure, pron, accuracy, fluency,"
        " prosody, completeness, status, claude_status, wav, created) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (sid, q_idx, prompt, ref or None, res["recognized_text"], db.js(res), s["pron_score"], s["accuracy"],
         s["fluency"], s["prosody"], s["completeness"], status, "none", str(wav.relative_to(ROOT)), db.now()),
    )
    return JSONResponse(db.one("SELECT * FROM turns WHERE id=?", (tid,)))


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
    Route("/api/sessions/{id:int}", session_get),
    Route("/api/turns/{id:int}", turn_get),
    Route("/api/assess", assess, methods=["POST"]),
    Route("/api/recording/{id:int}", recording),
]
app = Starlette(routes=routes)

if __name__ == "__main__":
    import threading
    import webbrowser

    threading.Timer(1.5, webbrowser.open, ["http://localhost:8765"]).start()
    uvicorn.run(app, host="127.0.0.1", port=8765, log_level="warning")
