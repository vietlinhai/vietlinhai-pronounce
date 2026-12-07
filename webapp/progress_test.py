"""Kiểm tra /api/progress/range (màn Tiến độ) bằng dữ liệu giả trên một DB tạm: không đụng data/pronounce.db, không gọi Azure hay Claude.
Chạy: .venv\\Scripts\\python.exe webapp\\progress_test.py"""
import datetime as dt
import re
import sys
import tempfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
import db  # noqa: E402

tmp = Path(tempfile.mkdtemp())
db.DATA, db.DB_PATH = tmp, tmp / "test.db"  # phải đổi trước khi import app (app gọi db.init lúc import)
import app as webapp  # noqa: E402
from starlette.testclient import TestClient  # noqa: E402

D = dt.date
LANG = {"grammar": 60, "vocab": 70, "content": 80}  # ngôn ngữ = 70


def sess(mode, topic, started):
    return db.exec_("INSERT INTO sessions(started, mode, topic, items) VALUES (?,?,?,'[]')", (started, mode, topic))


def turn(sid, created, pron, status="ok", claude=None):
    return db.exec_("INSERT INTO turns(session_id, q_idx, status, pron, accuracy, fluency, prosody, completeness, claude, claude_status, created)"
                    " VALUES (?,0,?,?,?,?,?,?,?,?,?)", (sid, status, pron, pron, 90, None if pron is None else pron - 20, 95,
                                                        db.js(claude) if claude else None, "done" if claude else "none", created))


# Tuần 49 (30/11 – 06/12) cắt ngang tháng 11 và 12.
s1 = sess("script", "Phỏng vấn Writer", "2026-11-30T21:00:00")
t1 = turn(s1, "2026-11-30T21:00:05", 80, claude=LANG)
turn(s1, "2026-11-30T21:05:00", 90)
turn(s1, "2026-11-30T21:06:00", 50, status="too_short")  # lượt hỏng: không tính
turn(s1, "2026-11-30T21:07:00", None)  # không có điểm: không tính
s2 = sess("shadow", None, "2026-12-02T10:00:00")  # ngày chỉ có Nhại giọng: không có điểm ngôn ngữ
turn(s2, "2026-12-02T10:00:10", 70)
turn(s2, "2026-12-02T10:01:00", 80)
s3 = sess("words", "work", "2026-12-01T23:59:00")  # buổi qua nửa đêm: mỗi ngày nhận phần lượt của mình
turn(s3, "2026-12-01T23:59:30", 60)
turn(s3, "2026-12-02T00:00:10", 60)
sess("free", "Trống", "2026-12-03T08:00:00")  # buổi không có lượt nói: không hiện
s0 = sess("free", "Tuần trước", "2026-11-25T20:00:00")
turn(s0, "2026-11-25T20:00:10", 50, claude={"grammar": 50, "vocab": 50, "content": 50})
pid = db.exec_("INSERT INTO grammar_patterns(pattern_key, pattern, category, created) VALUES ('k','S + V-ed','thì','2026-11-30T21:00:06')")
db.exec_("INSERT INTO grammar_mistakes(pattern_id, turn_id, session_id, original, corrected, created) VALUES (?,?,?,'a','b','2026-11-30T21:00:06')", (pid, t1, s1))
wid = db.exec_("INSERT INTO pron_words(word, created) VALUES ('cloud','2026-12-02T10:00:11')")
db.exec_("INSERT INTO pron_word_events(word_id, session_id, kind, created) VALUES (?,?,'error','2026-12-02T10:00:11')", (wid, s2))

R = lambda unit, day, today=D(2026, 12, 8): webapp.range_report(unit, day, today)

