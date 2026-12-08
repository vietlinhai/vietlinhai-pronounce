"""Phần gọi Azure (chấm phát âm + TTS) tách từ server.py cho web app. Không dùng sounddevice/mcp."""
from __future__ import annotations

import difflib
import json
import os
import re
import threading
import wave
from pathlib import Path
from xml.sax.saxutils import escape

import azure.cognitiveservices.speech as speechsdk
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
LANG = "en-US"

VOICES = [
    {"voice": "en-US-AndrewNeural", "gender": "nam", "note": "ấm, tự nhiên (mặc định)"},
    {"voice": "en-US-BrianNeural", "gender": "nam", "note": "trẻ, thân thiện"},
    {"voice": "en-US-GuyNeural", "gender": "nam", "note": "rõ ràng, kiểu đọc tin"},
    {"voice": "en-US-DavisNeural", "gender": "nam", "note": "trầm, điềm tĩnh"},
    {"voice": "en-US-ChristopherNeural", "gender": "nam", "note": "chững chạc"},
    {"voice": "en-US-AvaNeural", "gender": "nữ", "note": "tự nhiên"},
    {"voice": "en-US-EmmaNeural", "gender": "nữ", "note": "vui vẻ, rõ chữ"},
    {"voice": "en-US-JennyNeural", "gender": "nữ", "note": "thân thiện"},
    {"voice": "en-US-AriaNeural", "gender": "nữ", "note": "chuyên nghiệp"},
    {"voice": "en-US-MichelleNeural", "gender": "nữ", "note": "nhẹ nhàng"},
]
VOICE_IDS = {v["voice"] for v in VOICES}


# Tên riêng, thuật ngữ anh Linh hay nói. Nói tự do mà không có danh sách này thì Azure hay chép "Claude" thành "Cloud",
# "n8n" thành "end it end", "VNPT" thành "The Empty". Anh sửa thêm trong Cài đặt (data/phrases.txt, mỗi dòng một cụm).
DEFAULT_PHRASES = ["Claude", "Claude Code", "ChatGPT", "Gemini", "n8n", "VNPT", "VietlinhAI", "Hanoi", "Azure", "Upwork", "freelancer",
                   "AI automation", "vibe coding", "Company OS", "Anthropic", "OpenAI", "MCP", "TikTok", "Remotion", "WooCommerce"]
PHRASES_FILE = ROOT / "data" / "phrases.txt"
PROFILE_FILE = ROOT / "ho-so.md"
MAX_PHRASES = 120


def _clean_phrases(items) -> list[str]:
    out, seen = [], set()
    for x in items:
        x = re.sub(r"\s+", " ", str(x)).strip(" ,;-")
        if 2 <= len(x) <= 40 and x.lower() not in seen:
            seen.add(x.lower())
            out.append(x)
    return out


def custom_phrases() -> list[str]:
    try:
        return _clean_phrases(PHRASES_FILE.read_text(encoding="utf-8").splitlines())
    except OSError:
        return []


def save_custom_phrases(text: str) -> list[str]:
    items = _clean_phrases(re.split(r"[\n,]", text))[:MAX_PHRASES]
    PHRASES_FILE.parent.mkdir(exist_ok=True)
    PHRASES_FILE.write_text("\n".join(items), encoding="utf-8")
    return items


