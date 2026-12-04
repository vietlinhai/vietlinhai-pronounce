"""Kiểm tra chấm ngữ pháp mới bằng Claude thật + Azure thật (tốn vài chục lệnh claude -p và khoảng 20 giây hạn mức Azure).
Chạy: .venv\\Scripts\\python.exe webapp\\grammar_test.py   -> in bảng kết quả, thoát mã 1 nếu có bài fail. Mỗi bài chạy 3 lần."""
import asyncio
import re
import sys
import time

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, __file__.rsplit("\\", 1)[0] if "\\" in __file__ else ".")
import app as webapp  # noqa: E402
import azure_core as az  # noqa: E402
import claude_cli as cc  # noqa: E402

RUNS, SPREAD = 3, 8
Q = "Tell me about yourself and your work."
rows, fails = [], []
since = webapp.db.now()


def drop_session(sid):
    """Xoá buổi thử cùng lỗi nó ghi vào Sổ cấu trúc (grammar_mistakes không tự xoá theo buổi) và file ghi âm; đếm lại số lần mắc."""
    db = webapp.db
    for t in db.q("SELECT wav FROM turns WHERE session_id=? AND wav IS NOT NULL", (sid,)):
        (webapp.ROOT / t["wav"]).unlink(missing_ok=True)
    pids = [r["pattern_id"] for r in db.q("SELECT DISTINCT pattern_id FROM grammar_mistakes WHERE session_id=?", (sid,))]
    db.exec_("DELETE FROM grammar_mistakes WHERE session_id=?", (sid,))
    for pid in pids:
        db.exec_("UPDATE grammar_patterns SET n_mistakes=(SELECT COUNT(*) FROM grammar_mistakes WHERE pattern_id=?),"
                 " last_mistake=(SELECT MAX(created) FROM grammar_mistakes WHERE pattern_id=?) WHERE id=?", (pid, pid, pid))
    db.exec_("DELETE FROM pron_word_events WHERE session_id=?", (sid,))
    db.exec_("DELETE FROM sessions WHERE id=?", (sid,))


def spread(xs):
    return max(xs) - min(xs)


def record(name, results, ok_fn, expect):
    """results: 3 dict kết quả eval; ok_fn(r) -> bool cho từng lần."""
    g = [r["grammar"] for r in results]
    ok = all(ok_fn(r) for r in results) and all(spread([r[k] for r in results]) <= SPREAD for k in ("grammar", "vocab", "content"))
    rows.append((name, expect, g, [r["vocab"] for r in results], [r["content"] for r in results], ok))
    if not ok:
        fails.append(name)


async def runs(coro_fn):
    return await asyncio.gather(*(coro_fn() for _ in range(RUNS)))


