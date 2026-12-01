"""vietlinhai-pronounce — MCP server luyện nói tiếng Anh.

Thu âm từ mic -> Azure Pronunciation Assessment -> JSON gọn để Claude nhận xét bằng tiếng Việt.
Kèm Azure Text-to-Speech để Claude đọc câu hỏi / câu sửa thành tiếng.
"""
from __future__ import annotations

import ctypes
import datetime as dt
import json
import logging
import os
import queue
import re
import sys
import threading
import time
import wave
from pathlib import Path
from xml.sax.saxutils import escape

import anyio
import numpy as np
import sounddevice as sd
import azure.cognitiveservices.speech as speechsdk
from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP

BASE = Path(__file__).resolve().parent
REC_ROOT = BASE / "recordings"
load_dotenv(BASE / ".env")
logging.basicConfig(stream=sys.stderr, level=logging.WARNING)  # stdout dành cho giao thức MCP

SR = 16000
LANG = "en-US"

INSTRUCTIONS = """\
Bạn là huấn luyện viên nói tiếng Anh cho anh Linh (người Việt). Tools:
- speak(text, voice, rate): đọc to một câu tiếng Anh ra loa (Azure TTS). rate "-10%"/"-15%" để chậm lại.
- record_and_assess(reference_text, max_seconds): thu âm từ mic rồi chấm. Có reference_text = đọc theo câu mẫu;
  để trống = nói tự do (trả lời phỏng vấn). Tự dừng khi anh im ~2 giây. Có tiếng bíp khi bắt đầu và kết thúc.
- assess_file(path, reference_text), check_mic(device), set_mic(device), list_recent(n), list_voices().
  Nếu tool báo mic không trả dữ liệu/im lặng: gọi check_mic, rồi set_mic chọn mic có tín hiệu.

Luyện phỏng vấn: (1) gọi speak đọc câu hỏi; (2) gọi record_and_assess (reference_text trống) để anh trả lời;
(3) nhận xét; (4) gọi speak đọc câu đã sửa với rate "-10%"; (5) mời anh nói lại.

Sau MỖI lượt chấm, trả lời bằng tiếng Việt, ngắn, đúng thứ tự:
1. Điểm tổng (pron_score) + trôi chảy (fluency) + ngữ điệu (prosody) — 1 dòng.
2. Từ phát âm sai (accuracy < 80 hoặc error_type khác None): từ, âm sai (bad_phonemes), cách đọc đúng
   (IPA + gợi ý dễ hiểu cho người Việt, ví dụ âm cuối /s/, /t/, /d/, /θ/, /ð/, /z/, nguyên âm dài/ngắn).
3. Ngữ pháp và độ tự nhiên: dựa trên recognized_text, chỉ nêu lỗi thật, đưa câu sửa lại tự nhiên kiểu Anh-Mỹ.
   (Azure không chấm ngữ pháp — phần này do bạn chấm.)
4. Một câu để anh nói lại.
Không khen chung chung, không giảng dài. Nếu tool trả "error" (vd hết hạn mức miễn phí) thì báo nguyên văn, không gọi lại liên tục.
"""

mcp = FastMCP("vietlinhai-pronounce", instructions=INSTRUCTIONS)


# ---------------------------------------------------------------- tiện ích chung
class FriendlyError(Exception):
    """Lỗi có thông điệp tiếng Việt để trả thẳng cho Claude."""


class AzureGenericError(FriendlyError):
    pass


def _speech_config() -> speechsdk.SpeechConfig:
    load_dotenv(BASE / ".env", override=True)  # đọc lại mỗi lần: đổi key không cần khởi động lại
    key =os.getenv("AZURE_SPEECH_KEY", "").strip()
    region = os.getenv("AZURE_SPEECH_REGION", "southeastasia").strip()
    if not key:
        raise FriendlyError(f"Chưa có AZURE_SPEECH_KEY trong {BASE / '.env'}.")
    return speechsdk.SpeechConfig(subscription=key, region=region)