def profile_phrases() -> list[str]:
    """Tên riêng trong ho-so.md: chữ có hoa giữa chữ hoặc có số (VietlinhAI, n8n), viết tắt (VNPT), và chữ hoa đứng sau một chữ thường (in Hanoi);
    chữ hoa liền nhau ghép thành một cụm (Tri Khoi Group).
    shortcut: đoán bằng quy tắc chữ hoa, có thể lẫn vài từ thường; cần chính xác hơn thì ghi tay vào danh sách của anh."""
    try:
        text = PROFILE_FILE.read_text(encoding="utf-8")
    except OSError:
        return []
    found = []
    for line in text.splitlines():
        toks = re.findall(r"[A-Za-z][A-Za-z0-9']*|[^A-Za-z\s]", line)
        i = 0
        while i < len(toks):
            t = toks[i]
            odd = bool(re.search(r"[a-z][A-Z]|\d|^[A-Z]{2,}$", t)) and t[0].isalpha()
            cap = t[0].isupper() and i > 0 and toks[i - 1][0].islower() and len(t) > 2
            if odd or cap:
                j = i
                while j + 1 < len(toks) and toks[j + 1][0].isupper() and j - i < 3 and toks[j + 1][0].isalpha():
                    j += 1
                found.append(" ".join(toks[i:j + 1]))
                i = j
            i += 1
    return _clean_phrases(found)


def all_phrases() -> list[str]:
    return _clean_phrases(DEFAULT_PHRASES + custom_phrases() + profile_phrases())[:MAX_PHRASES + 60]


class FriendlyError(Exception):
    """Lỗi có thông điệp tiếng Việt để hiện thẳng cho anh Linh."""


class AzureGenericError(FriendlyError):
    pass


def _speech_config() -> speechsdk.SpeechConfig:
    load_dotenv(ROOT / ".env", override=True)  # đọc lại mỗi lần: đổi key không cần khởi động lại
    key = os.getenv("AZURE_SPEECH_KEY", "").strip()
    region = os.getenv("AZURE_SPEECH_REGION", "southeastasia").strip()
    if not key:
        raise FriendlyError("Chưa có AZURE_SPEECH_KEY trong file .env ở thư mục gốc.")
    return speechsdk.SpeechConfig(subscription=key, region=region)


def _raise_azure_error(code, text: str | None, kind: str) -> None:
    text = text or ""
    low = text.lower()
    if code == speechsdk.CancellationErrorCode.TooManyRequests or "429" in text or "quota" in low:
        if kind == "tts":
            raise FriendlyError("Hết hạn mức đọc (TTS) miễn phí tháng này hoặc gọi quá dồn dập (Azure trả 429). App không tự thử lại.")
        raise FriendlyError(
            "Hết 5 giờ chấm miễn phí tháng này hoặc gọi quá dồn dập (Azure trả 429). "
            "App không tự thử lại; nếu vừa bấm liên tục thì chờ 1 phút rồi bấm lại."
        )
    if code == speechsdk.CancellationErrorCode.AuthenticationFailure or "401" in text or "403" in text:
        raise FriendlyError("Azure từ chối key (sai key hoặc sai region). Kiểm tra lại file .env.")
    if code == speechsdk.CancellationErrorCode.ConnectionFailure:
        raise FriendlyError("Không kết nối được Azure. Kiểm tra mạng rồi thử lại.")
    raise AzureGenericError(f"Azure lỗi ({code}): {text[:300]}")


def wav_seconds(path: Path) -> float:
    with wave.open(str(path), "rb") as w:
        return w.getnframes() / float(w.getframerate() or 1)


def cut_wav(src: Path, dst: Path, start: float, end: float) -> None:
    """Cắt đoạn [start, end] giây của file wav (kẹp trong đầu và cuối file), giữ nguyên định dạng (16 kHz mono)."""
    with wave.open(str(src), "rb") as r:
        params, rate, n = r.getparams(), r.getframerate(), r.getnframes()
        a, b = max(0, int(start * rate)), min(n, int(round(end * rate)))
        if b <= a:
            raise ValueError(f"đoạn cắt rỗng ({start:.2f}-{end:.2f} giây, file dài {n / rate:.2f} giây)")
        r.setpos(a)
        frames = r.readframes(b - a)
    with wave.open(str(dst), "wb") as w:
        w.setparams(params)
        w.writeframes(frames)


