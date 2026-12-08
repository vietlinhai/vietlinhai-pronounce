"""Tự kiểm tra backend không cần mic: Azure TTS đọc một câu ra WAV 16 kHz rồi gửi vào /api/assess.
Chạy: .venv\\Scripts\\python.exe webapp\\selftest.py   (tốn vài giây hạn mức Azure)"""
import sys

from starlette.testclient import TestClient

import app as webapp
import azure_core as az

sys.stdout.reconfigure(encoding="utf-8")
SENT = "I have five years of experience writing content for technology startups."

W = lambda w, e="None": {"word": w, "accuracy": 90, "error_type": e, "bad_phonemes": []}
ws, comp = az.align_miscue("Thanks for having me, Renat.", [W("thanks"), W("for"), W("having"), W("me"), W("today")])
assert [(w["word"], w["error_type"]) for w in ws][-2:] == [("today", "Insertion"), ("renat", "Omission")] and comp == 80.0, ws

pf = az.prosody_feedback([{**W("hi"), "prosody": ["Monotone"]}, {**W("there"), "prosody": ["Monotone", "UnexpectedBreak"], "pause": 1.2}],
                         [(0, 30_000_000), (30_000_000, 60_000_000)])  # 2 từ trong 6 giây
assert pf["monotone"] and pf["unexpected_break"] == ["there"] and pf["long_pauses"] == ["there"] and pf["wpm"] == 20, pf

# Luyện từ, chấm tách: cắt wav đúng mốc có đệm 0,15 giây, kẹp trong đầu/cuối file; giữ 16 kHz mono.
import struct, tempfile, wave
from pathlib import Path
with tempfile.TemporaryDirectory() as _d:
    _src, _dst = Path(_d) / "src.wav", Path(_d) / "dst.wav"
    with wave.open(str(_src), "wb") as _w:  # 2 giây, mẫu thứ i có giá trị i % 30000 để soát đúng chỗ cắt
        _w.setnchannels(1); _w.setsampwidth(2); _w.setframerate(16000)
        _w.writeframes(b"".join(struct.pack("<h", i % 30000) for i in range(32000)))
    def _cut(off, dur):
        az.cut_wav(_src, _dst, off - webapp.WB_PAD, off + dur + webapp.WB_PAD)
        with wave.open(str(_dst), "rb") as _r:
            assert (_r.getframerate(), _r.getnchannels(), _r.getsampwidth()) == (16000, 1, 2)
            fr = _r.readframes(_r.getnframes())
        return struct.unpack("<h", fr[:2])[0], len(fr) // 2
    assert _cut(1.0, 0.5) == (13600, 12800), _cut(1.0, 0.5)    # 0,85 -> 1,65 giây
    assert _cut(0.05, 0.3) == (0, 8000), _cut(0.05, 0.3)       # đầu file: không âm
    assert _cut(1.8, 0.5) == (26400, 5600), _cut(1.8, 0.5)  # 1,65 giây -> cuối file (2 giây), không vượt
# Luật đạt bước 2: trong câu >= 85; hoặc flat VÀ tách >= 85. Không flat thì điểm tách không tính.
assert webapp.wb_pass(85, False, None) == "sent"
assert webapp.wb_pass(57, True, 92) == "clip"
assert webapp.wb_pass(57, True, 70) is None
assert webapp.wb_pass(57, False, 92) is None
assert webapp.wb_flat([{"score": 57}, {"score": 57}, {"score": 57}]) and not webapp.wb_flat([{"score": 57}, {"score": 90}])
# Dữ liệu cũ không có offset: bỏ chấm tách, không lỗi, không gọi Azure.
assert webapp.wb_clip({"id": 1, "wav": "x.wav"}, {"word": "curious", "accuracy": 50}, "curious") is None
assert webapp.wb_clip({"id": 1, "wav": "x.wav"}, {"word": "curious", "accuracy": 50, "offset": None, "duration": None}, "curious") is None