def _raise_azure_error(code, text: str | None, kind: str) -> None:
    text = text or ""
    low = text.lower()
    if code == speechsdk.CancellationErrorCode.TooManyRequests or "429" in text or "quota" in low:
        if kind == "tts":
            raise FriendlyError(
                "Hết hạn mức TTS miễn phí tháng này (gói F0: 0,5 triệu ký tự/tháng) hoặc gọi quá dồn dập — "
                "Azure trả 429/quota. Không thử lại tự động."
            )
        raise FriendlyError(
            "Hết 5 giờ miễn phí tháng này (gói F0 Pronunciation Assessment) — Azure trả 429/quota. "
            "Không thử lại tự động. (Nếu vừa gọi quá dồn dập thì chờ 1 phút rồi thử lại tay.)"
        )
    if code == speechsdk.CancellationErrorCode.AuthenticationFailure or "401" in text or "403" in text:
        raise FriendlyError("Azure từ chối key (sai key hoặc sai region). Kiểm tra lại file .env.")
    raise AzureGenericError(f"Azure lỗi ({code}): {text[:300]}")


def _day_dir(*sub: str) -> Path:
    d = REC_ROOT.joinpath(dt.date.today().isoformat(), *sub)
    d.mkdir(parents=True, exist_ok=True)
    return d


def _stamp() -> str:
    return dt.datetime.now().strftime("%H%M%S")


def _save_wav(path: Path, audio: np.ndarray) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(audio.astype(np.int16).tobytes())


def _load_wav_16k(path: Path) -> np.ndarray:
    """Đọc WAV PCM bất kỳ (8/16/24/32-bit, mono/stereo, mọi sample rate) -> int16 mono 16 kHz."""
    with wave.open(str(path), "rb") as w:
        ch, sw, sr, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
        raw = w.readframes(n)
    if sw == 2:
        a = np.frombuffer(raw, np.int16).astype(np.float32)
    elif sw == 1:
        a = (np.frombuffer(raw, np.uint8).astype(np.float32) - 128) * 256
    elif sw == 3:
        b = np.frombuffer(raw, np.uint8).reshape(-1, 3).astype(np.int32)
        v = b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)
        v = np.where(v & 0x800000, v - 0x1000000, v)
        a = v.astype(np.float32) / 256
    elif sw == 4:
        a = np.frombuffer(raw, np.int32).astype(np.float32) / 65536
    else:
        raise FriendlyError(f"WAV {sw * 8}-bit không hỗ trợ.")
    a = a.reshape(-1, ch).mean(axis=1)
    if sr != SR and len(a):
        new_len = int(round(len(a) * SR / sr))
        a = np.interp(np.linspace(0, len(a) - 1, new_len), np.arange(len(a)), a)
    return np.clip(a, -32768, 32767).astype(np.int16)


def _beep(freq: int) -> None:
    try:
        import winsound

        winsound.Beep(freq, 140)
    except Exception:
        pass


# ---------------------------------------------------------------- mic
def _mme_index() -> int:
    for i, h in enumerate(sd.query_hostapis()):
        if h["name"] == "MME":
            return i
    return 0


def _input_devices() -> list[tuple[int, str]]:
    api = _mme_index()
    return [
        (i, d["name"])
        for i, d in enumerate(sd.query_devices())
        if d["max_input_channels"] > 0 and d["hostapi"] == api and "Sound Mapper" not in d["name"]
    ]


def _resolve_mic() -> tuple[int | None, str]:
    """Mic dùng để thu: PRONOUNCE_MIC trong .env (số index hoặc một phần tên), nếu không có thì mic mặc định Windows."""
    want = os.getenv("PRONOUNCE_MIC", "").strip()
    devs = _input_devices()
    if want:
        for i, name in devs:
            if (want.isdigit() and int(want) == i) or (not want.isdigit() and want.lower() in name.lower()):
                return i, name
    default_in = sd.default.device[0]
    if default_in is not None and default_in >= 0:
        return default_in, sd.query_devices(default_in)["name"]
    if devs:
        return devs[0]
    raise FriendlyError("Máy không có mic nào.")