def _run_assessment(wav_path: Path, reference_text: str, use_prosody: bool):
    scripted = bool(reference_text.strip())
    cfg = _speech_config()
    cfg.speech_recognition_language = LANG
    audio_cfg = speechsdk.audio.AudioConfig(filename=str(wav_path))
    rec = speechsdk.SpeechRecognizer(speech_config=cfg, audio_config=audio_cfg)
    pa = speechsdk.PronunciationAssessmentConfig(
        reference_text=reference_text.strip(),
        grading_system=speechsdk.PronunciationAssessmentGradingSystem.HundredMark,
        granularity=speechsdk.PronunciationAssessmentGranularity.Phoneme,
        enable_miscue=scripted,
    )
    pa.phoneme_alphabet = "IPA"
    pa.nbest_phoneme_count = 5  # để biết âm anh đọc ra giống âm nào ("bạn đọc giống /s/, cần đọc /θ/")
    prosody_on = False
    if use_prosody:
        try:
            pa.enable_prosody_assessment()
            prosody_on = True
        except Exception:
            prosody_on = False
    pa.apply_to(rec)
    if not scripted:  # nói tự do: gợi ý tên riêng cho Azure; có câu mẫu thì Azure đã biết chữ cần nghe
        try:
            grammar = speechsdk.PhraseListGrammar.from_recognizer(rec)
            for ph in all_phrases():
                grammar.addPhrase(ph)
        except Exception:
            pass  # danh sách cụm từ chỉ giúp nhận dạng, lỗi thì vẫn chấm như cũ

    segments: list[dict] = []
    errors: list[tuple] = []
    done = threading.Event()

    def on_recognized(evt):
        if evt.result.reason == speechsdk.ResultReason.RecognizedSpeech:
            raw = evt.result.properties.get(speechsdk.PropertyId.SpeechServiceResponse_JsonResult)
            if raw:
                segments.append(json.loads(raw))

    def on_canceled(evt):
        if evt.reason == speechsdk.CancellationReason.Error:
            errors.append((evt.error_code, evt.error_details))
        done.set()

    rec.recognized.connect(on_recognized)
    rec.canceled.connect(on_canceled)
    rec.session_stopped.connect(lambda _e: done.set())
    rec.start_continuous_recognition()
    done.wait(timeout=600)  # đoạn dài tới 5 phút audio
    rec.stop_continuous_recognition()
    del rec, audio_cfg
    if errors:
        _raise_azure_error(errors[0][0], errors[0][1], "stt")
    return segments, prosody_on