# Nói lại một câu: tổng buổi lấy lần điểm cao nhất, không phải lần cuối.
T = lambda i, q, pron, st="ok": {"id": i, "q_idx": q, "pron": pron, "status": st, "claude_status": "none"}
assert [t["id"] for t in webapp.final_turns([T(1, 0, 70), T(2, 0, 90), T(3, 0, 60), T(4, 1, None, "too_short"), T(5, 1, 50)])] == [2, 5]
assert [t["id"] for t in webapp.final_turns([T(1, 0, 70), T(2, 0, None, "too_short")])] == [1]

# Lịch ôn: đạt giãn 1, 3, 7, 14 ngày, đạt 4 ngày khác nhau là Thuộc; đạt lại cùng ngày không tính; sai về 1 ngày.
import datetime as dt
P = {"streak": 0, "status": "new", "due": None, "last_pass_day": None}
for k, gap in enumerate((1, 3, 7, 14)):
    day = dt.date(2026, 1, 1) + dt.timedelta(days=10 * k)
    P = webapp.srs_next(P, True, day)
    assert P["streak"] == k + 1 and P["due"] == (day + dt.timedelta(days=gap)).isoformat(), P
assert P["status"] == "known" and webapp.srs_next(P, True, day) == P
assert webapp.srs_next(P, False, day) == {"streak": 0, "status": "learning", "due": (day + dt.timedelta(days=1)).isoformat(), "last_pass_day": P["last_pass_day"]}


def grammar_check(c, sid, wav_turn):
    """Ghi lỗi vào sổ: cùng pattern_key thì gộp; chấm lại một lượt không nhân đôi; Thuộc mà sai lại thì về Đang học."""
    M = lambda key, orig: {"original": orig, "corrected": "x", "pattern": "S + test", "pattern_key": key, "category": "khác",
                           "explanation_vi": "", "examples": [], "severity": "nhẹ"}
    t = webapp.db.one("SELECT t.*, s.mode, s.settings FROM turns t JOIN sessions s ON s.id=t.session_id WHERE t.id=?", (wav_turn,))
    webapp.record_mistakes(t, [M("selftest-a", "one"), M("selftest-b", "two")])
    webapp.record_mistakes(t, [M("selftest-a", "one again")])  # chấm lại: thay lỗi cũ, selftest-b biến mất
    rows = {p["pattern_key"]: p for p in c.get("/api/grammar").json()["patterns"] if p["pattern_key"].startswith("selftest-")}
    assert set(rows) == {"selftest-a"} and rows["selftest-a"]["n_mistakes"] == 1 and rows["selftest-a"]["mistakes"][0]["topic"] == "Phỏng vấn", rows
    pid = rows["selftest-a"]["id"]
    webapp.db.exec_("UPDATE grammar_patterns SET status='known', streak=4, due='2099-01-01' WHERE id=?", (pid,))
    webapp.record_mistakes(t, [M("selftest-a", "one")])
    p = webapp.db.one("SELECT * FROM grammar_patterns WHERE id=?", (pid,))
    assert p["status"] == "learning" and p["streak"] == 0 and p["due"] == dt.date.today().isoformat(), p
    assert c.get("/api/home").json()["grammar_due"] >= 1
    webapp.db.exec_("DELETE FROM grammar_patterns WHERE pattern_key LIKE 'selftest-%'")


# Sổ từ: đạt 3 lượt cùng một ngày chưa phải Đã đúng, cần thêm ngày khác; một lượt chưa đạt là về 0.
d1, d2 = dt.date(2026, 3, 1), dt.date(2026, 3, 2)
Wp = {"streak": 0, "streak_day": None, "status": "learning", "last_pass_day": None}
for _ in range(3):
    Wp = webapp.wb_next(Wp, True, d1)
assert Wp["streak"] == 3 and Wp["status"] == "near", Wp
assert webapp.wb_next(Wp, True, d2)["status"] == "mastered"
assert webapp.wb_next(webapp.wb_next(Wp, True, d2), False, d2) == {"streak": 0, "streak_day": None, "status": "learning", "last_pass_day": "2026-03-02"}
Wp = {"streak": 0, "streak_day": None, "status": "learning", "last_pass_day": None}
for d in (d1, d2, dt.date(2026, 3, 3)):
    Wp = webapp.wb_next(Wp, True, d)
