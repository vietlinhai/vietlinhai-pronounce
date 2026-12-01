"""Chạy thử các tool ngoài MCP.  python tools_test.py guided | mic | speak "text" | file <wav> [ref] | recent"""
import getpass
import json
import os
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
BASE = Path(__file__).resolve().parent
ENV = BASE / ".env"
OPENER = "Thanks for having me, Renat. I'll keep it short."
Q1 = "Why this role? You've been a director. Why write for someone else?"


def ensure_key():
    if ENV.exists() and "AZURE_SPEECH_KEY=" in ENV.read_text(encoding="utf-8"):
        print("[key] .env da co key.")
        return
    key = getpass.getpass("[key] Dan KEY 1 cua Azure Speech roi Enter (se khong hien len man hinh): ").strip()
    if not key:
        sys.exit("[key] Chua nhap key.")
    ENV.write_text(f"AZURE_SPEECH_KEY={key}\nAZURE_SPEECH_REGION=southeastasia\n", encoding="utf-8")
    del key
    print("[key] Da luu vao .env")


def show(title, fn, *a, **kw):
    try:
        r = fn(*a, **kw)
    except Exception as e:  # FriendlyError & khác
        r = {"error": f"{type(e).__name__}: {e}"}
    print(f"\n=== {title} ===")
    print(json.dumps(r, ensure_ascii=False, indent=1)[:2500])
    return r


def brief(r):
    if not isinstance(r, dict) or "error" in r:
        return r
    return {k: r.get(k) for k in ("mode", "recognized_text", "sentence", "wav", "json")} | {
        "words": [(w["word"], w["accuracy"], w["error_type"], [p["ipa"] for p in w["bad_phonemes"]]) for w in r.get("words", [])]
    }


def guided():
    ensure_key()
    import server as s  # nạp sau khi có .env
    import azure.cognitiveservices.speech as sdk

    summary = {}
    out = s._day_dir() / "test-summary.json"

    def save():
        out.write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")

    summary["speak"] = show("speak -> loa", s.speak_impl, OPENER)
    heard = input("\nAnh co nghe thay cau vua doc tu loa khong? (y/n): ").strip().lower()
    summary["speak_heard"] = heard.startswith("y")
    save()

    # Tự kiểm: Azure TTS đọc câu mẫu -> chấm file (không cần nói)
    try:
        wav = s._day_dir("tts") / "selftest-opener.wav"
        wav.write_bytes(s._synthesize(OPENER, "en-US-AndrewNeural", "0%", sdk.SpeechSynthesisOutputFormat.Riff16Khz16BitMonoPcm))
        summary["selftest_assess_file"] = brief(show("assess_file (giong TTS doc mau)", s.assess_file_impl, str(wav), OPENER))
    except Exception as e:
        summary["selftest_assess_file"] = {"error": str(e)}
        print("selftest loi:", e)
    save()

    while True:
        print("\n[MIC] Noi 'one two three' trong luc thu 3 giay...")
        r = show("check_mic", s.check_mic_impl)
        summary["check_mic"] = r
        save()
        ok = isinstance(r, dict) and (r.get("mic_in_use", {}).get("peak_dbfs") or -999) > -50
        if ok:
            break
        good = [m for m in r.get("other_mics_1s_probe", []) if m.get("status") == "co tin hieu" or m.get("status") == "có tín hiệu"]
        print("\nMic dang dung KHONG thu duoc tieng.")
        if good:
            print("Mic khac co tin hieu:", [f"{m['index']}: {m['name']}" for m in good])
        ans = input("Cam mic / mo Camo tren dien thoai, roi: Enter = thu lai | go so index hoac ten mic de chon | q = bo qua thu am: ").strip()
        if ans.lower() == "q":
            print(f"Bo qua phan thu am. Tom tat: {out}")
            return
        if ans:
            show("set_mic", s.set_mic_impl, ans)

    save()
    input(f'\n[SCRIPTED] Nhan Enter, nghe tieng BIP roi doc to:\n    "{OPENER}"\n  (im 2 giay la tu dung) ')
    summary["scripted"] = brief(show("record_and_assess (scripted)", s.record_and_assess_impl, OPENER, 30))

    print(f'\n[UNSCRIPTED] Cau hoi 1: "{Q1}"')
    s.speak_impl(Q1)
    input("  Nhan Enter, nghe BIP roi tra loi tu do 10-30 giay (im 2 giay la dung) ")
    summary["unscripted"] = brief(show("record_and_assess (unscripted)", s.record_and_assess_impl, "", 45))
    save()
    print(f"\nXONG. Tom tat: {out}")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "guided"
    if cmd == "guided":
        guided()
    else:
        import server as s

        if cmd == "mic":
            show("check_mic", s.check_mic_impl)
        elif cmd == "speak":
            show("speak", s.speak_impl, sys.argv[2] if len(sys.argv) > 2 else OPENER)
        elif cmd == "file":
            show("assess_file", s.assess_file_impl, sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "")
        elif cmd == "recent":
            show("list_recent", s.list_recent_impl)