def _summarize(segments: list[dict], reference_text: str, prosody_on: bool) -> dict:
    scripted = bool(reference_text.strip())
    texts, words, seg_scores, spans = [], [], [], []
    for s in segments:
        nb = (s.get("NBest") or [{}])[0]
        nb_conf = nb.get("Confidence")
        texts.append(s.get("DisplayText") or nb.get("Display", ""))
        spa = nb.get("PronunciationAssessment", {})
        nb_words = nb.get("Words", [])
        dur = sum(w.get("Duration", 0) for w in nb_words) or s.get("Duration", 1) or 1
        seg_scores.append((spa, dur))
        for w in nb_words:
            wpa = w.get("PronunciationAssessment", {})
            bad, phs = [], []
            for p in w.get("Phonemes", []) or []:
                ppa = p.get("PronunciationAssessment") or {}
                sc, nb = ppa.get("AccuracyScore"), ppa.get("NBestPhonemes") or []
                ph = {"ipa": p.get("Phoneme"), "score": sc}
                if nb and nb[0].get("Phoneme") and nb[0]["Phoneme"] != ph["ipa"]:
                    ph["heard"] = nb[0]["Phoneme"]
                phs.append(ph)
                if sc is not None and sc < 60:
                    bad.append({"ipa": ph["ipa"], "score": sc, "final": False})
            if bad and phs[-1]["score"] is not None and phs[-1]["score"] < 60:
                bad[-1]["final"] = True  # âm cuối của từ (lỗi hay gặp của người Việt: bỏ /s/, /t/, /d/ cuối)
            pros = (wpa.get("Feedback") or {}).get("Prosody") or {}
            brk, inton = pros.get("Break") or {}, pros.get("Intonation") or {}
            flags = [e for e in (brk.get("ErrorTypes") or []) + (inton.get("ErrorTypes") or []) if e and e != "None"]
            if w.get("Offset") is not None:
                spans.append((w["Offset"], w["Offset"] + w.get("Duration", 0)))
            omit = wpa.get("ErrorType") == "Omission" or w.get("Offset") is None  # từ bỏ sót không có mốc thời gian thật
            words.append(
                {
                    "word": w.get("Word"),
                    "accuracy": wpa.get("AccuracyScore"),
                    "error_type": wpa.get("ErrorType", "None"),
                    "bad_phonemes": bad,
                    "phonemes": phs,  # mọi âm của từ kèm điểm, "heard" = âm Azure nghe ra nếu khác
                    "prosody": flags,  # UnexpectedBreak / MissingBreak / Monotone
                    "pause": round(brk.get("BreakLength", 0) / 1e7, 2),  # giây im trước từ này
                    "confidence": w.get("Confidence", nb_conf),  # độ tin cậy nhận dạng (nếu Azure trả); thấp = nghi nghe nhầm
                    "offset": None if omit else round(w["Offset"] / 1e7, 3),  # giây tính từ đầu file wav
                    "duration": None if omit else round(w.get("Duration", 0) / 1e7, 3),
                }
            )

    def wavg(key: str):
        vals = [(pa.get(key), d) for pa, d in seg_scores if pa.get(key) is not None]
        if not vals:
            return None
        tot = sum(d for _, d in vals) or 1
        return round(sum(v * d for v, d in vals) / tot, 1)

    completeness = wavg("CompletenessScore") if scripted else None
    if scripted:
        words, completeness = align_miscue(reference_text, words)

    return {
        "mode": "scripted" if scripted else "unscripted",
        "reference_text": reference_text.strip() or None,
        "recognized_text": " ".join(t for t in texts if t).strip(),
        "sentence": {
            "accuracy": wavg("AccuracyScore"),
            "fluency": wavg("FluencyScore"),
            "completeness": completeness,
            "prosody": wavg("ProsodyScore") if prosody_on else None,
            "pron_score": wavg("PronScore"),
        },
        "prosody_feedback": prosody_feedback(words, spans) if prosody_on else None,
        "words": words,
    }


def prosody_feedback(words: list[dict], spans: list[tuple[int, int]]) -> dict:
    """Gom các cờ ngữ điệu Azure trả theo từng từ thành nguyên nhân dễ đọc."""
    has = lambda flag: [w["word"] for w in words if flag in (w.get("prosody") or [])]
    minutes = (max(e for _, e in spans) - min(s for s, _ in spans)) / 1e7 / 60 if spans else 0
    n = sum(1 for w in words if w["error_type"] not in ("Omission", "Insertion"))
    return {
        "monotone": bool(has("Monotone")),
        "unexpected_break": has("UnexpectedBreak"),
        "missing_break": has("MissingBreak"),
        "long_pauses": [w["word"] for w in words if (w.get("pause") or 0) >= 1.0],
        "wpm": round(n / minutes) if minutes > 0.05 else None,
    }


def _norm(w: str) -> str:
    return re.sub(r"[^\w']", "", w.lower())


