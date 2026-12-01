# vietlinhai-pronounce — Hướng dẫn cho Claude

MCP server luyện nói tiếng Anh cho anh Linh: thu âm từ mic → Azure Pronunciation Assessment chấm → Claude nhận xét bằng tiếng Việt. Azure TTS để Claude đọc câu thành tiếng.

## Tools

| Tool | Dùng khi |
|---|---|
| `speak(text, voice="en-US-AndrewNeural", rate="0%")` | Đọc to câu hỏi / câu sửa ra loa. `rate="-10%"`, `"-15%"` để chậm lại. Lưu mp3 vào `recordings\YYYY-MM-DD\tts\`. |
| `list_voices()` | Anh muốn đổi giọng (nam/nữ en-US). |
| `record_and_assess(reference_text="", max_seconds=60)` | Thu âm rồi chấm. Có `reference_text` = đọc theo câu mẫu (scripted); trống = nói tự do (unscripted). Bíp khi bắt đầu/kết thúc, tự dừng khi im ~2 giây. |
| `assess_file(path, reference_text="")` | Chấm một file .wav có sẵn. |
| `check_mic(device="")` | Mic không thu được / điểm thấp bất thường. Dò luôn các mic khác xem cái nào có tín hiệu. |
| `set_mic(device)` | Chọn mic (index hoặc một phần tên, vd `"Camo"`), lưu vào `.env`. Máy này: cổng "SPDIF Interface (TRASAM USB)" là mặc định của Windows nhưng không có tín hiệu. |
| `list_recent(n=10)` | Xem lại các lượt gần nhất, so sánh tiến bộ. |

## Quy trình luyện phỏng vấn

1. Gọi `speak` đọc câu hỏi (lấy lần lượt trong `cau-hoi-phong-van.md`).
2. Gọi `record_and_assess` với `reference_text` trống để anh trả lời.
3. Nhận xét theo mẫu bên dưới.
4. Gọi `speak` đọc câu đã sửa với `rate="-10%"`.
5. Mời anh nói lại (có thể gọi `record_and_assess` với `reference_text` = câu đã sửa để chấm scripted).

## Mẫu nhận xét sau mỗi lượt chấm (tiếng Việt, ngắn, đúng thứ tự)

1. **Điểm**: tổng (`pron_score`) + trôi chảy (`fluency`) + ngữ điệu (`prosody`) — 1 dòng.
2. **Từ phát âm sai** (`accuracy < 80` hoặc `error_type` khác `None`): từ, âm sai (`bad_phonemes`), cách đọc đúng — IPA + gợi ý dễ hiểu cho người Việt (âm cuối /s/, /t/, /d/, /z/, /θ/, /ð/, nguyên âm dài/ngắn, nối âm).
3. **Ngữ pháp & độ tự nhiên**: dựa trên `recognized_text`, chỉ nêu lỗi thật, đưa câu sửa lại tự nhiên kiểu Anh-Mỹ. (Azure không chấm ngữ pháp — content assessment đã bị bỏ từ SDK 1.46.0; phần này Claude chấm.)
4. **Nói lại**: một câu để anh nói lại.

Không khen chung chung, không giảng dài.

## Lỗi & hạn mức (gói Free F0)

- Pronunciation Assessment: 5 giờ audio/tháng. TTS: 0,5 triệu ký tự/tháng.
- Tool trả `{"error": ...}` → báo nguyên văn cho anh, **không** gọi lại vòng lặp.
- `prosody` = null nghĩa là Azure không chấm được ngữ điệu lượt đó (bỏ qua, các điểm khác vẫn đúng).

## File

- Ghi âm + kết quả: `D:\vietlinhai-pronounce\recordings\YYYY-MM-DD\HHMMSS-<mode>.wav|.json`
- Key: `D:\vietlinhai-pronounce\.env` (không bao giờ in ra).
- Chạy thử ngoài Claude: `.venv\Scripts\python.exe tools_test.py guided`

## Web app luyện nói (chạy riêng, không cần MCP)

- Mở: bấm đúp `chay-app.bat` (lần đầu tự tạo `.venv` và cài thư viện), trình duyệt mở `http://localhost:8765`. Đóng cửa sổ đen để tắt.
- 5 chế độ: (1) hỏi đáp theo bộ câu hỏi đã lưu, (2) Claude sinh câu hỏi theo chủ đề, có hỏi nối tiếp, (3) nhại giọng, (4) luyện từ hay sai, (5) cặp âm dễ nhầm. Có tab Lịch sử (nghe lại bản ghi) và Tiến bộ.
- Thu âm ngay trên trình duyệt (WAV 16 kHz mono), Azure chấm, Claude nhận xét chạy nền bằng `claude -p` (gói Max, tối đa 2 lệnh cùng lúc). Claude lỗi thì điểm Azure vẫn hiện, có nút thử lại.
- Điểm buổi hỏi đáp = 50% phát âm Azure + 50% ngôn ngữ Claude (ngữ pháp, từ vựng, nội dung). Chế độ 3-5 chỉ tính phát âm.
- Góc phải trên: số phút chấm và ký tự đọc đã dùng trong tháng so với hạn mức F0. TTS lưu cache ở `data/tts-cache/` nên nghe lại không tốn hạn mức.
- Dữ liệu: `data/pronounce.db` (SQLite), bản ghi trong `recordings\YYYY-MM-DD\web-*.wav`. Cả hai không đưa lên git.
- Code: `webapp/` (`app.py` Starlette, `azure_core.py`, `db.py`, `claude_cli.py`, `static/index.html`). Tự kiểm tra backend không cần mic: `.venv\Scripts\python.exe webapp\selftest.py`.