assert Wp["status"] == "mastered", Wp
assert webapp.is_name("Thanks for having me, Renat.", "renat") and not webapp.is_name("Renat is here.", "renat")


def wordbook_check(c, sid):
    """Ghi từ sai tự động (bỏ từ ngắn, âm đệm, tên riêng, từ bỏ sót), mở lại từ Đã đúng; rồi luyện một từ thật bằng WAV Azure TTS."""
    X = lambda w, acc, e="None", bad=(): {"word": w, "accuracy": acc, "error_type": e, "bad_phonemes": list(bad)}
    t = {"id": None, "session_id": sid, "created": webapp.db.now(), "reference_text": None,
         "recognized_text": "Um I think the selftestword is great, Selftestname said. Selftestskip.",
         "azure": {"words": [X("um", 10), X("the", 20), X("selftestword", 50, bad=[{"ipa": "d", "score": 20, "final": True}]),
                             X("selftestname", 30), X("selftestskip", 10, "Omission"), X("great", 95)]}}
    assert webapp.record_word_errors(t) == 1
    w = webapp.db.one("SELECT * FROM pron_words WHERE word='selftestword'")
    assert w and not webapp.db.one("SELECT 1 FROM pron_words WHERE word IN ('selftestname','selftestskip','um','the','great')")
    webapp.db.exec_("UPDATE pron_words SET status='mastered', streak=4 WHERE id=?", (w["id"],))
    assert webapp.record_word_errors(t) == 0
    w = webapp.db.one("SELECT * FROM pron_words WHERE id=?", (w["id"],))
    assert w["status"] == "learning" and w["streak"] == 0, w
    row = next(x for x in c.get("/api/wordbook").json()["words"] if x["word"] == "selftestword")
    assert row["n_errors"] == 2 and row["phonemes"] == [{"ipa": "d", "final": True, "count": 2}] and row["said"][0]["text"] == "Um I think the selftestword is great, Selftestname said.", row
    webapp.db.exec_("DELETE FROM pron_words WHERE word='selftestword'")

    # luyện một từ: từ đơn đạt rồi đọc trong câu đạt -> 1 lượt; đọc lại câu không tính thêm
    WORD, SENTW = "thoroughfare", "The main thoroughfare was busy this morning."
    assert not webapp.db.one("SELECT 1 FROM pron_words WHERE word=?", (WORD,)), "sổ thật đã có từ test, đổi từ khác"
    wid = webapp.db.exec_("INSERT INTO pron_words(word, ipa, sentence, created) VALUES (?,?,?,?)", (WORD, "/ˈθɝoʊˌfɛr/", SENTW, webapp.db.now()))
    try:
        ps = c.post("/api/wordbook/practice", json={"word_ids": [wid]}).json()["id"]
        sess = c.get(f"/api/sessions/{ps}").json()
        assert sess["items"] == [WORD, SENTW] and sess["settings"]["wb"][1]["kind"] == "sent", sess
        say = lambda q, text: c.post("/api/assess", data={"session_id": ps, "q_idx": q, "prompt": text},
                                     files={"audio": ("t.wav", az.synthesize_wav16k(text), "audio/wav")}).json()
        t1 = say(0, WORD)
        r1 = t1["claude"]
        print("từ đơn:", r1["score"], " ".join(f"/{p['ipa']}/{p['score']:.0f}" for p in r1["phonemes"]))
        assert r1["wb"] == "word" and r1["passed"] and r1["phonemes"] and t1["claude_status"] == "done", t1
        r2 = say(1, SENTW)["claude"]
        assert r2["passed"] and r2["srs"]["streak"] == 1 and r2["srs"]["status"] == "near", r2
        assert "srs" not in say(1, SENTW)["claude"]
        row = next(x for x in c.get("/api/wordbook").json()["words"] if x["word"] == WORD)
        assert row["status"] == "near" and row["n_practice"] == 3 and not row["due"] and row["best_recent"] >= 85, row
        h = c.get("/api/home").json()
        assert WORD not in [w["word"] for w in h["words_due"]] and h["words_done"] >= 1, h
        for t in c.get(f"/api/sessions/{ps}").json()["turns"]:
            (webapp.ROOT / t["wav"]).unlink()
        webapp.db.exec_("DELETE FROM pron_word_events WHERE session_id=?", (ps,))  # id buổi bị dùng lại sau khi xoá
        webapp.db.exec_("DELETE FROM sessions WHERE id=?", (ps,))
        # bấm một thẻ: buổi bắt đầu từ từ đó, nối thêm từ cần luyện khác; đọc câu trước: đạt thì tính luôn, chưa đạt thì chưa tính
        ps = c.post("/api/wordbook/practice", json={"word_ids": [wid], "count": 3}).json()["id"]
        wb = c.get(f"/api/sessions/{ps}").json()["settings"]["wb"]
        assert wb[0]["word_id"] == wid and len(wb) <= 6 and len({x["word_id"] for x in wb}) == len(wb) // 2, wb
        fake = lambda acc: {"id": None, "session_id": ps, "q_idx": 1, "created": webapp.db.now(),
                            "azure": {"words": [{"word": WORD, "accuracy": acc, "error_type": "None"}]}}
        r = webapp.wb_practice(fake(50), wb[1])
        assert r["need_word"] and "srs" not in r, r
        r = webapp.wb_practice(fake(95), wb[1])
        assert not r["need_word"] and r["srs"]["streak"] == 2, r
        webapp.db.exec_("DELETE FROM pron_word_events WHERE session_id=?", (ps,))
        webapp.db.exec_("DELETE FROM sessions WHERE id=?", (ps,))
    finally:
        webapp.db.exec_("DELETE FROM pron_words WHERE id=?", (wid,))

    # đọc sai: TTS đọc "sink" nhưng câu mẫu là "think" -> âm đầu điểm thấp; Azure có trả âm nghe ra thì in ra
    tmp = webapp.ROOT / "data" / "selftest-sink.wav"
    tmp.write_bytes(az.synthesize_wav16k("sink"))
    try:
        w = az.assess(tmp, "think")["words"][0]
    finally:
        tmp.unlink()
    print("think đọc thành sink:", w["accuracy"], [(p["ipa"], p["score"], p.get("heard")) for p in w["phonemes"]])
    assert w["phonemes"] and w["phonemes"][0]["score"] < 60, w
    r = c.get("/api/tts", params={"text": "in", "ipa": "ˈɪn", "speed": "0.7"})
    assert r.status_code == 200 and r.headers["content-type"] == "audio/mpeg", r.text[:200]


