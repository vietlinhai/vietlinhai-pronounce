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
- Menu trái (thu gọn được) theo kỹ năng: Trang chủ, Phỏng vấn (bộ câu hỏi đã lưu), Giao tiếp (Claude sinh câu hỏi theo chủ đề, có hỏi nối tiếp), Phát âm (Sổ từ phát âm, Cặp âm dễ nhầm, Nhại giọng), Cấu trúc câu (Sổ cấu trúc câu, Ôn tập), Nghe, Đọc to, Tiến độ, Lịch sử, Cài đặt (giọng, tốc độ, mic, hạn mức). URL có hash (`#/phong-van/buoi/12/3`) nên F5 không mất chỗ.
- Màn luyện: một câu một màn, chấm màu từng câu ở trên, thanh điều khiển dính đáy. Phím tắt: Space nói/dừng, ← → đổi câu, R nói lại. Nói lại thì giữ mọi lần (lần 1, lần 2...), tổng buổi lấy lần điểm cao nhất mỗi câu. Hết buổi có nút "Luyện lại các câu yếu" (câu dưới 80 hoặc chưa nói).
- Thu âm ngay trên trình duyệt (WAV 16 kHz mono), Azure chấm, Claude nhận xét chạy nền bằng `claude -p` (gói Max, tối đa 2 lệnh cùng lúc). Claude lỗi thì điểm Azure vẫn hiện, có nút thử lại.
- Điểm buổi hỏi đáp = 50% phát âm Azure + 50% ngôn ngữ Claude (ngữ pháp, từ vựng, nội dung). Các chế độ đọc theo câu mẫu (Nhại giọng, Cặp âm, Đọc to) chỉ tính phát âm; Nghe xem ở dưới.
- Câu trả lời mẫu: mỗi lượt Phỏng vấn/Giao tiếp, Claude trả thêm `model_answer` (câu trả lời hoàn hảo 60-110 từ, chỉ dùng dữ kiện trong `ho-so.md` ở gốc repo + ý anh nói). Kết quả hiện mục "Câu trả lời mẫu (tập nói theo)": nghe, nghe 0.85x, nút "Tập nói câu này" tạo buổi Nhại giọng (mỗi câu một màn) mở ở tab mới. Lượt chấm trước khi có tính năng: nút "Chấm lại để có câu trả lời mẫu" (chấm lại cả lượt, lỗi trong sổ thay chứ không nhân đôi). Sửa `ho-so.md` có hiệu lực ngay, không cần khởi động lại.
- Chấm ngữ pháp (sửa 2026-12): điểm ngữ pháp do code tính, không để Claude tự cho. Claude chỉ trả `mistakes` (lỗi ngữ pháp THẬT, mỗi lỗi có `severity`); grammar = 100 − (nặng 15, vừa 8, nhẹ 3 mỗi lỗi), thấp nhất 20, không lỗi = 100. Gợi ý nói hay hơn nằm ở `style_tips` (không trừ điểm). Từ vựng và nội dung cũng không để Claude cho số: Claude đánh dấu (từ sai nghĩa, từ gượng, câu quá đơn giản; trả lời thẳng/một phần/lạc đề, có ví dụ, đủ ý) rồi code tính điểm (rê chuột vào điểm để xem công thức), vì Claude tự cho số thì cùng một câu lệch tới 25 điểm giữa các lần chấm. `corrected` chỉ sửa đúng các lỗi, giữ cách nói của anh; không lỗi thì giống hệt câu anh nói và app hiện "Câu này đúng ngữ pháp". Chữ Azure nghe nhầm ("Cloud" thay "Claude") Claude ghi vào `misheard` [{heard, likely}], không tính lỗi; app gợi ý tên riêng cho Azure bằng PhraseListGrammar (danh sách mặc định trong `azure_core.DEFAULT_PHRASES` + tên riêng đoán từ `ho-so.md` + danh sách anh sửa trong Cài đặt, lưu ở `data/phrases.txt`) và gửi Claude các từ Azure nhận dạng kém (độ tin cậy dưới 0,6 hoặc điểm chính xác dưới 50). Nói lại cùng câu hỏi: server tự gửi kèm câu `corrected` và lỗi lần trước; code tính độ giống, nếu câu mới khớp câu đã sửa thì không lỗi và không gợi ý câu khác; kết quả có mục "So với lần nói trước" (điểm tăng giảm, lỗi đã sửa được, lỗi còn lại). Nút "Nói lại câu đã sửa" và "Tập nói câu này" chấm Azure theo câu mẫu (scripted), ngữ pháp mặc định 100, không gọi Claude, lượt nói lại câu đã sửa không tính vào điểm buổi. Cài đặt có nút "Tính lại điểm ngữ pháp các lượt cũ theo cách mới" (tính từ `mistakes` đã lưu; lượt chỉ có `errors` coi mỗi lỗi là vừa). Kiểm tra: `.venv\Scripts\python.exe webapp\grammar_test.py` (Claude và Azure thật, mỗi bài 3 lần).
- Sổ cấu trúc câu: mỗi câu trả lời Phỏng vấn/Giao tiếp, Claude trả thêm danh sách lỗi (câu sai, câu đúng, công thức, `pattern_key`, nhóm lỗi, giải thích, 2 ví dụ, mức nặng/vừa/nhẹ) và app tự ghi vào bảng `grammar_patterns` + `grammar_mistakes`. Cùng `pattern_key` thì gộp (Claude được gửi danh sách khoá đã có để dùng lại). Cấu trúc đã Thuộc mà nói sai lại thì về Đang học, ôn ngay hôm nay. Lọc theo ngày, chủ đề, nhóm lỗi, trạng thái, tìm kiếm; bấm thẻ xem giải thích, ví dụ (nghe được), các lần nói sai (nghe lại giọng mình). Câu trả lời cũ chấm trước khi có sổ (claude chưa có khoá `mistakes`) hiện thẻ "Có N câu trả lời cũ chưa đưa vào sổ": bấm Nạp vào sổ thì Claude phân tích lại chạy nền (tối đa 2 câu cùng lúc, có thanh tiến độ), lỗi ghi đúng ngày giờ và chủ đề gốc, điểm cũ giữ nguyên; không tự chạy lúc khởi động. Tổng kết buổi hỏi đáp: mục lỗi ngữ pháp lặp lại lấy từ sổ, mỗi lỗi có link mở thẻ. Mở tổng kết của buổi bỏ dở mà đã có lượt nói thì tự tổng kết.
- Ôn tập: mặc định 10 cấu trúc đến hạn (lỗi nặng, mắc nhiều trước). Đổi kiểu bài theo số lần đã ôn: nói lại câu đúng (Azure chấm theo câu mẫu, đủ từ và không chèn từ lạ), dịch nói từ câu tiếng Việt, tự đặt câu (Claude chấm). Đạt = đúng cấu trúc + phát âm ≥ 70: ôn lại sau 1, 3, 7, 14, 30 ngày; sai về 1 ngày; đạt 4 ngày khác nhau liên tiếp là Thuộc. Chỉ lần nói đầu mỗi câu trong buổi mới đổi lịch.
- Sổ từ phát âm: mọi lượt nói (trừ buổi luyện chính Sổ từ), từ nào Azure chấm độ chính xác < 70 hoặc báo Mispronunciation thì tự ghi vào bảng `pron_words` + `pron_word_events` (số lần sai, âm sai kèm cờ âm cuối, câu đã nói, điểm). Bỏ từ dưới 3 chữ cái, âm đệm, tên riêng (viết hoa giữa câu); Claude tra một lần IPA, âm tiết, nghĩa, mẹo, câu ví dụ, từ nào Claude bảo không phải từ thật thì đánh dấu bỏ qua. Lần đầu chạy bản này app tự ghi các từ sai trong lịch sử cũ.
- Luyện một từ: đọc từ đơn (Azure chấm theo câu mẫu là chính từ đó, tô màu từng âm IPA, "anh đọc giống /s/, cần đọc /θ/" khi Azure trả âm nghe ra), nghe mẫu 1x / 0.7x / từng âm tiết, rồi đọc từ trong câu (câu Claude viết, chưa có thì câu anh từng nói). Mỗi buổi một lượt mỗi từ: từ đơn đạt ≥ 85 (đọc lại thoải mái) rồi lần đầu đọc câu, từ trong câu ≥ 85 là đạt; dưới 85 thì app cắt riêng đoạn wav của từ đó (đệm 0,15 giây) chấm lại, nếu trong câu Azure cho mọi âm cùng một điểm (không tách được âm) mà đoạn tách ≥ 85 thì cũng đạt (`passed_by = "clip"`); điểm tách lưu ở cột `pron_word_events.clip_score`. Đạt 3 lượt liên tiếp ở ít nhất 2 ngày khác nhau là Đã đúng; lượt chưa đạt về 0; luyện nói mà sai lại thì mở lại Cần luyện. Trang chủ hiện "Từ cần luyện hôm nay" (chưa Đã đúng, hôm nay chưa đạt lượt nào).
- Luyện từ không tự chuyển: đạt thì app chỉ báo và đứng yên, anh bấm → khi muốn sang (bước 1 → bước 2 cùng từ → từ sau → tổng kết). Nút sang tiếp nổi bật khi bước đã đạt; dòng "Đạt N/3 lần trong buổi" chỉ để tự biết, không chặn. Thanh dưới có cả Nghe mẫu (M) và Nghe lại tôi đọc (P); dưới kết quả là danh sách các lần đọc của bước (▶ nghe từng lần, bấm dòng xem điểm từng âm) và nút So sánh (mẫu, nghỉ 0,5 giây, rồi giọng anh).
- Nghe (chép chính tả): chọn chủ đề và độ khó, Claude soạn 10 câu, ưu tiên cấu trúc đang học trong Sổ cấu trúc câu và từ cần luyện trong Sổ từ phát âm. Mỗi câu: Azure đọc (nghe lại, nghe chậm 0.7x), câu bị giấu, anh gõ lại rồi Enter. App so từng từ (bỏ hoa thường, dấu câu): xanh đúng, đỏ gõ sai (rê chuột xem anh gõ gì), gạch ngang thiếu, viền đứt thừa; điểm chép = số từ đúng / số từ (lấy số lớn hơn giữa câu gốc và câu gõ). Mỗi câu chỉ kiểm tra một lần (kiểm tra xong là lộ câu), lưu thành lượt `status='dict'` không ghi âm. Kiểm tra xong mới bấm mic nói lại được (Azure chấm theo câu mẫu). Điểm câu = trung bình điểm chép và điểm nói lại; điểm buổi = trung bình các câu.
- Đọc to: dán đoạn văn (LinkedIn, email, kịch bản video...) hoặc để Claude soạn theo chủ đề, loại văn bản, độ khó. App chia câu theo xuống dòng và dấu . ! ?; anh đọc từng câu, Azure chấm theo câu mẫu có miscue (bỏ sót, đọc sai, đọc thêm). Cả đoạn hiện dưới câu đang đọc, câu đã đọc tô màu từng từ theo lần tốt nhất, bấm câu để chuyển. Tổng kết: điểm, tốc độ đọc (tổng số từ / tổng thời gian nói, lấy từ số từ/phút Azure đo mỗi câu), đoạn văn tô màu, các từ đọc sai (đã tự vào Sổ từ phát âm như mọi lượt nói).
- Tiến độ (`#/tien-do/tuan/2026-12-07`, F5 giữ chỗ): xem theo Tuần / Tháng / Quý / Năm, nút ‹ › lùi tới một kỳ, nút Hôm nay. 4 thẻ: ngày có luyện, lượt nói (so với kỳ trước), phát âm TB (kèm điểm phụ Azure yếu nhất), ngôn ngữ TB. Biểu đồ cột chồng lượt nói theo 4 nhóm kỹ năng (Phỏng vấn, Giao tiếp, Đọc to/Nhại giọng/Nghe, Luyện sửa lỗi; bảng ánh xạ chế độ → nhóm là `SKILL_OF` trong app.py), donut tỷ lệ, đường điểm TB (ngày không luyện bỏ qua), thẻ Cần luyện lại (cấu trúc hay sai, từ đọc sai, nút mở bài ôn), Nhật ký từng ngày / tuần / tháng (bấm dòng xem các buổi, bấm buổi mở tổng kết). Lượt nói = lượt có điểm Azure (bỏ lượt hỏng, quá ngắn). Biểu đồ ECharts chạy offline (`static/vendor`, `static/charts.js` chép từ dashboard Company OS), font Be Vietnam Pro / JetBrains Mono ở `static/fonts`. Test: `.venv\Scripts\python.exe webapp\progress_test.py` (DB tạm, không tốn Azure). Bảng `week_notes` của bản cũ (nhận xét tuần) vẫn giữ dữ liệu nhưng không còn dùng.
- Góc phải trên: số phút chấm và ký tự đọc đã dùng trong tháng so với hạn mức F0. TTS lưu cache ở `data/tts-cache/` nên nghe lại không tốn hạn mức.
- Dữ liệu: `data/pronounce.db` (SQLite), bản ghi trong `recordings\YYYY-MM-DD\web-*.wav`. Cả hai không đưa lên git.
- Code: `webapp/` (`app.py` Starlette, `azure_core.py`, `db.py`, `claude_cli.py`, `static/index.html` + `app.css` (design system: biến màu, card, nút, vòng điểm...) + `app.js`). Tự kiểm tra backend không cần mic: `.venv\Scripts\python.exe webapp\selftest.py`.
