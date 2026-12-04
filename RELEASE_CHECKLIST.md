# Danh sách kiểm tra trước khi phát hành Project

Mã nguồn hiện cung cấp giao diện, chế độ portable và kịch bản tạo bộ cài Windows. Chỉ phát hành sau khi hoàn tất các mục dưới đây trên máy đích; không xem bản build của máy phát triển là xác nhận tương thích rộng.

## Quyền phân phối và thương hiệu

- Xác nhận quyền phân phối các gói Python, model Vosk, model/giọng Piper, font, logo và nội dung giao diện đi kèm.
- Rà soát tuân thủ LGPLv3/GPLv3 của PySide6 Community Edition hoặc sử dụng phương án giấy phép thương mại phù hợp với cách phân phối sản phẩm.
- Điền thông tin nhà phát hành, địa chỉ hỗ trợ, phiên bản, điều khoản sử dụng và chính sách quyền riêng tư.
- Ký số file cài đặt và ứng dụng Windows trước khi phân phối rộng; kiểm tra cảnh báo SmartScreen trên máy sạch.

## Kiểm tra sản phẩm trên máy sạch

- Cài và gỡ cài đặt bằng tài khoản người dùng chuẩn; thử đường dẫn có dấu và ổ đĩa không phải C:.
- Khởi chạy khi không có Internet; kiểm tra webcam, micro tự bật khi mở ứng dụng, Vosk/Whisper local, TTS và điều khiển chuột thật.
- Xác nhận sản phẩm hiện tại không có bàn phím nổi; kiểm tra đọc chính tả vào ô đang focus của ứng dụng ngoài.
- Kiểm tra LIVE mặc định khi khởi động, nút tắt micro, `ESC`, đóng băng con trỏ khi mất dấu và nhả chuột sau kéo-thả.
- Kiểm tra chế độ mắt/đầu bằng camera thật: căn tâm, rê gaze, click miệng, kéo-thả tùy chọn, thao tác phụ khi giữ miệng và tự ngắt khi rời khung hình; thử người dùng/ngồi/ánh sáng khác nhau.
- Thử camera 0–5, độ phân giải khác nhau, DPI Windows 100–200%, nhiều màn hình, ánh sáng yếu và nhiều thiết bị âm thanh.
- Xác nhận thiết lập và logs nằm trong `%LOCALAPPDATA%\MoLoi`, không cần quyền quản trị; kiểm tra dữ liệu người dùng còn nguyên sau khi cập nhật và gỡ cài đặt.
- Mời người dùng đại diện thử với sự đồng ý phù hợp; ghi lại lỗi truy cập và sửa trước phát hành.

## Phát hành

1. Chạy `build_windows.bat`, kiểm tra toàn bộ thư mục `dist\OfflineAAC`.
2. Cài Inno Setup trên máy build rồi chạy `build_installer.bat`.
3. Quét artifact theo quy trình bảo mật của đơn vị; ký số; tạo checksum và lưu mã nguồn/bản build tương ứng.
4. Phát hành kèm hướng dẫn cài, danh sách model cần có, quyền riêng tư, yêu cầu phần cứng, giới hạn tương thích và kênh báo lỗi.

Không quảng cáo ứng dụng là thiết bị y tế hoặc cam kết điều khiển chính xác với mọi người dùng/mọi máy tính khi chưa có đánh giá và chứng nhận phù hợp.