async def main():
    # 1. năm câu đúng ngữ pháp hoàn toàn: grammar 100, corrected giống hệt câu gốc
    right = ["I use AI every day, and my favorite app right now is Claude.", "I have worked in marketing for more than ten years.",
             "Yesterday I built a small dashboard for my team.", "We are planning to launch the new course next month.",
             "She doesn't like coffee, but she drinks tea every morning."]
    res = await asyncio.gather(*(runs(lambda a=a: cc.eval_turn(Q, a, [])) for a in right))
    for a, rs in zip(right, res):
        record("Đúng: " + a[:42], rs, lambda r, a=a: r["grammar"] == 100 and not r["mistakes"] and r["corrected"] == a, "100, corrected = câu gốc")

    # 2. đúng một lỗi vừa
    rs = await runs(lambda: cc.eval_turn(Q, "He don't like it.", []))
    record("Một lỗi vừa: He don't like it.", rs, lambda r: r["grammar"] == 92 and len(r["mistakes"]) == 1, "92, 1 lỗi")

    # 3. câu có chữ Azure nghe nhầm: không trừ ngữ pháp, có mục misheard
    mh = [("My favorite app is Cloud.", ["Cloud"], "claude"), ("I work as a feeling sad on Upwork.", ["feeling", "sad"], "freelancer")]
    for ans, low, likely in mh:
        rs = await runs(lambda ans=ans, low=low: cc.eval_turn(Q, ans, [], low_conf=low))
        record("Nghe nhầm: " + ans, rs, lambda r, likely=likely: r["grammar"] == 100 and not r["mistakes"]
               and any(likely in m["likely"].lower() for m in r["misheard"]), f"100, misheard ~ {likely}")

    # 4. kịch bản lỗi thật qua đúng đường chạy của app (claude_turn): nói sai -> lấy corrected -> nói lại chính corrected (tự do)
    wrong = "Yesterday I go to the office and meet my client about a new project."
    for k in range(RUNS):
        sid = webapp.db.exec_("INSERT INTO sessions(started, mode, settings, items) VALUES (?,?,?,?)", (webapp.db.now(), "free", webapp.db.js({"topic": "ai"}), webapp.db.js([Q])))
        mk = lambda text: webapp.db.exec_(
            "INSERT INTO turns(session_id, q_idx, prompt, recognized_text, azure, pron, status, claude_status, created) VALUES (?,?,?,?,?,?,?,?,?)",
            (sid, 0, Q, text, webapp.db.js({"words": [{"word": w, "accuracy": 90, "error_type": "None", "bad_phonemes": []} for w in text.split()]}), 85, "ok", "pending", webapp.db.now()))
        t1 = mk(wrong)
        await webapp.claude_turn(t1)
        c1 = webapp.db.one("SELECT claude, claude_status FROM turns WHERE id=?", (t1,))["claude"]
        t2 = mk(c1["corrected"])
        await webapp.claude_turn(t2)
        c2 = webapp.db.one("SELECT claude, claude_status FROM turns WHERE id=?", (t2,))["claude"]
        cmp_ = c2.get("compare") or {}
        ok = (c1["grammar"] < 100 and c1["mistakes"] and c2["grammar"] == 100 and not c2["mistakes"] and not c2["style_tips"]
              and c2["corrected"] == c1["corrected"] and cmp_.get("fixed") and not cmp_.get("remaining"))
        rows.append((f"Sửa rồi nói lại (tự do) lần {k + 1}", "100, không gợi ý khác, đã sửa được lỗi", [c1["grammar"], c2["grammar"]], [c1["vocab"], c2["vocab"]],
                     [c1["content"], c2["content"]], bool(ok)))
        if not ok:
            fails.append(f"Sửa rồi nói lại {k + 1}: {c1.get('corrected')!r} / {c2}")
        drop_session(sid)

    # 5. đường nút "Nói lại câu đã sửa": Azure thật chấm theo câu mẫu, không gọi Claude, ngữ pháp 100, không tính vào điểm buổi
    from starlette.testclient import TestClient
    cc._sem = None  # semaphore gắn với vòng lặp cũ; request qua TestClient chạy ở vòng lặp khác
    c = TestClient(webapp.app).__enter__()  # giữ vòng lặp sự kiện sống giữa các request để claude_turn chạy nền xong
    sid = c.post("/api/sessions", json={"mode": "free", "items": [Q], "settings": {"topic": "ai"}}).json()["id"]
    for k in range(RUNS):
        t = c.post("/api/assess", data={"session_id": sid, "q_idx": 0, "prompt": Q}, files={"audio": ("t.wav", az.synthesize_wav16k(wrong), "audio/wav")}).json()
        for _ in range(90):
            t = c.get(f"/api/turns/{t['id']}").json()
            if t["claude_status"] != "pending":
                break
            time.sleep(2)
        corr = t["claude"]["corrected"]
        t0 = time.time()
        f = c.post("/api/assess", data={"session_id": sid, "q_idx": 0, "prompt": Q, "fix_of": t["id"]}, files={"audio": ("t.wav", az.synthesize_wav16k(corr), "audio/wav")}).json()
        ok = (f["reference_text"] == corr and f["claude_status"] == "done" and f["claude"]["grammar"] == 100 and f["claude"]["fix_of"] == t["id"]
              and (f["completeness"] or 0) >= 90 and time.time() - t0 < 60)
        rows.append((f"Nút Nói lại câu đã sửa (Azure) lần {k + 1}", "100, scripted, không gọi Claude", [f["claude"]["grammar"]], [round(f["pron"] or 0)], [round(f["completeness"] or 0)], bool(ok)))
        if not ok:
            fails.append(f"Nút nói lại: {f}")
        r = c.post(f"/api/turns/{f['id']}/claude")
        assert "error" in r.json(), "không được cho Claude chấm lại lượt nói lại câu đã sửa"
    rep = c.post(f"/api/sessions/{sid}/finish").json()
    assert rep["report"]["n_done"] == 1 and all(x["status"] for x in rep["turns"]), rep["report"]
    assert len(webapp.final_turns(rep["turns"])) == 1 and not any(webapp.is_fix(x) for x in webapp.final_turns(rep["turns"]))
    drop_session(sid)

    # 6. danh sách cụm từ: Azure nghe "Claude" khi có và khi không có danh sách (thông tin, không bắt buộc đúng)
    tmp = webapp.ROOT / "data" / "grammar-test.wav"
    tmp.write_bytes(az.synthesize_wav16k("My favorite app is Claude, and I build workflows in n8n."))
    try:
        with_list = az.assess(tmp)["recognized_text"]
        real, az.all_phrases = az.all_phrases, lambda: []
        try:
            without = az.assess(tmp)["recognized_text"]
        finally:
            az.all_phrases = real
    finally:
        tmp.unlink()
    print("\nAzure có danh sách cụm từ :", with_list, "\nAzure không có danh sách  :", without)
    assert "claude" in with_list.lower(), with_list

    webapp.db.exec_("DELETE FROM grammar_patterns WHERE created>=? AND n_reviews=0", (since,))
    webapp.db.exec_("DELETE FROM pron_words WHERE created>=? AND id NOT IN (SELECT word_id FROM pron_word_events)", (since,))


try:
    asyncio.run(main())
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("lỗi chạy test, xem traceback ở trên")
w = max(len(r[0]) for r in rows)
print(f"\n{'Bài':<{w}} | {'Kỳ vọng':<36} | ngữ pháp | từ vựng | nội dung | lệch tối đa | kết quả")
for name, expect, g, v, ct, ok in rows:
    print(f"{name:<{w}} | {expect:<36} | {str(g):<8} | {str(v):<10} | {str(ct):<10} | {max(spread(g), spread(v), spread(ct)) if len(g) == RUNS else '-':<11} | {'PASS' if ok else 'FAIL'}")
print(f"\n{sum(r[5] for r in rows)}/{len(rows)} bài đạt")
if fails:
    print("FAIL:", *fails, sep="\n  ")
    sys.exit(1)
