# Project

Giao diện desktop dùng **PySide6 / Qt Widgets**, tập trung vào webcam, trạng thái nhận diện và các thao tác điều khiển máy tính. Nhận diện và điều khiển chạy cục bộ.

Ứng dụng Windows hỗ trợ giao tiếp và truy cập máy tính bằng webcam, cử chỉ tay, điều khiển đầu–mắt–miệng và giọng nói ngoại tuyến. Nhận diện cử chỉ dùng landmarks MediaPipe cùng luật hình học; không thu thập dữ liệu để huấn luyện mô hình và không gọi API mạng.

## Dành cho người dùng

### Cài đặt và mở ứng dụng

Chạy `dist/OfflineAAC/Bat dau AAC.bat` hoặc `dist/OfflineAAC/OfflineAAC.exe`. Lần đầu mở, chọn webcam đang dùng, đưa tay vào khung hình và kiểm tra nhãn nhận diện. Nhấn **Hiệu chỉnh tay · 5 giây** để cá nhân hóa ngưỡng cử chỉ. Micro tự nghe khi app mở; có thể tạm dừng bằng nút micro.

### Giao tiếp và điều khiển

- **Hạn chế vận động:** rê lòng bàn tay để điều khiển con trỏ; giữ cử chỉ ổn định để kích hoạt hành động. Thanh tiến trình dưới camera cho biết thời gian giữ.
- Cử chỉ tay hiện dùng cho rê trỏ, click trái/phải, nháy đúp, cuộn và kéo/thả theo cấu hình. Nắm tay không tạm khóa; giơ ngón cái không đọc trạng thái; ba ngón không đổi kênh. Dùng ESC để dừng khẩn cấp; chọn kênh bằng danh sách trên giao diện.
- **Không dùng được tay:** chọn **Quay đầu & há miệng**, bấm **Căn chỉnh hướng đầu** rồi nhìn thẳng, thả lỏng. Quay/ngẩng/cúi đầu để rê trỏ. Chỉnh **Độ nhạy quay đầu** và **Chống rung** trong thẻ **Điều khiển máy tính**. Há miệng ngắn rồi khép để click trái; nháy một mắt có chủ đích và giữ khoảng `wink_hold_sec` để click phải. Chớp hai mắt tự nhiên hoặc nháy quá nhanh không kích hoạt.
- Nghiêng đầu sang trái/phải để cuộn lên/xuống theo nhịp. Có thể đổi bên cuộn lên trong thẻ **Điều khiển máy tính** nếu hình webcam bị lật. Giữ nghiêng đủ `head_gesture_hold_sec` để bắt đầu cuộn; khi giữ, cuộn lặp theo `head_scroll_repeat_sec`; trở về giữa để dừng. Giữ há miệng khoảng `mouth_drag_hold_sec` để bắt đầu kéo, há giữ lần nữa để thả. Kéo/thả có tiếng báo và đọc xác nhận.
- Tùy chọn **Giữ nhìn để chọn** bật chọn một lần sau khi nhìn ổn định trên một nút đủ thời gian dwell. Nếu tắt, dùng há miệng hoặc lệnh thoại làm tín hiệu chọn.
- **Khiếm thị:** bật **Đọc tên nút/ứng dụng**; ứng dụng đọc tên/loại nút, ô nhập, mục menu và cửa sổ dưới con trỏ bằng Windows UI Automation cục bộ. Giữ con trỏ ổn định khoảng 0,65 giây; có giãn cách và chống lặp. Nếu ứng dụng đích không cung cấp tên trợ năng, ứng dụng báo không đọc được mục và thử đọc tên cửa sổ thay thế.
- Tinh chỉnh vùng điều khiển, độ nhạy và tốc độ theo tay trong **Cài đặt & Kỹ thuật**. Các lựa chọn được lưu cục bộ.

### Nghe thử và chỉnh con trỏ bằng đầu

- Bật **Nghe thử · không chạy lệnh** cạnh công tắc micro để xem nguyên văn câu Vosk/Whisper nhận được. Trong lúc này app không mở ứng dụng, click, cuộn hay gửi chữ ra ngoài; tắt nghe thử để quay lại xử lý lệnh bình thường.
- Trạng thái micro giải thích các trường hợp thường gặp: chưa phát hiện tiếng nói rõ, câu quá ngắn/yếu, Whisper bỏ kết quả vì giống tiếng nền hoặc độ tin cậy thấp. Whisper có VAD theo khoảng lặng và noise gate nhẹ cục bộ; đây không phải khử ồn phòng thu. Chọn đúng micro, giảm tiếng TV/quạt và đặt micro gần miệng vẫn giúp nhiều nhất.
- Với đầu, dùng **Căn chỉnh hướng đầu**, nhìn thẳng và giữ yên đến khi đủ 12 khung hình. Chỉnh **Độ nhạy quay đầu**, **Chống rung** và **Vùng chống rung** ngay trong giao diện; vùng chống rung lớn hơn giảm trôi nhưng có thể khiến con trỏ chậm bắt đầu di chuyển.
- Khi landmark khuôn mặt bất thường hoặc mất dấu, app giữ nguyên con trỏ, nhả chuột đang giữ và khóa click/dwell cho tới khi nhận lại tín hiệu ổn định. Phiên LIVE vẫn bật; nói **“tắt chuột thật”** để chuyển sang thử nghiệm hoặc **“bật chuột thật”** để bật lại. `ESC` luôn dừng khẩn cấp hoàn toàn.
- Bật **Đọc tên nút/ứng dụng** để nghe mục sau khi rê ổn định. Nếu Windows/ứng dụng không đưa tên mục qua trợ năng, app sẽ báo không đọc được mục và cố đọc tên cửa sổ thay thế. Một số nội dung canvas, video hoặc giao diện tùy biến không có nhãn để đọc.

