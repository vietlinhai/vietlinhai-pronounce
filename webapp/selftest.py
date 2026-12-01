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

c = TestClient(webapp.app)
assert c.get("/").status_code == 200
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
print("usage:", c.get("/api/usage").json())
assert c.get("/api/sets").json(), "chưa nhập bộ câu hỏi từ cau-hoi-phong-van.md"
(webapp.ROOT / t["wav"]).unlink()  # dọn buổi test khỏi lịch sử
webapp.db.exec_("DELETE FROM sessions WHERE id=?", (sid,))
print("OK")
