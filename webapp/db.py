"""SQLite lưu bộ câu hỏi, buổi luyện, từng lượt, hạn mức Azure. File: data/pronounce.db"""
from __future__ import annotations

import datetime as dt
import json
import re
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
DB_PATH = DATA / "pronounce.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS question_sets (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, questions TEXT NOT NULL, updated TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sessions (
  id INTEGER PRIMARY KEY, started TEXT NOT NULL, mode TEXT NOT NULL, topic TEXT,
  settings TEXT, items TEXT, report TEXT, finished TEXT);
CREATE TABLE IF NOT EXISTS turns (
  id INTEGER PRIMARY KEY, session_id INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
  q_idx INTEGER NOT NULL, prompt TEXT, reference_text TEXT, recognized_text TEXT, azure TEXT,
  pron REAL, accuracy REAL, fluency REAL, prosody REAL, completeness REAL,
  status TEXT NOT NULL, claude TEXT, claude_status TEXT NOT NULL, wav TEXT, created TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS turns_session ON turns(session_id);
CREATE TABLE IF NOT EXISTS usage (month TEXT PRIMARY KEY, stt_seconds REAL NOT NULL DEFAULT 0, tts_chars INTEGER NOT NULL DEFAULT 0);
-- Sổ cấu trúc câu: một dòng mỗi cấu trúc (gộp theo pattern_key) + từng lần mắc. status: new | learning | known
CREATE TABLE IF NOT EXISTS grammar_patterns (
  id INTEGER PRIMARY KEY, pattern_key TEXT NOT NULL UNIQUE, pattern TEXT NOT NULL, category TEXT NOT NULL,
  explanation_vi TEXT, examples TEXT, severity TEXT, n_mistakes INTEGER NOT NULL DEFAULT 0, last_mistake TEXT,
  status TEXT NOT NULL DEFAULT 'new', streak INTEGER NOT NULL DEFAULT 0, last_pass_day TEXT, n_reviews INTEGER NOT NULL DEFAULT 0,
  due TEXT, created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS grammar_mistakes (
  id INTEGER PRIMARY KEY, pattern_id INTEGER NOT NULL REFERENCES grammar_patterns(id) ON DELETE CASCADE,
  turn_id INTEGER REFERENCES turns(id) ON DELETE SET NULL, session_id INTEGER, original TEXT NOT NULL, corrected TEXT NOT NULL,
  severity TEXT, prompt TEXT, topic TEXT, created TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS gm_pattern ON grammar_mistakes(pattern_id);
CREATE INDEX IF NOT EXISTS gm_turn ON grammar_mistakes(turn_id);
-- Sổ từ phát âm: một dòng mỗi từ (viết thường) + từng sự kiện (kind: error = nói sai khi luyện, word/sent = luyện từ đơn/trong câu).
-- status: learning (Cần luyện) | near (Gần đạt) | mastered (Đã đúng) | ignored (Claude bảo không phải từ thật, không ghi nữa)
CREATE TABLE IF NOT EXISTS pron_words (
  id INTEGER PRIMARY KEY, word TEXT NOT NULL UNIQUE, ipa TEXT, syllables TEXT, meaning_vi TEXT, tip_vi TEXT, sentence TEXT,
  info_tries INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'learning', streak INTEGER NOT NULL DEFAULT 0,
  streak_day TEXT, last_pass_day TEXT, created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS pron_word_events (
  id INTEGER PRIMARY KEY, word_id INTEGER NOT NULL REFERENCES pron_words(id) ON DELETE CASCADE,
  turn_id INTEGER REFERENCES turns(id) ON DELETE SET NULL, session_id INTEGER, kind TEXT NOT NULL, score REAL,
  phonemes TEXT, text TEXT, created TEXT NOT NULL, clip_score REAL);
CREATE INDEX IF NOT EXISTS pwe_word ON pron_word_events(word_id);
-- Nhận xét tuần của Claude (màn Tiến độ), khoá là ngày thứ Hai đầu tuần; tạo khi bấm nút, lưu để không gọi lại
CREATE TABLE IF NOT EXISTS week_notes (week TEXT PRIMARY KEY, text TEXT NOT NULL, created TEXT NOT NULL);
"""


def now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


def connect() -> sqlite3.Connection:
    con = sqlite3.connect(DB_PATH, timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    return con


def parse_md_questions(text: str) -> list[str]:
    """Chỉ lấy các dòng đánh số '1.' ... trong file markdown."""
    return [m.group(1).strip() for m in re.finditer(r"^\s*\d+\.\s+(.+)$", text, re.M)]


def init() -> None:
    DATA.mkdir(exist_ok=True)
    with connect() as con:
        con.executescript(SCHEMA)
        if "clip_score" not in {r[1] for r in con.execute("PRAGMA table_info(pron_word_events)")}:  # DB cũ: thêm cột điểm chấm tách
            con.execute("ALTER TABLE pron_word_events ADD COLUMN clip_score REAL")
        if con.execute("SELECT COUNT(*) FROM question_sets").fetchone()[0] == 0:
            md = ROOT / "cau-hoi-phong-van.md"
            qs = parse_md_questions(md.read_text(encoding="utf-8")) if md.exists() else []
            if qs:
                con.execute(
                    "INSERT INTO question_sets(name, questions, updated) VALUES (?,?,?)",
                    ("Phỏng vấn Writer (Represent Studio)", json.dumps(qs, ensure_ascii=False), now()),
                )


def row(r: sqlite3.Row | None) -> dict | None:
    """Row -> dict, tự giải JSON các cột lưu dạng JSON."""
    if r is None:
        return None
    d = dict(r)
    for k in ("questions", "settings", "items", "report", "azure", "claude", "examples", "syllables", "phonemes"):
        if d.get(k):
            d[k] = json.loads(d[k])
    return d


def q(sql: str, args=()) -> list[dict]:
    with connect() as con:
        return [row(r) for r in con.execute(sql, args).fetchall()]


def one(sql: str, args=()) -> dict | None:
    with connect() as con:
        return row(con.execute(sql, args).fetchone())


def exec_(sql: str, args=()) -> int:
    with connect() as con:
        return con.execute(sql, args).lastrowid


def js(v) -> str:
    return json.dumps(v, ensure_ascii=False)


# ---------------------------------------------------------------- hạn mức tháng
def _month() -> str:
    return dt.date.today().strftime("%Y-%m")


def add_usage(stt_seconds: float = 0, tts_chars: int = 0) -> None:
    exec_(
        "INSERT INTO usage(month, stt_seconds, tts_chars) VALUES (?,?,?) "
        "ON CONFLICT(month) DO UPDATE SET stt_seconds=stt_seconds+excluded.stt_seconds, tts_chars=tts_chars+excluded.tts_chars",
        (_month(), stt_seconds, tts_chars),
    )


def get_usage() -> dict:
    r = one("SELECT * FROM usage WHERE month=?", (_month(),)) or {"stt_seconds": 0, "tts_chars": 0}
    return {"month": _month(), "stt_seconds": r["stt_seconds"], "tts_chars": r["tts_chars"],
            "stt_limit": 5 * 3600, "tts_limit": 500_000}