def _blocks(device: int | None, name: str, seconds: float, block_s: float = 0.1):
    """Sinh từng khối int16 mono 16 kHz. Mic không trả dữ liệu trong 2 giây -> báo lỗi, không treo."""
    q: queue.Queue = queue.Queue()
    block = int(SR * block_s)

    def cb(indata, frames, t, status):
        q.put(indata[:, 0].copy())

    with sd.InputStream(device=device, samplerate=SR, channels=1, dtype="int16", blocksize=block, callback=cb):
        t = 0.0
        while t < seconds:
            try:
                data = q.get(timeout=2.0)
            except queue.Empty:
                raise FriendlyError(
                    f"Mic '{name}' không trả dữ liệu (cổng SPDIF/không có nguồn, hoặc app khác đang chiếm mic). "
                    "Gọi check_mic để xem mic nào có tín hiệu rồi set_mic để chọn."
                ) from None
            t += len(data) / SR
            yield data


def _level(a: np.ndarray) -> tuple[float, float]:
    a = a.astype(np.float32)
    rms = float(np.sqrt(np.mean(a**2))) if len(a) else 0.0
    peak = float(np.max(np.abs(a))) if len(a) else 0.0
    return round(20 * np.log10(max(rms, 1e-3) / 32768), 1), round(20 * np.log10(max(peak, 1e-3) / 32768), 1)


# ---------------------------------------------------------------- thu âm
def _record(max_seconds: int, silence_stop: float = 2.0, no_speech_timeout: float = 12.0):
    """Thu 16 kHz mono int16. Dừng khi đã nói rồi im `silence_stop` giây, hoặc hết max_seconds."""
    device, name = _resolve_mic()
    frames: list[np.ndarray] = []
    started, silent, t = False, 0.0, 0.0
    calib: list[float] = []
    recent: list[bool] = []
    thr = 20.0
    _beep(880)
    try:
        for data in _blocks(device, name, max_seconds):
            frames.append(data)
            t += len(data) / SR
            rms = float(np.sqrt(np.mean(data.astype(np.float32) ** 2)))
            if t <= 0.5:  # đo nền ồn (trung vị, không để 1 tiếng động lẻ làm ngưỡng quá cao)
                calib.append(rms)
                thr = max(20.0, float(np.median(calib)) * 2.5)
                continue
            loud = rms > thr
            recent = (recent + [loud])[-4:]
            if loud:
                silent = 0.0
                if sum(recent) >= 2:
                    started = True
            elif started:
                silent += 0.1
            if started and silent >= silence_stop:
                break
            if not started and t >= no_speech_timeout:
                break
    finally:
        _beep(660)
    return np.concatenate(frames) if frames else np.zeros(0, np.int16), started, round(t, 1)


# ---------------------------------------------------------------- chấm điểm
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
    prosody_on = False
    if use_prosody:
        try:
            pa.enable_prosody_assessment()
            prosody_on = True
        except Exception:
            prosody_on = False
    pa.apply_to(rec)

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
    done.wait(timeout=240)
    rec.stop_continuous_recognition()
    del rec, audio_cfg
    if errors:
        _raise_azure_error(errors[0][0], errors[0][1], "stt")
    return segments, prosody_on


