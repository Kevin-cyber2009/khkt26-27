# Tùy chọn Whisper ngoại tuyến

Ứng dụng giữ Vosk làm mặc định. Trong hàng điều khiển trên cùng, chọn **Whisper · so sánh** để đổi engine; nếu micro đang bật, ứng dụng dừng luồng Vosk trước rồi mới mở Whisper. Nhận dạng chạy trong worker nền, chốt câu sau khoảng lặng và không gửi âm thanh ra mạng.

## Cài engine

Trong PowerShell tại thư mục dự án:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-whisper.txt
```

Đặt model Whisper đã chuyển sang định dạng **CTranslate2** tại `models/whisper-small-ct2`. Có thể dùng model đa ngôn ngữ `Systran/faster-whisper-small`; lấy model trước khi dùng ngoại tuyến và chép toàn bộ thư mục model vào vị trí trên. Model phải có các tệp cấu hình/tokenizer và trọng số CTranslate2 (thường có `model.bin`, `config.json`, `tokenizer.json`, `vocabulary.json`).

Không dùng trực tiếp thư mục Vosk hoặc tệp `ggml-*.bin` của whisper.cpp. Engine được khởi tạo bằng đường dẫn thư mục local và `local_files_only=True`; nếu thiếu thư viện/model, trạng thái sẽ báo rõ và Vosk vẫn dùng được.

## So sánh công bằng

Chọn cùng một micro, nói cùng các câu trong cùng điều kiện, chờ kết quả mỗi lượt rồi ghi lại câu định nói và dòng **Lời nói** trong nhật ký. Đợi trạng thái đo tiếng nền hoàn tất trước khi nói. Whisper thường cần chờ hết câu/khoảng lặng và dùng CPU/RAM nhiều hơn Vosk. Bộ lọc tiếng nói yêu cầu âm thanh vượt ngưỡng liên tục, sau đó còn qua VAD và bộ lọc độ tin cậy để hạn chế tự sinh câu trên tiếng nền. Nếu giọng nhỏ bị bỏ qua, hạ `vad_rms_threshold` (thử `0.018`); nếu tiếng nền vẫn bị nhận, tăng lên (thử `0.035`). Điều chỉnh `vad_silence_sec` nếu câu bị cắt/chờ lâu, hoặc `cpu_threads` nếu máy bị tải cao.
