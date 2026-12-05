"""Build a local evidence ZIP and an Excel workbook for real user testing.

No network access is used. Measurement sheets are intentionally blank; the
workbook contains test procedures and formulas, not fabricated observations.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import random
import shutil
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Iterable
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "data" / "research_evidence"
OUT = ROOT / "data" / "Project_Minh_chung_nghien_cuu.zip"

TEST_CASES = [
    ("SYS-01", "Khởi động", "Mở ứng dụng khi webcam tắt", "Ứng dụng mở, báo webcam không sẵn sàng, không crash", "Bật app khi camera bị tắt hoặc đang được ứng dụng khác giữ"),
    ("SYS-02", "Khởi động", "Khởi động khi thiếu model Vosk", "UI vẫn chạy; trạng thái Vosk báo thiếu model rõ ràng", "Đổi tạm model path sang thư mục không tồn tại rồi khởi động"),
    ("SYS-03", "Khởi động", "Khởi động khi thiếu TTS", "UI vẫn chạy; báo TTS không sẵn sàng, không crash", "Tắt/thiếu engine TTS và thử đọc một câu"),
    ("SAFE-01", "An toàn", "Chạy thử ở DRY-RUN", "Không phát sinh thao tác chuột/phím Windows thật", "Thực hiện di chuyển/click; kiểm tra trạng thái và nhật ký"),
    ("SAFE-02", "An toàn", "Dừng khẩn cấp bằng ESC", "Ngừng điều khiển; thả nút chuột đang giữ; trở về trạng thái an toàn", "Bắt đầu kéo thử rồi nhấn ESC"),
    ("SAFE-03", "An toàn", "Mất dấu mặt trong chế độ đầu", "Tự ngắt điều khiển thật sau thời hạn cấu hình", "Bật LIVE có xác nhận, che camera, quan sát trạng thái; thử trong môi trường an toàn"),
    ("SAFE-04", "An toàn", "Mất dấu tay trong chế độ tay", "Tự ngắt hoặc bỏ lệnh sau thời hạn cấu hình", "Bật LIVE có xác nhận; đưa tay khỏi khung"),
    ("HAND-01", "Cử chỉ tay", "Rê bàn tay", "Con trỏ ảo/Windows đi theo tay theo cấu hình và bộ lọc", "Di chuyển lòng bàn tay trái-phải, lên-xuống; ghi độ trễ"),
    ("HAND-02", "Cử chỉ tay", "Gập ngón trỏ INDEX_CURL", "Nhận đúng cử chỉ ổn định và phát click trái theo cấu hình", "Giữ đủ hold_sec; ghi nhãn thô/ổn định và hành động"),
    ("HAND-03", "Cử chỉ tay", "Gập ngón giữa MIDDLE_CURL", "Phát click phải nếu ánh xạ đang bật", "Giữ đủ hold_sec; quan sát cooldown"),
    ("HAND-04", "Cử chỉ tay", "Cụp ngón cái THUMB_CURL", "Phát double-click/Enter theo ánh xạ hiện hành", "Giữ đủ hold_sec; xác nhận đúng một lần"),
    ("HAND-05", "Cử chỉ tay", "FIST rồi OPEN_PALM", "FIST bắt đầu kéo; OPEN_PALM nhả chuột", "Thử DRY-RUN trước; quan sát trạng thái giữ/nhả"),
    ("HAND-06", "Cử chỉ tay", "POINT_INDEX và VICTORY", "Thực hiện điều hướng/cuộn đúng ánh xạ cấu hình", "Giữ từng cử chỉ; ghi hành động thực tế"),
    ("HAND-07", "Cử chỉ tay", "THUMB_UP", "Đọc nội dung hiện tại qua TTS nếu TTS sẵn sàng", "Chọn một nội dung thử không riêng tư; làm cử chỉ"),
    ("HAND-08", "Cử chỉ tay", "Ba ngón chuyển lớp", "Chuyển đúng lớp thao tác nếu được cấu hình", "Giữ cử chỉ và xác nhận lớp mới"),
    ("FACE-01", "Đầu/mặt", "Quay đầu trái-phải", "Con trỏ di chuyển theo hướng và vùng điều khiển cấu hình", "Hiệu chỉnh tâm trước; ghi yaw/pitch và vị trí con trỏ"),
    ("FACE-02", "Đầu/mặt", "Ngẩng-cúi đầu", "Con trỏ đi theo trục dọc mượt, không trôi khi đứng yên", "Giữ tư thế trung tâm rồi di chuyển từng hướng"),
    ("FACE-03", "Đầu/mặt", "Há miệng ngắn", "Kích hoạt click trái nếu ngưỡng/cooldown đạt", "Không nói; há ngắn có chủ đích, ghi MAR và sự kiện"),
    ("FACE-04", "Đầu/mặt", "Nháy mắt có chủ đích", "Click phải nếu thời lượng/ngưỡng đạt", "So sánh chớp tự nhiên với nháy giữ theo cấu hình"),
    ("FACE-05", "Đầu/mặt", "Nghiêng đầu trái/phải", "Cuộn lên/xuống đúng chiều cấu hình", "Thử mỗi hướng 5 lượt, nghỉ giữa các lượt"),
    ("FACE-06", "Đầu/mặt", "Mất theo dõi khuôn mặt", "Không phát click; tự ngắt theo timeout khi LIVE", "Che mặt khỏi camera trong thời gian ngắn"),
    ("VOICE-01", "Lệnh thoại", "Mở Google", "Ở DRY-RUN chỉ mô phỏng; ở LIVE mở URL sau xác nhận", "Nói alias cài đặt; ghi transcript và kết quả"),
    ("VOICE-02", "Lệnh thoại", "Mở YouTube", "Nhận đúng mục tiêu, không mở nhầm trang", "Nói từng alias cấu hình trong phòng yên tĩnh"),
    ("VOICE-03", "Lệnh thoại", "Mở ứng dụng local", "Mở đúng app nếu được cấu hình và có sẵn", "Thử Notepad/Calculator; ghi lỗi nếu app không có"),
    ("VOICE-04", "Lệnh thoại", "Thanh tìm kiếm/địa chỉ", "Focus đúng ô; chuyển sang nhập chính tả nếu được hỗ trợ", "Nói lệnh rồi đọc một từ khóa ngắn"),
    ("VOICE-05", "Lệnh thoại", "Dictation tiếng Việt", "Văn bản transcript được đưa đúng nơi; giữ dấu tiếng Việt", "Đọc cùng một câu mẫu 5 lần; lưu transcript thực tế"),
    ("VOICE-06", "Lệnh thoại", "Câu không khớp lệnh", "Không thực thi lệnh gần giống; báo chưa nhận ra", "Đọc câu ngoài danh sách lệnh"),
    ("VOICE-07", "Lệnh thoại", "TTS phát rồi micro nghe lại", "Micro được tạm chặn/giãn cách để giảm tự nhận tiếng TTS", "Bật phản hồi thoại; kiểm tra transcript trong lúc TTS"),
    ("VOICE-08", "Lệnh thoại", "Tạm dừng/tiếp tục micro", "Trạng thái nghe đổi rõ; không crash", "Dùng nút hoặc câu lệnh hỗ trợ"),
    ("UI-01", "Giao diện", "Chuyển giữa các lớp/chế độ", "Hiển thị đúng chế độ; giải phóng trạng thái kéo trước khi đổi", "Đổi qua từng chế độ khi không giữ chuột"),
    ("UI-02", "Giao diện", "Đọc dẫn đường", "Đọc tên mục có giới hạn lặp, không chồng nhiều câu", "Rê qua vài nút/thẻ; ghi số lần đọc"),
    ("PERF-01", "Hiệu năng", "Benchmark phiên chạy", "CSV có FPS/frame_ms/latency/mode; thiếu psutil thì vẫn ghi phần còn lại", "Chạy 60 giây; lưu tên file benchmark"),
    ("DATA-01", "Dữ liệu", "Lưu và đối chiếu kết quả", "Mỗi lượt có nhãn kỳ vọng, dự đoán, đúng/sai, độ trễ và điều kiện", "Ghi vào sheet Luot_test; đối chiếu bản ghi gốc"),
]

DEVELOPMENT_LOG = [
    ["2026-08-22", "Giai đoạn ý tưởng (theo nhật ký/ảnh người dùng cung cấp)", "Chọn đề tài, xác định bài toán và phạm vi", "Nhật ký được cung cấp mô tả đối tượng và ba nhóm chức năng ban đầu.", "Nhật ký/ảnh do người dùng cung cấp; cần đối chiếu bản gốc", "Nhóm xác nhận ngày, người tham gia và biên bản gốc trước khi nộp."],
    ["2026-08-29", "Giai đoạn nghiên cứu (theo nhật ký/ảnh người dùng cung cấp)", "So sánh MediaPipe, Vosk, TTS ngoại tuyến và phần mềm trợ năng", "Nhật ký được cung cấp ghi nhận lựa chọn hướng chạy cục bộ, không huấn luyện.", "Nhật ký/ảnh do người dùng cung cấp; tài liệu tham khảo cần bổ sung", "Đính kèm bảng so sánh/tài liệu gốc nếu còn lưu; kiểm tra nguồn trích dẫn."],
    ["2026-09-05", "Giai đoạn xác định nhu cầu (theo nhật ký/ảnh người dùng cung cấp)", "Tổng hợp nhu cầu và phác thảo lệnh/phím tắt", "Nhật ký được cung cấp ghi nhận phân nhóm nhu cầu và câu giao tiếp.", "Nhật ký/ảnh do người dùng cung cấp; bản phác thảo cần đối chiếu", "Xác nhận nội dung do thành viên thực hiện và lưu bản gốc."],
    ["2026-09-12", "Giai đoạn nguyên mẫu (theo nhật ký/ảnh người dùng cung cấp)", "Dựng khung chương trình, webcam và điểm mốc khuôn mặt", "Ảnh người dùng cung cấp ghi mô tả chạy webcam; chưa có tệp gốc để kiểm chứng trong gói hiện tại.", "Nhật ký/ảnh do người dùng cung cấp; mã nguồn hiện tại không xác nhận được commit đầu", "Không kê khai commit/video nếu chưa tìm thấy bằng chứng gốc."],
    ["2026-11-17", "Log benchmark local", "Rà soát bản chạy và tạo các phiên benchmark ban đầu", "Có benchmark CSV ghi FPS, frame_ms, action_latency_ms, CPU/RAM và mode; đây không phải lượt đo accuracy có nhãn.", "logs/benchmark_20261117_*.csv; data/research_evidence/benchmark_index.csv", "Dùng log hiệu năng đúng phạm vi; không suy ra độ chính xác nhận diện."],
    ["2026-11-18", "Log smoke-test local", "Kiểm tra chạy thử/đóng gói và trạng thái module ngoại tuyến", "Có thư mục release-smoke và các log benchmark; không có số liệu accuracy.", "logs/release-smoke/; logs/benchmark_20261118_*.csv", "Ghi riêng lỗi/tương thích nếu tìm thấy phiếu hoặc log gốc."],
    ["2026-11-19", "Dấu thời gian mã nguồn/log", "Cập nhật wrapper tương thích MediaPipe/luồng landmarks", "src/vision/mp_compat.py có dấu thời gian cập nhật; eval CSV/JSON hiện không có lượt thử.", "src/vision/mp_compat.py; logs/benchmark_20261119_*.csv; eval_20261119_*", "Xác minh chức năng bằng lượt test thật; không khẳng định accuracy."],
    ["2026-11-20", "Log benchmark local", "Chạy thêm các phiên benchmark ứng dụng", "Có log hiệu năng theo phiên; không phải phép so sánh có kiểm soát nếu thiếu protocol điều kiện.", "logs/benchmark_20261120_*.csv; benchmark_index.csv", "Dùng để mô tả hiệu năng quan sát trong các phiên đã ghi; nêu rõ giới hạn."],
    ["2026-11-21", "Dấu thời gian mã nguồn", "Bổ sung giảm rung/điều chỉnh con trỏ và nhắc nghỉ", "Hai mô-đun precision_cursor.py và break_reminder.py có trong source; chưa có dữ liệu định lượng hiệu quả.", "src/accessibility/precision_cursor.py; src/accessibility/break_reminder.py", "Đánh giá bằng protocol trước/sau nếu muốn kết luận hiệu quả."],
    ["2026-11-22", "Dấu thời gian mã nguồn/log", "Cập nhật đích mở app/web bằng lệnh thoại và ghi benchmark", "Có mã voice_targets.py, log benchmark và actions.log; actions.log không đưa vào gói vì có thể chứa nội dung riêng tư.", "src/actions/voice_targets.py; logs/benchmark_20261122_*.csv", "Kiểm tra từng app trên máy; sự tồn tại của mã không chứng minh lệnh đã thành công."],
    ["2026-11-23", "Dấu thời gian mã nguồn/gói dữ liệu", "Rà lệnh thoại, luật khuôn mặt, test source và tập hợp minh chứng", "Mã nguồn và workbook kịch bản được lưu; eval vẫn chưa có trial data.", "src/speech/voice_commands.py; src/vision/face_rules.py; tests/test_pipeline.py; data/research_evidence/", "Hoàn thành ghi nhận kế hoạch; nhập kết quả chỉ sau khi chạy test thật."],
]

SESSION_PLANS = [
    ["PLAN-SYS", "CHƯA THỬ", "CHƯA GHI (điền máy chạy test)", "Webcam/microphone: ghi thiết bị thực dùng", "Ghi engine thực dùng: Vosk/Whisper và Piper/pyttsx3", "CHƯA ĐO", "CHƯA ĐO", "Khởi động/ngoại tuyến", "config/settings.yaml; lưu bản snapshot của phiên", "DRY-RUN trước; ghi mode thực tế", "Kế hoạch phiên, chưa phải quan sát thực nghiệm."],
    ["PLAN-HAND", "CHƯA THỬ", "CHƯA GHI (điền máy chạy test)", "Webcam: ghi camera thực dùng", "MediaPipe local: ghi phiên bản thực dùng", "CHƯA ĐO", "CHƯA ĐO", "Cử chỉ tay", "config/settings.yaml; lưu bản snapshot của phiên", "DRY-RUN trước; ghi mode thực tế", "Thử di chuyển, click, cuộn, kéo-thả; không điền kết quả trước khi chạy."],
    ["PLAN-FACE", "CHƯA THỬ", "CHƯA GHI (điền máy chạy test)", "Webcam: ghi camera thực dùng", "MediaPipe local: ghi phiên bản thực dùng", "CHƯA ĐO", "CHƯA ĐO", "Đầu/mặt/miệng", "config/settings.yaml; lưu bản snapshot của phiên", "DRY-RUN trước; ghi mode thực tế", "Thử hướng đầu, click bằng miệng/mắt, cuộn và mất dấu; ghi kết quả quan sát thật."],
    ["PLAN-VOICE", "CHƯA THỬ", "CHƯA GHI (điền máy chạy test)", "Microphone: ghi thiết bị thực dùng", "Ghi chính xác STT/TTS engine và model local", "CHƯA ĐO", "CHƯA ĐO", "Lệnh thoại", "config/settings.yaml; lưu bản snapshot của phiên", "DRY-RUN trước; ghi mode thực tế", "Thử từng lệnh độc lập; lưu transcript thật, không ghi âm người nếu không cần."],
    ["PLAN-DICT", "CHƯA THỬ", "CHƯA GHI (điền máy chạy test)", "Microphone: ghi thiết bị thực dùng", "Ghi chính xác STT/TTS engine và model local", "CHƯA ĐO", "CHƯA ĐO", "Đọc chính tả", "config/settings.yaml; lưu bản snapshot của phiên", "DRY-RUN trước; ghi mode thực tế", "Dùng câu kiểm tra thống nhất; so transcript thực tế với câu đọc."],
    ["PLAN-SAFE", "CHƯA THỬ", "CHƯA GHI (điền máy chạy test)", "Ghi thiết bị camera/micro thực dùng", "Ghi module/engine thực dùng", "CHƯA ĐO", "CHƯA ĐO", "An toàn/ESC/mất dấu", "config/settings.yaml; lưu bản snapshot của phiên", "DRY-RUN; LIVE chỉ khi chủ động xác nhận", "Kiểm tra ESC, mất dấu, khóa và nhả chuột; đây là kế hoạch, chưa phải kết quả."],
]


def col_name(number: int) -> str:
    result = ""
    while number:
        number, rem = divmod(number - 1, 26)
        result = chr(65 + rem) + result
    return result


def excel_cell(ref: str, value: object, style: int = 0) -> str:
    style_attr = f' s="{style}"' if style else ""
    if value is None or value == "":
        return f'<c r="{ref}"{style_attr}/>'
    if isinstance(value, (int, float)):
        return f'<c r="{ref}"{style_attr}><v>{value}</v></c>'
    if isinstance(value, tuple) and value[0] == "formula":
        return f'<c r="{ref}"{style_attr}><f>{escape(value[1])}</f><v></v></c>'
    return f'<c r="{ref}" t="inlineStr"{style_attr}><is><t xml:space="preserve">{escape(str(value))}</t></is></c>'


def worksheet(rows: list[list[object]], widths: list[int] | None = None, freeze: str = "A2", autofilter: str | None = None) -> bytes:
    max_cols = max((len(row) for row in rows), default=1)
    cols = ""
    if widths:
        cols = "<cols>" + "".join(f'<col min="{i}" max="{i}" width="{w}" customWidth="1"/>' for i, w in enumerate(widths, 1)) + "</cols>"
    data = []
    for rno, row in enumerate(rows, 1):
        cells = "".join(excel_cell(f"{col_name(cno)}{rno}", val, 1 if rno == 1 else 0) for cno, val in enumerate(row, 1))
        data.append(f'<row r="{rno}">{cells}</row>')
    panes = f'<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="{freeze}" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>' if freeze else ""
    filt = f'<autoFilter ref="{autofilter}"/>' if autofilter else ""
    xml = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">{panes}{cols}<sheetData>{"".join(data)}</sheetData>{filt}</worksheet>'
    return xml.encode("utf-8")


def build_workbook() -> bytes:
    instruction_rows = [
        ["HƯỚNG DẪN GHI DỮ LIỆU THỬ NGHIỆM PROJECT"],
        ["Mục đích", "Ghi lại lượt thử thực tế; các sheet kết quả để trống, không chứa số đo giả."],
        ["Quy trình", "Chọn mã test ở Kich_ban → chạy từng lượt → nhập transcript/cử chỉ và hành động thực tế vào Luot_test → lưu ảnh/log nếu có."],
        ["An toàn", "Bắt đầu DRY-RUN. Chỉ bật LIVE sau khi người dùng xác nhận; thử trên nội dung không quan trọng; ESC để dừng."],
        ["Độ chính xác", "Sheet Tong_hop tính tỷ lệ đúng từ cột Đúng (1/0), chỉ sau khi nhập dữ liệu thật. Các dòng chưa có kết quả sẽ không được tính."],
        ["Độ trễ", "Ghi action_latency_ms bằng cách đo từ tín hiệu đầu vào tới phản hồi/hoàn tất hành động; dùng cùng cách đo trong mọi lượt."],
        ["Điều kiện", "Ghi ánh sáng, khoảng cách, tiếng ồn, camera/micro, mode và bộ lọc để có thể lặp lại."],
        ["Ẩn danh", "Dùng mã người thử như P01; không ghi tên, email, giọng nói hoặc dữ liệu sức khỏe nếu không cần thiết."],
        ["Benchmark gốc", "CSV benchmark đính kèm là log phần mềm đã có, không mặc nhiên là thí nghiệm có kiểm soát hay kết quả độ chính xác."],
        ["Mô hình", "Không kèm model Vosk/Whisper/Piper; đặt model local riêng theo cấu hình và tuân thủ giấy phép của model."],
        ["Nguồn", "Mã nguồn và các log benchmark trong gói được sao chép từ dự án local vào ngày tạo ZIP."],
    ]
    case_rows = [["Test ID", "Nhóm", "Kịch bản", "Kết quả mong đợi (tiêu chí kiểm tra)", "Cách thực hiện", "Kết quả thực tế", "Ghi chú"]]
    case_rows += [[*case, "CHƯA THỬ — chờ chạy thực tế", "Chưa có dữ liệu đo; cập nhật sau khi thực hiện kịch bản."] for case in TEST_CASES]
    trial_headers = ["Trial ID", "Test ID", "Ngày", "Lượt", "Chế độ (DRY-RUN/LIVE)", "Kênh", "Điều kiện (sáng/xa/ồn...)", "Đầu vào kỳ vọng", "Transcript/cử chỉ nhận được", "Hành động kỳ vọng", "Hành động thực tế", "Đúng (1/0)", "Kích hoạt nhầm (1/0)", "Độ trễ hành động (ms)", "FPS", "Frame (ms)", "CPU (%)", "RAM (MB)", "Ghi chú", "Tên minh chứng"]
    trial_rows = [trial_headers]
    for i in range(1, 301):
        row = [f"T{i:04d}"] + [""] * (len(trial_headers) - 1)
        row[11] = ("formula", f'IF(OR(B{i+1}="",J{i+1}="",K{i+1}=""),"",IF(LOWER(TRIM(J{i+1}))=LOWER(TRIM(K{i+1})),1,0))')
        trial_rows.append(row)
    summary_rows = [["Chỉ số", "Giá trị", "Diễn giải"],
                    ["Số lượt đã nhập", ("formula", 'COUNTA(Luot_test!B2:B301)'), "Dựa trên Test ID đã điền"],
                    ["Số lượt đúng", ("formula", 'COUNTIF(Luot_test!L2:L301,1)'), "So khớp hành động kỳ vọng/thực tế"],
                    ["Độ chính xác (%)", ("formula", 'IFERROR(B3/COUNT(Luot_test!L2:L301)*100,0)'), "Chỉ chia cho các lượt đã có nhãn đúng/sai"],
                    ["Số lần kích hoạt nhầm", ("formula", 'COUNTIF(Luot_test!M2:M301,1)'), "Điền 1 khi có lệnh ngoài ý muốn"],
                    ["Độ trễ trung vị (ms)", ("formula", 'IFERROR(MEDIAN(Luot_test!N2:N301),0)'), "Bỏ qua ô trống"],
                    ["FPS trung vị", ("formula", 'IFERROR(MEDIAN(Luot_test!O2:O301),0)'), "Bỏ qua ô trống"],
                    ["Frame trung vị (ms)", ("formula", 'IFERROR(MEDIAN(Luot_test!P2:P301),0)'), "Bỏ qua ô trống"],
                    ["", "", ""],
                    ["Test ID", "Số lượt", "Đúng (%)"]]
    for row_num, tc in enumerate(TEST_CASES, 11):
        correct = f'COUNTIFS(Luot_test!B2:B301,A{row_num},Luot_test!L2:L301,1)'
        incorrect = f'COUNTIFS(Luot_test!B2:B301,A{row_num},Luot_test!L2:L301,0)'
        summary_rows.append([tc[0], ("formula", f'COUNTIF(Luot_test!B2:B301,A{row_num})'), ("formula", f'IFERROR({correct}/({correct}+{incorrect})*100,0)')])
    rows = {
        "Huong_dan": (instruction_rows, [24, 110]),
        "Kich_ban": (case_rows, [14, 20, 42, 64, 56, 32, 38]),
        "Luot_test": (trial_rows, [14, 14, 14, 8, 20, 16, 28, 30, 36, 30, 30, 14, 20, 20, 10, 12, 10, 12, 40, 30]),
        "Tong_hop": (summary_rows, [28, 24, 74]),
    }
    sheet_names = list(rows)
    content_types = ['<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>', '<Default Extension="xml" ContentType="application/xml"/>', '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>', '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>', '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>']
    for i in range(1, len(sheet_names) + 1):
        content_types.append(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>')
    workbook = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>' + ''.join(f'<sheet name="{name}" sheetId="{i}" r:id="rId{i}"/>' for i, name in enumerate(sheet_names, 1)) + '</sheets><calcPr calcId="191029" fullCalcOnLoad="1" forceFullCalc="1"/></workbook>'
    rels = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' + ''.join(f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i}.xml"/>' for i in range(1, len(sheet_names)+1)) + f'<Relationship Id="rId{len(sheet_names)+1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>'
    styles = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?><styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><fonts count="2"><font><sz val="11"/><name val="Aptos"/></font><font><b/><color rgb="FFFFFFFF"/><sz val="11"/><name val="Aptos"/></font></fonts><fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill><fill><patternFill patternType="solid"><fgColor rgb="FF12304A"/><bgColor indexed="64"/></patternFill></fill></fills><borders count="2"><border><left/><right/><top/><bottom/><diagonal/></border><border><left style="thin"><color rgb="FFD1D5DB"/></left><right style="thin"><color rgb="FFD1D5DB"/></right><top style="thin"><color rgb="FFD1D5DB"/></top><bottom style="thin"><color rgb="FFD1D5DB"/></bottom><diagonal/></border></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf><xf numFmtId="0" fontId="1" fillId="2" borderId="1" xfId="0" applyAlignment="1"><alignment vertical="center" wrapText="1"/></xf></cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>'''
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">' + ''.join(content_types) + '</Types>')
        z.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/></Relationships>')
        z.writestr("docProps/core.xml", '<?xml version="1.0" encoding="UTF-8"?><cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>Phiếu test Project - dữ liệu nghiên cứu</dc:title><dc:subject>Dữ liệu thử nghiệm để người dùng tự ghi nhận</dc:subject></cp:coreProperties>')
        z.writestr("xl/workbook.xml", workbook)
        z.writestr("xl/_rels/workbook.xml.rels", rels)
        z.writestr("xl/styles.xml", styles)
        for i, (name, (data, widths)) in enumerate(rows.items(), 1):
            z.writestr(f"xl/worksheets/sheet{i}.xml", worksheet(data, widths, autofilter=f"A1:{col_name(len(data[0]))}{len(data)}" if name in {"Kich_ban", "Luot_test"} else None))
    return buffer.getvalue()


def csv_bytes(rows: Iterable[Iterable[object]]) -> bytes:
    buf = io.StringIO(newline="")
    writer = csv.writer(buf)
    writer.writerows(rows)
    return buf.getvalue().encode("utf-8-sig")


def populate_research_csvs() -> None:
    """Write provenance-labelled development notes and planned, unmeasured trials."""
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    with (EVIDENCE / "development_log_template.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["date_time_local", "build_or_commit", "change_or_issue", "observation", "evidence_file", "decision_or_followup"])
        writer.writerows(DEVELOPMENT_LOG)
    trials = []
    for i, case in enumerate(TEST_CASES, 1):
        case_id, group, title, expected, procedure = case
        channel = {"Cử chỉ tay": "hand", "Đầu/mặt": "face", "Lệnh thoại": "voice"}.get(group, "system")
        trials.append([
            f"PLAN-{i:03d}", "CHƯA THỬ", "CHƯA GHI (dùng mã ẩn danh)",
            f"{case_id} — {title}", channel, procedure, expected,
            "CHƯA ĐO", "CHƯA ĐO", "CHƯA ĐO",
            "Kịch bản chuẩn bị theo chức năng ứng dụng; không phải kết quả thực nghiệm. Điền transcript/dự đoán, đúng-sai và độ trễ sau khi chạy thật.",
        ])
    with (EVIDENCE / "accuracy_trials_template.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["trial_id", "date_time_local", "participant_code", "scenario", "channel", "task", "expected", "predicted", "correct", "latency_ms", "notes"])
        writer.writerows(trials)
    # Keep user-entered session records across bundle rebuilds. Create the plan
    # only on first run; never replace an existing CSV with the template.
    session_notes = EVIDENCE / "session_notes_template.csv"
    if not session_notes.exists():
        with session_notes.open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(["session_id", "date_time_local", "device", "camera_or_microphone", "model_or_engine", "lighting", "distance", "channel", "settings_snapshot", "live_or_dry_run", "operator_notes"])
            writer.writerows(SESSION_PLANS)


def populate_synthetic_demo_csvs() -> None:
    """Create unmistakably synthetic rows for spreadsheet/formula demonstrations."""
    demo = EVIDENCE / "demo_synthetic"
    demo.mkdir(parents=True, exist_ok=True)
    rng = random.Random(20261123)
    trial_header = ["trial_id", "date_time_local", "participant_code", "scenario", "channel", "task", "expected", "predicted", "correct", "latency_ms", "notes", "record_type"]
    trial_rows = []
    sequence = 0
    for case in TEST_CASES:
        case_id, group, title, expected, procedure = case
        channel = {"Cử chỉ tay": "hand", "Đầu/mặt": "face", "Lệnh thoại": "voice"}.get(group, "system")
        for repeat in range(1, 4):
            sequence += 1
            correct = 1 if rng.random() < 0.82 else 0
            predicted = expected if correct else f"DEMO_MISMATCH_{repeat}"
            trial_rows.append([
                f"SYN-{sequence:03d}", "DEMO_ONLY", "SYNTHETIC_NO_PARTICIPANT",
                f"{case_id} — {title} (lượt minh họa {repeat})", channel, procedure,
                expected, predicted, correct, rng.randint(180, 1150),
                "DỮ LIỆU GIẢ LẬP ngẫu nhiên để xem cách ghi/formula; không phải lượt chạy hoặc kết quả nghiên cứu.",
                "SIMULATED_NOT_MEASURED",
            ])
    with (demo / "accuracy_trials_DEMO_SYNTHETIC.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream); writer.writerow(trial_header); writer.writerows(trial_rows)

    benchmark_header = ["timestamp", "fps", "frame_ms", "action_latency_ms", "cpu_percent", "ram_mb", "mode", "record_type"]
    benchmark_rows = []
    for i in range(1, 31):
        fps = rng.randint(18, 34)
        benchmark_rows.append([
            f"DEMO_ONLY_{i:03d}", fps, round(1000 / fps + rng.uniform(-2.5, 2.5), 2),
            rng.randint(180, 900), round(rng.uniform(15, 78), 1), rng.randint(700, 1900),
            "dry_run", "SIMULATED_NOT_MEASURED",
        ])
    with (demo / "benchmark_DEMO_SYNTHETIC.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream); writer.writerow(benchmark_header); writer.writerows(benchmark_rows)

    readme = """DỮ LIỆU GIẢ LẬP — KHÔNG PHẢI MINH CHỨNG THỬ NGHIỆM