def _summarize(segments: list[dict], reference_text: str, prosody_on: bool) -> dict:
    scripted = bool(reference_text.strip())
    texts, words, seg_scores = [], [], []
    for s in segments:
        nb = (s.get("NBest") or [{}])[0]
        texts.append(s.get("DisplayText") or nb.get("Display", ""))
        spa = nb.get("PronunciationAssessment", {})
        nb_words = nb.get("Words", [])
        dur = sum(w.get("Duration", 0) for w in nb_words) or s.get("Duration", 1) or 1
        seg_scores.append((spa, dur))
        for w in nb_words:
            wpa = w.get("PronunciationAssessment", {})
            bad = []
            for p in w.get("Phonemes", []) or []:
                sc = (p.get("PronunciationAssessment") or {}).get("AccuracyScore")
                if sc is not None and sc < 60:
                    bad.append({"ipa": p.get("Phoneme"), "score": sc})
            words.append(
                {
                    "word": w.get("Word"),
                    "accuracy": wpa.get("AccuracyScore"),
                    "error_type": wpa.get("ErrorType", "None"),
                    "bad_phonemes": bad,
                }
            )

    def wavg(key: str):
        vals = [(pa.get(key), d) for pa, d in seg_scores if pa.get(key) is not None]
        if not vals:
            return None
        tot = sum(d for _, d in vals) or 1
        return round(sum(v * d for v, d in vals) / tot, 1)

    return {
        "mode": "scripted" if scripted else "unscripted",
        "reference_text": reference_text.strip() or None,
        "recognized_text": " ".join(t for t in texts if t).strip(),
        "sentence": {
            "accuracy": wavg("AccuracyScore"),
            "fluency": wavg("FluencyScore"),
            "completeness": wavg("CompletenessScore") if scripted else None,
            "prosody": wavg("ProsodyScore") if prosody_on else None,
            "pron_score": wavg("PronScore"),
        },
        "words": words,
    }