w = R("week", D(2026, 12, 3))
assert (w["date"], w["end"], w["label"], w["prev_date"]) == ("2026-11-30", "2026-12-07", "Tuần 49 · 30/11 – 06/12", "2026-11-23"), w["label"]
assert w["has_prev"] and w["has_next"] and len(w["units"]) == 7 and w["units"][0]["lab"] == "T2 · 30/11"
T = w["total"]
assert (T["n"], T["mix"], T["pa"], T["nn"], T["sessions"]) == (6, {"pv": 2, "doc": 2, "tu": 2}, 73.3, 70.0, 3), T
assert T["errs"] == [{"id": pid, "pattern": "S + V-ed", "n": 1}] and T["words"] == [{"id": wid, "word": "cloud", "n": 1}]
u0, u1, u2 = w["units"][:3]
assert (u0["n"], u0["pa"], u0["nn"], u0["first"], u0["last"], u0["n_errs"]) == (2, 85.0, 70.0, "21:00", "21:05", 1), u0
assert u0["rows"] == [{"id": s1, "mode": "script", "skill": "pv", "topic": "Phỏng vấn Writer", "time": "21:00", "n": 2, "pa": 85.0, "nn": 70.0}], u0["rows"]
assert (u1["n"], u1["mix"]) == (1, {"tu": 1}) and (u2["n"], u2["pa"], u2["nn"], u2["sessions"], u2["n_words"]) == (3, 70.0, None, 2, 1), u2
assert [x["n"] for x in w["units"][3:]] == [0, 0, 0, 0] and w["units"][3]["rows"] == [] and w["units"][3]["pa"] is None
assert w["kpi"] == {"days": 3, "span_days": 7, "streak": 3, "prev_n": 1, "prev_nn": 50.0, "weak": {"name": "Ngữ điệu", "v": 53.3}}, w["kpi"]
w2 = R("week", D(2026, 12, 3), today=D(2026, 12, 3))  # đang ở giữa tuần: ngày sau là chưa tới, chưa có tuần sau
assert not w2["has_next"] and [u["future"] for u in w2["units"]] == [False] * 4 + [True] * 3 and w2["units"][3]["today"]

m = R("month", D(2026, 12, 31))
assert (m["date"], m["label"], len(m["units"]), m["units"][0]["lab"]) == ("2026-12-01", "Tháng 12 / 2026", 31, "1")
assert m["total"]["n"] == 4 and m["kpi"]["prev_n"] == 3 and m["kpi"]["days"] == 2 and m["total"]["n_errs"] == 0, m["total"]

q = R("quarter", D(2026, 12, 3))
assert (q["date"], q["end"], q["label"], len(q["units"])) == ("2026-10-01", "2027-01-01", "Quý 4 / 2026", 14), q["label"]
assert (q["units"][0]["start"], q["units"][0]["end"], q["units"][0]["lab"]) == ("2026-10-01", "2026-10-05", "T40")
assert q["units"][-1]["start"] == "2026-12-28" and q["units"][-1]["end"] == "2027-01-01"
qw = next(u for u in q["units"] if u["start"] == "2026-11-30")
assert (qw["title"], qw["n"], qw["days"], qw["big"]) == ("Tuần 49 · 30/11 – 06/12", 6, 3, 49), qw["title"]
assert [(x["date"], x["skill"], x["n"], len(x["sessions"])) for x in qw["rows"]] == [("2026-11-30", "pv", 2, 1), ("2026-12-01", "tu", 1, 1), ("2026-12-02", "doc", 3, 2)], qw["rows"]
assert q["kpi"]["prev_n"] == 0 and q["total"]["n"] == 7

y = R("year", D(2026, 6, 1))
assert (y["label"], len(y["units"]), y["units"][10]["n"], y["units"][11]["n"], y["units"][11]["title"]) == ("Năm 2026", 12, 3, 4, "Tháng 12 · 01/12 – 31/12")
assert not y["has_prev"] and y["kpi"]["days"] == 4

e = R("week", D(2026, 11, 10))  # kỳ trống, trước mọi dữ liệu
assert (e["total"]["n"], e["total"]["pa"], e["total"]["nn"], e["total"]["mix"], e["kpi"]["days"], e["kpi"]["weak"]) == (0, None, None, {}, 0, None)
assert not e["has_prev"] and all(not u["n"] and not u["rows"] for u in e["units"])

c = TestClient(webapp.app)
r = c.get("/api/progress/range?unit=quarter&date=2026-12-03")
assert r.status_code == 200 and r.json()["label"] == "Quý 4 / 2026"
assert c.get("/api/progress/range?unit=day").status_code == 400
assert c.get("/static/vendor/echarts.min.js").status_code == 200 and c.get("/static/charts.js").status_code == 200
assert c.get("/static/fonts/be-vietnam-pro-vietnamese-400-normal.woff2").status_code == 200
assert c.get("/static/fonts/OFL-be-vietnam-pro.txt").status_code == 404 and c.get("/static/../app.py").status_code == 404

# Mọi chế độ trong MODES của app.js đều thuộc một nhóm kỹ năng của biểu đồ.
js = (webapp.HERE / "static" / "app.js").read_text(encoding="utf-8")
modes = re.findall(r"^  (\w+): \{ name:", js[js.index("const MODES = {"):js.index("const NAV")], re.M)
assert len(modes) >= 8 and set(modes) <= set(webapp.SKILL_OF) and set(webapp.SKILL_OF.values()) == set(webapp.SKILLS), modes
print("OK")