def align_miscue(reference_text: str, words: list[dict]) -> tuple[list[dict], float]:
    """Nhận dạng liên tục không trả từ bỏ sót, nên tự so câu mẫu với các từ Azure trả về (như mẫu chính thức của Microsoft).
    shortcut: Azure ép nhận dạng theo câu mẫu nên từ chèn thêm thường không hiện; muốn bắt thì phải chấm thêm một lượt tự do (tốn gấp đôi hạn mức)."""
    ref = [t for t in map(_norm, reference_text.split()) if t]
    rec = [_norm(w["word"] or "") for w in words]
    out = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, ref, rec, autojunk=False).get_opcodes():
        if tag == "equal":
            out += words[j1:j2]
            continue
        if tag in ("insert", "replace"):
            out += [{**w, "error_type": "Insertion"} if w["error_type"] == "None" else w for w in words[j1:j2]]
        if tag in ("delete", "replace"):
            out += [{"word": t, "accuracy": 0, "error_type": "Omission", "bad_phonemes": []} for t in ref[i1:i2]]
    matched = sum(1 for w in out if w["error_type"] not in ("Omission", "Insertion"))
    return out, round(100 * matched / max(1, len(ref)), 1)


def assess(wav_path: Path, reference_text: str = "", on_billed=None) -> dict:
    """Chấm file WAV 16 kHz mono. on_billed(seconds) được gọi mỗi lần thực sự gửi audio lên Azure."""
    secs = wav_seconds(wav_path)
    try:
        if on_billed:
            on_billed(secs)
        segments, prosody_on = _run_assessment(wav_path, reference_text, use_prosody=True)
    except AzureGenericError:
        # Prosody không chạy được -> thử lại đúng 1 lần không prosody.
        if on_billed:
            on_billed(secs)
        segments, prosody_on = _run_assessment(wav_path, reference_text, use_prosody=False)
    result = _summarize(segments, reference_text, prosody_on) if segments else None
    if not result or (not result["recognized_text"] and not result["words"]):
        raise FriendlyError("Azure không nhận ra lời nói (nói quá nhỏ, quá ngắn, hoặc không phải tiếng Anh). Mời anh nói lại.")
    return result


def synthesize_mp3(text: str, voice: str, rate: str, ipa: str = "") -> bytes:
    """ipa: đọc theo phiên âm IPA (dùng để nghe từng âm tiết của một từ)."""
    cfg = _speech_config()
    cfg.set_speech_synthesis_output_format(speechsdk.SpeechSynthesisOutputFormat.Audio24Khz48KBitRateMonoMp3)
    synth = speechsdk.SpeechSynthesizer(speech_config=cfg, audio_config=None)
    q = {chr(39): "&apos;"}
    body = f"<phoneme alphabet='ipa' ph='{escape(ipa, q)}'>{escape(text)}</phoneme>" if ipa else escape(text)
    ssml = (
        "<speak version='1.0' xmlns='http://www.w3.org/2001/10/synthesis' xml:lang='en-US'>"
        f"<voice name='{escape(voice, q)}'><prosody rate='{rate}'>{body}</prosody></voice></speak>"
    )
    res = synth.speak_ssml_async(ssml).get()
    if res.reason == speechsdk.ResultReason.Canceled:
        d = res.cancellation_details
        _raise_azure_error(d.error_code, d.error_details, "tts")
    return res.audio_data


def synthesize_wav16k(text: str, voice: str = "en-US-AndrewNeural") -> bytes:
    """Chỉ dùng cho tự kiểm tra: đọc câu ra WAV 16 kHz mono."""
    cfg = _speech_config()
    cfg.set_speech_synthesis_output_format(speechsdk.SpeechSynthesisOutputFormat.Riff16Khz16BitMonoPcm)
    synth = speechsdk.SpeechSynthesizer(speech_config=cfg, audio_config=None)
    res = synth.speak_ssml_async(
        "<speak version='1.0' xmlns='http://www.w3.org/2001/10/synthesis' xml:lang='en-US'>"
        f"<voice name='{escape(voice)}'>{escape(text)}</voice></speak>"
    ).get()
    if res.reason == speechsdk.ResultReason.Canceled:
        d = res.cancellation_details
        _raise_azure_error(d.error_code, d.error_details, "tts")
    return res.audio_data