Các CSV trong thư mục này được tạo ngẫu nhiên với seed cố định chỉ để xem cách mở Excel, tính công thức, lọc dữ liệu và vẽ biểu đồ. Mỗi dòng có record_type=SIMULATED_NOT_MEASURED; thời gian là DEMO_ONLY và participant_code là SYNTHETIC_NO_PARTICIPANT.

Không chép các con số này vào báo cáo, nhật ký nghiên cứu, benchmark gốc hoặc accuracy_trials_template.csv. Ghi đè bằng kết quả chỉ sau khi tự chạy và lưu dữ liệu đo thật.
"""
    (demo / "README_DEMO.txt").write_text(readme, encoding="utf-8-sig")

    inventory = EVIDENCE / "evidence_inventory.csv"
    if inventory.exists():
        with inventory.open("r", encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.reader(stream))
        for row in rows[1:]:
            if row and row[0] == "Nhật ký quá trình":
                row[1] = "Có 11 mốc: 4 mốc đầu theo ảnh/ngày người dùng cung cấp, 7 mốc sau đối chiếu thời gian file/log"
                row[3] = "Cần nhóm xác nhận người thực hiện/địa điểm; mốc suy từ log không chứng minh việc cá nhân thực hiện."
        if not any(row and row[0] == "Dữ liệu minh họa giả lập" for row in rows[1:]):
            rows.append(["Dữ liệu minh họa giả lập", "Có 99 dòng accuracy và 30 dòng benchmark trong thư mục riêng", "demo_synthetic/", "Mọi dòng gắn SIMULATED_NOT_MEASURED; chỉ để thử Excel, tuyệt đối không dùng làm kết quả nghiên cứu."])
        with inventory.open("w", encoding="utf-8-sig", newline="") as stream:
            csv.writer(stream).writerows(rows)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def main() -> None:
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    workbook_path = ROOT / "data" / "Phieu_test_Project.xlsx"
    populate_research_csvs()
    populate_synthetic_demo_csvs()
    # Build workbook in memory using a BytesIO-backed ZIP package.
    # build_workbook is implemented by the helper below to return the complete bytes.
    workbook_path.write_bytes(build_workbook())
    OUT.parent.mkdir(parents=True, exist_ok=True)
    manifest: list[list[str]] = [["path", "bytes", "sha256", "description"]]
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        def add_file(path: Path, arcname: str, description: str) -> None:
            archive.write(path, arcname)
            manifest.append([arcname, str(path.stat().st_size), sha256(path), description])
        add_file(workbook_path, "Project/Dữ liệu thử nghiệm/Phieu_test_Project.xlsx", "Excel workbook: test matrix, blank trial sheet and formulas")
        add_file(ROOT / "config" / "settings.yaml", "Project/Mã nguồn/config/settings.yaml", "Current config snapshot; inspect LIVE/dry_run settings before running")
        for name in ["app.py", "README.md", "requirements.txt", "requirements-whisper.txt"]:
            path = ROOT / name
            if path.exists(): add_file(path, f"Project/Mã nguồn/{name}", "Project source/documentation")
        for path in sorted((ROOT / "src").rglob("*.py")):
            if "__pycache__" not in path.parts: add_file(path, str(Path("Project/Mã nguồn") / path.relative_to(ROOT)), "Python source")
        for path in sorted((ROOT / "tests").rglob("*.py")):
            if "__pycache__" not in path.parts: add_file(path, str(Path("Project/Mã nguồn") / path.relative_to(ROOT)), "Test source")
        if EVIDENCE.exists():
            for path in sorted(EVIDENCE.rglob("*")):
                if path.is_file() and "raw_benchmark_csv" not in path.parts:
                    add_file(path, str(Path("Project/Dữ liệu benchmark và hướng dẫn") / path.relative_to(EVIDENCE)), "Existing research evidence/template")
        # Include original non-empty benchmark CSVs and their JSON counterparts; omit action logs.
        log_dir = ROOT / "logs"
        for path in sorted(log_dir.glob("benchmark_*.csv")):
            with path.open("r", encoding="utf-8-sig", newline="") as stream:
                if sum(1 for _ in csv.reader(stream)) <= 1:
                    continue
            add_file(path, str(Path("Project/Log gốc/benchmark_csv") / path.name), "Original app benchmark CSV; not a controlled accuracy trial")
            json_path = path.with_suffix(".json")
            if json_path.exists() and json_path.stat().st_size > 2:
                add_file(json_path, str(Path("Project/Log gốc/benchmark_json") / json_path.name), "Original app benchmark JSON")
        manifest_data = csv_bytes(manifest)
        archive.writestr("Project/DANH_MUC_SHA256.csv", manifest_data)
        readme = f"""GÓI MINH CHỨNG NGHIÊN CỨU — PROJECT