Ngưỡng đầu, mắt và miệng trong `gaze_control` có thể tinh chỉnh: `gaze_smoothing`, `gaze_deadzone`, `gaze_sensitivity`, `eye_closed_ear`, `eye_open_ear`, `wink_hold_sec`, `eye_cooldown_sec`, `head_tilt_threshold`, `head_gesture_hold_sec`, `head_scroll_repeat_sec`, `mouth_hold_sec`, `mouth_drag_hold_sec`, `cooldown_sec`. Mất theo dõi không tắt LIVE; hệ thống giữ con trỏ đứng yên và tiếp tục khi nhận lại mặt/tay. `ESC` vẫn dừng khẩn cấp ở mọi chế độ.

### Điều khiển máy tính thật

Ứng dụng có các lớp điều khiển bằng tay, đầu–mắt–miệng và lệnh thoại. Có thể rê con trỏ, click trái/phải, nháy đúp, cuộn, kéo–thả, chuyển cửa sổ và mở ứng dụng/trang web đã cấu hình. Hãy dùng **TẤT CHUỘT WINDOWS THẬT** hoặc `ESC` để ngắt khẩn cấp.

### Lệnh thoại

Chọn **Lệnh thoại** để nói lệnh; chọn **Đọc chính tả** để gửi câu nói vào ứng dụng Windows đang focus. Giao diện không còn thẻ giao tiếp hay bàn phím trên màn hình/bàn phím nổi.

Trong chế độ tay/đầu, có thể nói **“tắt chuột thật”** hoặc **“bật chuột thật”** để đổi LIVE mà không cần chạm nút; micro vẫn nghe sau lệnh tắt chuột. Sau khi nhấn `ESC`, cần bật lại bằng nút giao diện vì ESC cũng dừng micro.

Ứng dụng hiện **không tự chạy cùng Windows**. Muốn tự mở khi đăng nhập, tạo shortcut của `OfflineAAC.exe` hoặc `Bat dau AAC.bat`, nhấn `Win+R`, nhập `shell:startup`, rồi đặt shortcut vào thư mục Startup của tài khoản Windows.

Whisper và Vosk chạy cục bộ nếu model đã có trên máy. Chọn bộ nhận dạng và thiết bị micro trên thanh trên; model Whisper có thể đặt tại `models/whisper-small-ct2`. Hướng dẫn cài đặt nằm trong [WHISPER_SETUP.md](WHISPER_SETUP.md).

### Lệnh thoại bổ sung

Micro tự bật khi mở app. Khi đang ở chế độ tay hoặc đầu, micro chỉ nhận lệnh mở đích đã cấu hình và tắt máy; lời nói tự do không bị đưa đi gõ. Chọn kênh điều khiển bằng danh sách trên giao diện. Lệnh **“dừng gõ”** vẫn chuyển từ đọc chính tả về lệnh thoại.

Các lệnh mới gồm **“mở Zalo”**, **“mở Messenger”**, **“mở Facebook”**, **“tìm danh bạ”**, **“vào ô gửi tin nhắn”** và **“thanh tìm kiếm”**. Lệnh tìm kiếm và soạn tin chuyển sang đọc chính tả; với ứng dụng nhắn tin, hãy mở đúng cuộc trò chuyện trước. Phím focus ô gửi tin nhắn mặc định là `Tab`, có thể đổi trong `speech.voice_shortcuts.message_focus` vì thứ tự focus thay đổi tùy ứng dụng.

Lệnh **“tắt máy”** chỉ đặt yêu cầu chờ xác nhận trong 20 giây. Nói chính xác **“xác nhận tắt máy”** để lên lịch tắt Windows sau 30 giây; nói **“hủy tắt máy”** trong thời gian chờ để hủy. Nếu chưa ở chế độ điều khiển thật, thao tác chỉ được mô phỏng.

Lệnh **“hủy”** cũng hủy xác nhận/lịch tắt máy đang chờ; nếu đang đọc chính tả thì dừng đọc chính tả và quay về lệnh thoại. App dò Zalo trong các thư mục cài đặt thường gặp và thông tin cài đặt Windows; nếu bản Zalo trên máy nằm ở nơi khác, cấu hình đường dẫn `speech.voice_open_targets.zalo.path` trong thiết lập người dùng.