# Nghe chép chính tả: so từng từ, bỏ hoa thường và dấu câu; gõ sai, thiếu, thừa đều trừ điểm.
_d = webapp.dict_check("I've been working here for three years.", "ive been work here for three year extra")
assert [(x["w"], x["t"]) for x in _d["words"]] == [("I've", "wrong"), ("been", "ok"), ("working", "wrong"), ("here", "ok"), ("for", "ok"),
                                                   ("three", "ok"), ("years.", "wrong"), ("extra", "extra")] and _d["score"] == 50.0, _d
assert webapp.dict_check("Thanks a lot.", "thanks lot")["words"][1] == {"w": "a", "t": "miss"}


def drop_test_session(sid, since):
    """Xoá buổi thử, file ghi âm và các từ nó lỡ ghi vào Sổ từ phát âm (sự kiện từ không xoá theo buổi)."""
    for t in webapp.db.q("SELECT wav FROM turns WHERE session_id=? AND wav IS NOT NULL", (sid,)):
        (webapp.ROOT / t["wav"]).unlink(missing_ok=True)
    webapp.db.exec_("DELETE FROM pron_word_events WHERE session_id=?", (sid,))
    webapp.db.exec_("DELETE FROM pron_words WHERE created>=? AND id NOT IN (SELECT word_id FROM pron_word_events)", (since,))
    webapp.db.exec_("DELETE FROM sessions WHERE id=?", (sid,))