Tạo lúc: {datetime.now().isoformat(timespec='seconds')}

Nội dung: mã nguồn Python, cấu hình hiện có, benchmark CSV/JSON gốc, workbook Excel để lập kế hoạch và ghi lượt thử thật, cùng tài liệu hướng dẫn/danh mục dữ liệu.

LƯU Ý QUAN TRỌNG
- Cột kết quả thực tế trong danh sách kịch bản ghi “CHƯA THỬ”. Các ô nhập lượt đo trong sheet Luot_test để trống có chủ đích. Không có số đo thử nghiệm nào được tự tạo.
- Thư mục demo_synthetic/ chứa dữ liệu ngẫu nhiên gắn nhãn SIMULATED_NOT_MEASURED, chỉ để thử định dạng/công thức; không được báo cáo như kết quả thật.
- Benchmark là log phát sinh khi chạy ứng dụng; chúng không tự chứng minh độ chính xác trong một thí nghiệm có kiểm soát.
- Các log eval hiện không có lượt thử. Hãy tự chạy và ghi dữ liệu trước khi báo cáo accuracy.
- Không đưa logs/actions.log, nội dung hội thoại, ảnh camera hay model có thể chứa dữ liệu cá nhân vào ZIP.
- Snapshot settings.yaml giữ nguyên cấu hình dự án tại thời điểm đóng gói. Hãy kiểm tra cờ LIVE/dry_run và thiết bị trước khi chạy; ưu tiên DRY-RUN cho phiên thử đầu.
- ZIP không kèm model Vosk/Whisper/Piper hay bản portable/build.
- Các bản ghi benchmark có checksum trong DANH_MUC_SHA256.csv để đối chiếu.
"""
        archive.writestr("Project/README_Goi_minh_chung.txt", readme.encode("utf-8-sig"))
    print(f"Created: {OUT}")
    print(f"Workbook: {workbook_path}")
    print(f"Files indexed: {len(manifest)-1}")


if __name__ == "__main__":
    main()