def _assess_and_save(wav_path: Path, reference_text: str, json_path: Path, extra: dict | None = None) -> dict:
    try:
        segments, prosody_on = _run_assessment(wav_path, reference_text, use_prosody=True)
    except AzureGenericError:
        # Prosody không chạy được -> thử lại đúng 1 lần không prosody, không làm hỏng cả lượt.
        segments, prosody_on = _run_assessment(wav_path, reference_text, use_prosody=False)
    if not segments:
        raise FriendlyError("Azure không nhận ra lời nói nào trong file (quá nhỏ, quá ngắn hoặc không phải tiếng Anh).")
    result = _summarize(segments, reference_text, prosody_on)
    if not result["recognized_text"] and not result["words"]:
        raise FriendlyError(
            f"Azure không nhận ra chữ nào (nói quá muộn sau tiếng bíp, quá nhỏ, hoặc chỉ có tiếng ồn). File: {wav_path}"
        )
    result.update(extra or {})
    result["wav"] = str(wav_path)
    result["json"] = str(json_path)
    result["time"] = dt.datetime.now().isoformat(timespec="seconds")
    json_path.write_text(
        json.dumps({**result, "raw_segments": segments}, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return result


# ---------------------------------------------------------------- phần thân các tool (sync)
def _probe(device: int, name: str, seconds: float) -> dict:
    try:
        a = np.concatenate(list(_blocks(device, name, seconds)))
    except FriendlyError:
        return {"status": "không trả dữ liệu"}
    except sd.PortAudioError as e:
        return {"status": f"lỗi: {str(e)[:80]}"}
    rms_db, peak_db = _level(a)
    status = "im lặng tuyệt đối (mic ảo chưa bật?)" if peak_db <= -89 else "có tín hiệu"
    return {"status": status, "rms_dbfs": rms_db, "peak_dbfs": peak_db}


def check_mic_impl(device: str = "") -> dict:
    if device.strip():
        os.environ["PRONOUNCE_MIC"] = device.strip()
    sel, sel_name = _resolve_mic()
    mics = []
    for i, name in _input_devices():
        if i == sel:
            continue
        mics.append({"index": i, "name": name, **_probe(i, name, 1.0)})
    main = _probe(sel, sel_name, 3.0)
    peak_db = main.get("peak_dbfs")
    if peak_db is None:
        verdict = f"Mic đang dùng '{sel_name}' {main['status']}. Chọn mic khác bằng set_mic."
    elif peak_db < -50:
        verdict = "Gần như im lặng: mic tắt/sai mic, hoặc không ai nói trong 3 giây thử."
    elif peak_db < -30:
        verdict = "Âm lượng nhỏ: nói to hơn hoặc tăng Input volume trong Windows Sound settings."
    elif peak_db > -1:
        verdict = "Quá to (bị rè/clip): giảm Input volume hoặc ngồi xa mic hơn."
    else:
        verdict = "Mức âm lượng tốt."
    return {
        "mic_in_use": {"index": sel, "name": sel_name, "test_seconds": 3, **main},
        "verdict": verdict,
        "other_mics_1s_probe": mics,
    }


def set_mic_impl(device: str) -> dict:
    device = device.strip()
    names = [n for _, n in _input_devices()]
    os.environ["PRONOUNCE_MIC"] = device
    idx, name = _resolve_mic()
    if device and not ((device.isdigit() and int(device) == idx) or device.lower() in name.lower()):
        raise FriendlyError(f"Không thấy mic khớp '{device}'. Các mic: {names}")
    env = BASE / ".env"
    lines = [l for l in env.read_text(encoding="utf-8").splitlines() if not l.startswith("PRONOUNCE_MIC=")] if env.exists() else []
    if device:
        lines.append(f"PRONOUNCE_MIC={device}")
    env.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"mic_in_use": {"index": idx, "name": name}, "saved_to_env": bool(device)}


def record_and_assess_impl(reference_text: str = "", max_seconds: int = 60) -> dict:
    max_seconds = int(min(max(max_seconds, 3), 300))
    # Nói tự do: cho 20 giây suy nghĩ trước khi bắt đầu nói.
    audio, started, secs = _record(max_seconds, no_speech_timeout=12.0 if reference_text.strip() else 20.0)
    mode = "scripted" if reference_text.strip() else "unscripted"
    base = _day_dir() / f"{_stamp()}-{mode}"
    wav_path, json_path = base.with_suffix(".wav"), base.with_suffix(".json")
    _, raw_peak_db = _level(audio)
    gain = 1.0
    peak = float(np.max(np.abs(audio.astype(np.float32)))) if len(audio) else 0.0
    if 0 < peak < 8000:  # mic nhỏ -> khuếch đại tới ~ -3 dBFS, tối đa x40
        gain = min(40.0, 0.7 * 32767 / peak)
        audio = np.clip(audio.astype(np.float32) * gain, -32768, 32767).astype(np.int16)
    _save_wav(wav_path, audio)
    if not started:
        raise FriendlyError(
            f"Không nghe thấy tiếng nói trong {secs} giây (chưa gửi Azure, không tốn hạn mức). "
            f"Mức mic thô {raw_peak_db} dBFS — nếu đã nói mà vẫn báo vậy thì tăng Input volume của mic trong Windows. File: {wav_path}"
        )
    extra = {"recorded_seconds": secs, "mic_peak_dbfs": raw_peak_db, "auto_gain": round(gain, 1)}
    if raw_peak_db < -35:
        extra["mic_warning"] = "Mic thu rất nhỏ — nên tăng Input volume (Settings > System > Sound > Input) lên 80-100%."
    return _assess_and_save(wav_path, reference_text, json_path, extra)


def assess_file_impl(path: str, reference_text: str = "") -> dict:
    src = Path(path).expanduser().resolve()
    if not src.is_file():
        raise FriendlyError(f"Không thấy file: {src}")
    try:
        audio = _load_wav_16k(src)
    except wave.Error as e:
        raise FriendlyError(f"Không đọc được WAV PCM ({e}). Chỉ hỗ trợ file .wav PCM.") from e
    mode = "scripted" if reference_text.strip() else "unscripted"
    base = _day_dir() / f"{_stamp()}-file-{mode}"
    wav_path = base.with_suffix(".wav")
    _save_wav(wav_path, audio)  # bản chuẩn 16 kHz mono để Azure đọc
    return _assess_and_save(wav_path, reference_text, base.with_suffix(".json"), {"source_file": str(src)})


def list_recent_impl(n: int = 10) -> list[dict]:
    files = sorted(
        (p for p in REC_ROOT.glob("*/*.json") if p.name != "test-summary.json"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )[: max(1, int(n))]
    out = []
    for p in files:
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        s = d.get("sentence", {})
        out.append(
            {
                "time": d.get("time"),
                "mode": d.get("mode"),
                "text": (d.get("reference_text") or d.get("recognized_text") or "")[:120],
                "pron_score": s.get("pron_score"),
                "accuracy": s.get("accuracy"),
                "fluency": s.get("fluency"),
                "prosody": s.get("prosody"),
                "json": str(p),
            }
        )
    return out


VOICES = [
    {"voice": "en-US-AndrewNeural", "gender": "nam", "note": "ấm, tự nhiên, hợp hội thoại (mặc định)"},
    {"voice": "en-US-BrianNeural", "gender": "nam", "note": "trẻ, thân thiện"},
    {"voice": "en-US-GuyNeural", "gender": "nam", "note": "rõ ràng, kiểu đọc tin"},
    {"voice": "en-US-DavisNeural", "gender": "nam", "note": "trầm, điềm tĩnh"},
    {"voice": "en-US-ChristopherNeural", "gender": "nam", "note": "chững chạc"},
    {"voice": "en-US-AvaNeural", "gender": "nữ", "note": "tự nhiên, hợp hội thoại"},
    {"voice": "en-US-EmmaNeural", "gender": "nữ", "note": "vui vẻ, rõ chữ"},
    {"voice": "en-US-JennyNeural", "gender": "nữ", "note": "thân thiện, phổ biến"},
    {"voice": "en-US-AriaNeural", "gender": "nữ", "note": "chuyên nghiệp"},
    {"voice": "en-US-MichelleNeural", "gender": "nữ", "note": "nhẹ nhàng"},
]

_RATE_RE = re.compile(r"^([+-]?\d{1,3}%|x-slow|slow|medium|fast|x-fast|default)$")


def _play_mp3(path: Path) -> None:
    mci = ctypes.windll.winmm.mciSendStringW
    buf = ctypes.create_unicode_buffer(256)
    alias = f"vlp{int(time.time() * 1000)}"
    if mci(f'open "{path}" type mpegvideo alias {alias}', buf, 255, 0):
        raise OSError("MCI không mở được mp3")
    try:
        if mci(f"play {alias} wait", buf, 255, 0):
            raise OSError("MCI không phát được mp3")
    finally:
        mci(f"close {alias}", buf, 255, 0)


def _synthesize(text: str, voice: str, rate: str, fmt) -> bytes:
    cfg = _speech_config()
    cfg.set_speech_synthesis_output_format(fmt)
    synth = speechsdk.SpeechSynthesizer(speech_config=cfg, audio_config=None)
    ssml = (
        "<speak version='1.0' xmlns='http://www.w3.org/2001/10/synthesis' xml:lang='en-US'>"
        f"<voice name='{escape(voice, {chr(39): '&apos;'})}'><prosody rate='{rate}'>{escape(text)}</prosody></voice></speak>"
    )
    res = synth.speak_ssml_async(ssml).get()
    if res.reason == speechsdk.ResultReason.Canceled:
        d = res.cancellation_details
        _raise_azure_error(d.error_code, d.error_details, "tts")
    return res.audio_data


def speak_impl(text: str, voice: str = "en-US-AndrewNeural", rate: str = "0%", play: bool = True) -> dict:
    text = text.strip()
    if not text:
        raise FriendlyError("text trống.")
    rate = rate.strip() or "0%"
    if not _RATE_RE.match(rate):
        raise FriendlyError('rate không hợp lệ. Dùng dạng "-15%", "0%", "+10%" hoặc slow/medium/fast.')
    data = _synthesize(text, voice, rate, speechsdk.SpeechSynthesisOutputFormat.Audio24Khz48KBitRateMonoMp3)
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower())[:40].strip("-") or "tts"
    mp3 = _day_dir("tts") / f"{_stamp()}-{slug}.mp3"
    mp3.write_bytes(data)
    played_by = None
    if play:
        try:
            _play_mp3(mp3)
            played_by = "mci-mp3"
        except Exception:
            # Máy thiếu bộ giải mã mp3: tổng hợp lại dạng WAV và phát bằng winsound.
            import winsound

            wav = mp3.with_suffix(".wav")
            wav.write_bytes(
                _synthesize(text, voice, rate, speechsdk.SpeechSynthesisOutputFormat.Riff24Khz16BitMonoPcm)
            )
            winsound.PlaySound(str(wav), winsound.SND_FILENAME)
            played_by = "winsound-wav"
    return {"spoken": text, "voice": voice, "rate": rate, "mp3": str(mp3), "played": played_by}


# ---------------------------------------------------------------- đăng ký tool MCP (async, chạy phần thân trong thread)
async def _call(fn, *args):
    try:
        return await anyio.to_thread.run_sync(lambda: fn(*args))
    except FriendlyError as e:
        return {"error": str(e)}
    except sd.PortAudioError as e:
        return {"error": f"Lỗi mic/loa (PortAudio): {e}"}


@mcp.tool()
async def check_mic(device: str = "") -> dict:
    """Thu thử 3 giây từ mic đang dùng (hoặc `device`: index/một phần tên) và báo mức âm lượng (dBFS);
    dò nhanh 1 giây các mic khác để biết mic nào có tín hiệu."""
    return await _call(check_mic_impl, device)


@mcp.tool()
async def set_mic(device: str) -> dict:
    """Chọn mic để thu (index hoặc một phần tên, vd "Camo"), lưu vào .env. Chuỗi rỗng = dùng mic mặc định Windows."""
    return await _call(set_mic_impl, device)


@mcp.tool()
async def record_and_assess(reference_text: str = "", max_seconds: int = 60) -> dict:
    """Thu âm từ mic mặc định (bíp = bắt đầu; tự dừng khi im ~2 giây hoặc hết max_seconds) rồi chấm phát âm bằng Azure.
    reference_text có -> chấm theo câu mẫu (scripted); để trống -> nói tự do (unscripted, dùng khi trả lời phỏng vấn).
    Trả về recognized_text, điểm câu (accuracy, fluency, completeness, prosody, pron_score), điểm từng từ và âm kém kèm IPA."""
    return await _call(record_and_assess_impl, reference_text, max_seconds)


@mcp.tool()
async def assess_file(path: str, reference_text: str = "") -> dict:
    """Chấm phát âm một file .wav có sẵn (đường dẫn tuyệt đối). Cùng định dạng kết quả với record_and_assess."""
    return await _call(assess_file_impl, path, reference_text)


@mcp.tool()
async def list_recent(n: int = 10) -> list[dict] | dict:
    """Liệt kê n lượt chấm gần nhất: thời gian, câu, điểm tổng."""
    return await _call(list_recent_impl, n)


@mcp.tool()
async def speak(text: str, voice: str = "en-US-AndrewNeural", rate: str = "0%") -> dict:
    """Đọc to câu tiếng Anh ra loa mặc định bằng Azure TTS và lưu mp3 vào recordings/<ngày>/tts/.
    rate: "0%" bình thường, "-10%"/"-15%" chậm lại khi luyện."""
    return await _call(speak_impl, text, voice, rate)


@mcp.tool()
async def list_voices() -> list[dict]:
    """Liệt kê vài giọng en-US neural (nam, nữ) để chọn cho speak."""
    return VOICES


if __name__ == "__main__":
    mcp.run()