def listen_read_check(c):
    """Bài Nghe: lưu câu chép thành lượt, mỗi câu chép một lần, điểm câu = trung bình chép và nói lại. Bài Đọc to: có tốc độ đọc."""
    since = webapp.db.now()
    sid = c.post("/api/sessions", json={"mode": "listen", "items": [SENT, "Second sentence."]}).json()["id"]
    try:
        d = c.post("/api/dictation", json={"session_id": sid, "q_idx": 0, "typed": SENT.lower()}).json()
        assert d["status"] == "dict" and d["claude"]["score"] == 100, d
        assert "error" in c.post("/api/dictation", json={"session_id": sid, "q_idx": 0, "typed": "x"}).json()
        t = c.post("/api/assess", data={"session_id": sid, "q_idx": 0, "prompt": SENT, "reference_text": SENT},
                   files={"audio": ("t.wav", az.synthesize_wav16k(SENT), "audio/wav")}).json()
        rep = c.post(f"/api/sessions/{sid}/finish").json()["report"]
        assert rep["n_done"] == 1 and rep["avg"]["dict"] == 100 and rep["score"] == round((100 + t["pron"]) / 2, 1), rep
    finally:
        drop_test_session(sid, since)
    sid = c.post("/api/sessions", json={"mode": "read", "items": [SENT]}).json()["id"]
    try:
        t = c.post("/api/assess", data={"session_id": sid, "q_idx": 0, "prompt": SENT, "reference_text": SENT},
                   files={"audio": ("t.wav", az.synthesize_wav16k(SENT), "audio/wav")}).json()
        rep = c.post(f"/api/sessions/{sid}/finish").json()["report"]
        print("đọc to:", rep["score"], rep["wpm"], "từ/phút")
        assert rep["n_done"] == 1 and rep["wpm"] and "wb_words" in rep, rep
    finally:
        drop_test_session(sid, since)

# Nạp lượt cũ vào sổ: lượt chấm theo schema cũ (errors/corrected) được phân tích lại (Claude giả lập, không gọi thật),
# lỗi ghi đúng ngày giờ và chủ đề gốc, điểm cũ giữ nguyên, chạy lại không nhân đôi, tổng kết buổi có link tới thẻ.
import asyncio
_bs = webapp.db.exec_("INSERT INTO sessions(started, mode, settings, items) VALUES (?,?,?,?)",
                      ("2026-01-05T09:00:00", "free", webapp.db.js({"topic": "ai"}), webapp.db.js(["Q?"])))
_bt = webapp.db.exec_("INSERT INTO turns(session_id, q_idx, prompt, recognized_text, azure, status, claude, claude_status, created) VALUES (?,?,?,?,?,?,?,?,?)",
                      (_bs, 0, "Q?", "I has it", webapp.db.js({"words": []}), "ok", webapp.db.js(
                          {"grammar": 50, "vocab": 60, "content": 70, "errors": [{"wrong": "I has", "right": "I have", "note": ""}], "corrected": "I have it."}),
                       "done", "2026-01-05T09:01:00"))
_real_eval = webapp.cc.eval_turn


async def _fake_eval(question, answer, bad, known, *_):
    return {"mistakes": [{"original": "I has", "corrected": "I have", "pattern": "I + have", "pattern_key": "selftest-bf", "category": "khác",
                          "explanation_vi": "", "examples": [], "severity": "vừa"}]}


webapp.cc.eval_turn = _fake_eval
try:
    assert _bt in [r["id"] for r in webapp.db.q(webapp.BACKFILL_SQL)]
    for _ in range(2):
        asyncio.run(webapp.backfill_turn(_bt))
    _ms = webapp.db.q("SELECT m.created, m.topic, p.created AS pc FROM grammar_mistakes m JOIN grammar_patterns p ON p.id=m.pattern_id"
                      " WHERE p.pattern_key='selftest-bf'")
    assert _ms == [{"created": "2026-01-05T09:01:00", "topic": "AI và công nghệ", "pc": "2026-01-05T09:01:00"}], _ms
    _c = webapp.db.one("SELECT claude FROM turns WHERE id=?", (_bt,))["claude"]
    assert _c["grammar"] == 50 and _c["errors"] and _c["n_saved"] == 1, _c
    assert _bt not in [r["id"] for r in webapp.db.q(webapp.BACKFILL_SQL)]
    _top = webapp.session_full(_bs)["grammar_top"]
    assert _top[0]["pattern"] == "I + have" and _top[0]["original"] == "I has" and _top[0]["n"] == 1, _top
finally:
    webapp.cc.eval_turn = _real_eval
    webapp.db.exec_("DELETE FROM sessions WHERE id=?", (_bs,))
    webapp.db.exec_("DELETE FROM grammar_patterns WHERE pattern_key='selftest-bf'")

# Tiến độ: chuỗi dài nhất, ranh giới tuần/tháng, đếm lượt vừa lên Thuộc đúng một lần.
assert webapp.longest_streak(["2026-01-01", "2026-01-02", "2026-01-04", "2026-01-05", "2026-01-06"]) == 3
assert webapp.period("week", dt.date(2026, 12, 6)) == (dt.date(2026, 11, 30), dt.date(2026, 12, 7), dt.date(2026, 11, 23))
assert webapp.period("month", dt.date(2026, 12, 31)) == (dt.date(2026, 12, 1), dt.date(2027, 1, 1), dt.date(2026, 11, 1))
_rs = webapp.db.exec_("INSERT INTO sessions(started, mode, settings, items) VALUES (?,?,?,?)", ("2026-01-01T09:00:00", "review",
                      webapp.db.js({"review": [{"pattern_id": -7, "pattern": "selftest"}]}), "[]"))
try:
    for i, st in enumerate(("learning", "known", "known")):
        webapp.db.exec_("INSERT INTO turns(session_id, q_idx, status, claude, claude_status, created) VALUES (?,0,'ok',?,'done',?)",
                        (_rs, webapp.db.js({"passed": True, "srs": {"status": st}}), f"2026-01-0{i + 1}T09:00:00"))
    ev = [e for e in webapp.srs_events() if e["id"] == -7]
    assert [e["became"] for e in ev] == [False, True, False] and ev[1]["day"] == "2026-01-02", ev
finally:
    webapp.db.exec_("DELETE FROM sessions WHERE id=?", (_rs,))

c = TestClient(webapp.app)
for _p in ("/api/progress/range?unit=week&date=2026-01-01", "/api/progress/range?unit=year", "/api/grammar/backfill"):  # chi tiết: progress_test.py
    assert c.get(_p).status_code == 200, _p
assert c.get("/").status_code == 200
assert c.get("/static/app.js").status_code == 200 and c.get("/static/app.css").status_code == 200
assert c.get("/static/../app.py").status_code == 404 and c.get("/static/x.js").status_code == 404
h = c.get("/api/home").json()
assert {"streak", "minutes_today", "turns_today", "weak_words", "words_due", "last"} <= h.keys(), h
sid = c.post("/api/sessions", json={"mode": "script", "items": ["Tell me about yourself."]}).json()["id"]
wav = az.synthesize_wav16k(SENT)
r = c.post("/api/assess", data={"session_id": sid, "q_idx": 0, "prompt": "Tell me about yourself."},
           files={"audio": ("t.wav", wav, "audio/wav")})
t = r.json()
assert r.status_code == 200, t
print("recognized:", t["recognized_text"])
print("pron/acc/flu/pros:", t["pron"], t["accuracy"], t["fluency"], t["prosody"], "status:", t["status"])
assert "experience" in t["recognized_text"].lower() and t["pron"] is not None
assert c.get(f"/api/recording/{t['id']}").status_code == 200
grammar_check(c, sid, t["id"])
wordbook_check(c, sid)
listen_read_check(c)
assert c.get("/api/home").json()["minutes_today"] >= h["minutes_today"]
rep = c.post(f"/api/sessions/{sid}/finish").json()["report"]
assert rep["n_done"] == 1 and rep["score"] is not None, rep
print("usage:", c.get("/api/usage").json())
assert c.get("/api/sets").json(), "chưa nhập bộ câu hỏi từ cau-hoi-phong-van.md"
(webapp.ROOT / t["wav"]).unlink()  # dọn buổi test khỏi lịch sử
webapp.db.exec_("DELETE FROM sessions WHERE id=?", (sid,))
print("OK")
