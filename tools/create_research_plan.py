"""Create a project-specific, editable Vietnamese research plan DOCX."""
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile
from xml.sax.saxutils import escape

OUT = Path(__file__).resolve().parents[1] / "dist" / "Ke_hoach_nghien_cuu_Project.docx"
FONT = '<w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:eastAsia="Times New Roman" w:cs="Times New Roman"/>'


def p(text: str = "", *, bold: bool = False, size: int = 24, align: str | None = None,
      color: str = "000000", after: int = 100, italic: bool = False) -> str:
    b = "<w:b/>" if bold else ""
    i = "<w:i/>" if italic else ""
    a = f'<w:jc w:val="{align}"/>' if align else ""
    return (f'<w:p><w:pPr>{a}<w:spacing w:after="{after}" w:line="280" w:lineRule="auto"/>'
            f'</w:pPr><w:r><w:rPr>{FONT}{b}{i}<w:color w:val="{color}"/>'
            f'<w:sz w:val="{size}"/><w:szCs w:val="{size}"/></w:rPr>'
            f'<w:t xml:space="preserve">{escape(text)}</w:t></w:r></w:p>')


def cell(text: str, width: int, *, fill: str = "FFFFFF", bold: bool = False,
         size: int = 21, align: str | None = None) -> str:
    return (f'<w:tc><w:tcPr><w:tcW w:w="{width}" w:type="dxa"/><w:shd w:fill="{fill}"/>'
            '<w:vAlign w:val="center"/></w:tcPr>'
            + p(text, bold=bold, size=size, align=align, after=30) + '</w:tc>')


def table(headers: list[str], rows: list[list[str]], widths: list[int], *, size: int = 20) -> str:
    header = '<w:tr><w:trPr><w:tblHeader/></w:trPr>' + ''.join(
        cell(v, widths[i], fill="24476B", bold=True, size=size, align="center")
        .replace('<w:color w:val="000000"/>', '<w:color w:val="FFFFFF"/>')
        for i, v in enumerate(headers)) + '</w:tr>'
    body = []
    for ri, row in enumerate(rows):
        fill = "EAF1F7" if ri % 2 == 0 else "FFFFFF"
        body.append('<w:tr>' + ''.join(cell(v, widths[i], fill=fill, size=size) for i, v in enumerate(row)) + '</w:tr>')
    borders = ('<w:tblBorders><w:top w:val="single" w:sz="8" w:color="71869A"/>'
               '<w:left w:val="single" w:sz="8" w:color="71869A"/>'
               '<w:bottom w:val="single" w:sz="8" w:color="71869A"/>'
               '<w:right w:val="single" w:sz="8" w:color="71869A"/>'
               '<w:insideH w:val="single" w:sz="4" w:color="B6C3CF"/>'
               '<w:insideV w:val="single" w:sz="4" w:color="B6C3CF"/></w:tblBorders>')
    props = ('<w:tblPr><w:tblW w:w="0" w:type="auto"/><w:tblLayout w:type="fixed"/>' + borders
             + '<w:tblCellMar><w:top w:w="90" w:type="dxa"/><w:start w:w="100" w:type="dxa"/>'
               '<w:bottom w:w="90" w:type="dxa"/><w:end w:w="100" w:type="dxa"/>'
               '</w:tblCellMar></w:tblPr>')
    grid = '<w:tblGrid>' + ''.join(f'<w:gridCol w:w="{w}"/>' for w in widths) + '</w:tblGrid>'
    return '<w:tbl>' + props + grid + header + ''.join(body) + '</w:tbl>'


def section(title: str, paragraphs: list[str]) -> str:
    result = p(title, bold=True, size=25, color="17365D", after=80)
    for item in paragraphs:
        result += p(item, size=22, after=80)
    return result


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    body = p("KẾ HOẠCH NGHIÊN CỨU", bold=True, size=34, align="center", color="17365D", after=70)
    body += p("DỰ ÁN PHẦN MỀM HỖ TRỢ GIAO TIẾP VÀ TRUY CẬP MÁY TÍNH", bold=True,
              size=26, align="center", color="087E8B", after=80)
    body += p("Tên dự án: Hệ thống giao tiếp và điều khiển máy tính đa phương thức ngoại tuyến hỗ trợ người hạn chế vận động và người khiếm thị.", size=22)
    body += p("Lĩnh vực dự kiến: Kỹ thuật phần mềm / Phần mềm hệ thống và công nghệ hỗ trợ tiếp cận (điều chỉnh theo danh mục lĩnh vực của Ban tổ chức).", size=22)
    body += p("Học sinh thực hiện: ........................................................................................................................", size=22)
    body += p("Người hướng dẫn: ............................................................................................................................", size=22)
    body += p("Đơn vị thực hiện: ...............................................................................................................................", size=22)
    body += p("Thời gian thực hiện: Từ ngày ....../....../........ đến ngày ....../....../........ (điền theo nhật ký thực tế).", size=22)

    body += section("1. Vấn đề và câu hỏi nghiên cứu", [
        "Người hạn chế vận động có thể gặp khó khăn khi dùng chuột và bàn phím thông thường; người khiếm thị cần phản hồi bằng âm thanh để biết mục đang được trỏ tới và kết quả thao tác. Các giải pháp thương mại có thể cần thiết bị chuyên dụng, kết nối mạng hoặc cấu hình phức tạp. Dự án xây dựng nguyên mẫu phần mềm Windows xử lý tại thiết bị, tận dụng webcam và các mô hình nhận dạng có sẵn, không huấn luyện mô hình riêng.",
        "Câu hỏi nghiên cứu: Một ứng dụng điều khiển đa phương thức chạy cục bộ, kết hợp chuyển động tay, đầu–mặt và giọng nói, có thể thực hiện ổn định các thao tác máy tính cơ bản và cung cấp phản hồi dễ hiểu cho người dùng hay không? Hiệu năng thay đổi thế nào theo kênh điều khiển, ánh sáng, khoảng cách và ngưỡng lọc?"
    ])
    body += section("2. Mục tiêu nghiên cứu", [
        "(1) Xây dựng ứng dụng desktop tiếng Việt trên Windows, có thể sử dụng webcam và giọng nói ngoại tuyến; không phụ thuộc máy chủ/API mạng và không tạo quy trình huấn luyện mô hình.",
        "(2) Tích hợp các kênh: cử chỉ tay dựa trên landmarks; điều khiển con trỏ bằng hướng đầu, thao tác chọn bằng miệng/mắt; lệnh thoại và đọc chính tả bằng bộ nhận dạng cục bộ; phản hồi giọng nói cục bộ.",
        "(3) Đánh giá bằng các chỉ số đo được: tỷ lệ nhận diện đúng cử chỉ/lệnh, tỷ lệ hoàn thành tác vụ, độ trễ phản hồi (ms), FPS/frame time, số lần kích hoạt nhầm và tình trạng mất theo dõi.",
        "(4) Kiểm tra cơ chế an toàn: phím ESC dừng khẩn cấp, giải phóng thao tác chuột đang giữ và đóng băng con trỏ khi mất tín hiệu theo dõi; ghi nhận rõ khi ứng dụng chạy mô phỏng hay điều khiển Windows thật."
    ])
    body += section("3. Thiết kế và phương pháp nghiên cứu", [
        "Đối tượng nghiên cứu là nguyên mẫu phần mềm và hiệu quả thực hiện một bộ tác vụ máy tính xác định. Thiết kế theo hướng kỹ thuật: phân tích yêu cầu tiếp cận, xây dựng các mô-đun độc lập, tích hợp, hiệu chỉnh và đánh giá có kiểm soát.",
        "Công nghệ dự kiến/sử dụng trong nguyên mẫu: Python và PySide6 cho giao diện; OpenCV cho webcam; MediaPipe có sẵn để lấy landmarks; luật hình học và bộ lọc tín hiệu để nhận diện cử chỉ; Vosk hoặc Whisper chạy cục bộ cho giọng nói; Piper hoặc pyttsx3 cho đọc tiếng nói. Tên model/phiên bản thực tế cần đối chiếu với môi trường bản phát hành khi hoàn thiện hồ sơ.",
        "Biến độc lập: kênh đầu vào (tay, đầu–mặt, thoại), điều kiện ánh sáng (đủ/yếu), khoảng cách webcam (gần/xa), và cấu hình lọc/độ nhạy. Biến phụ thuộc: số lần nhận diện đúng/số lần thử, tỷ lệ hoàn thành tác vụ, độ trễ hành động (ms), FPS, số kích hoạt nhầm và tỷ lệ mất theo dõi. Biến kiểm soát: cùng máy tính, webcam, bộ tác vụ, vị trí đặt camera, cách tính thời gian và cấu hình trong từng lượt so sánh.",
        "Phương pháp: nghiên cứu tài liệu kỹ thuật; thiết kế và lập trình nguyên mẫu; kiểm thử chức năng; thực nghiệm lặp lại theo kịch bản; ghi dữ liệu CSV/JSON từ log và phiếu quan sát; thống kê mô tả (tỷ lệ %, trung bình, độ lệch/dao động) và so sánh giữa các điều kiện. Không suy diễn kết quả khi chưa có lượt đo hợp lệ."
    ])

    body += p("4. Nội dung và kế hoạch thực hiện", bold=True, size=25, color="17365D", after=80)
    schedule = [
        ["Giai đoạn 1", "Tìm hiểu nhu cầu hỗ trợ tiếp cận; khảo sát phương thức đầu vào sẵn có; xác định phạm vi chức năng, câu hỏi nghiên cứu, tiêu chí đánh giá và yêu cầu an toàn.", "Bản yêu cầu chức năng; câu hỏi nghiên cứu; bộ tác vụ và kế hoạch đo."],
        ["Giai đoạn 2", "Thiết kế kiến trúc cục bộ; chọn thư viện/mô hình có sẵn; thiết kế giao diện, luồng webcam/micro, cấu hình và cách lưu log.", "Sơ đồ mô-đun; cấu hình ban đầu; nguyên tắc bảo vệ dữ liệu."],
        ["Giai đoạn 3", "Xây dựng/tinh chỉnh giao diện; nhận diện landmarks tay và mặt; luật hình học, bộ lọc làm mượt, ngưỡng giữ ổn định; điều khiển con trỏ và thao tác click/cuộn/kéo-thả.", "Nguyên mẫu điều khiển bằng tay và đầu–mặt; bảng ánh xạ thao tác."],
        ["Giai đoạn 4", "Tích hợp lệnh thoại/đọc chính tả cục bộ, mở ứng dụng/đích đã cấu hình, TTS, đọc dẫn đường; xử lý thiếu camera, micro, model hoặc thư viện theo hướng dự phòng.", "Các kênh hoạt động trong ứng dụng; thông báo trạng thái và lỗi dễ hiểu."],
        ["Giai đoạn 5", "Rà soát an toàn: ESC, chuyển LIVE theo chủ động, giải phóng nút chuột khi mất dấu/đổi trạng thái; kiểm tra dry-run nếu cấu hình dùng mô phỏng; hoàn thiện hiệu chỉnh và hướng dẫn.", "Quy trình sử dụng an toàn; danh sách kiểm tra chức năng."],
        ["Giai đoạn 6", "Chạy thử theo ma trận kịch bản: từng kênh, nhiều mức sáng/khoảng cách; lặp lại tác vụ chuẩn; ghi expected/predicted, correct, latency, FPS/frame_ms và ghi chú.", "Dữ liệu thử nghiệm gốc có thời gian, điều kiện, số lượt và ghi chú; không điền số giả."],
        ["Giai đoạn 7", "Tổng hợp log; tính tỷ lệ đúng và độ trễ theo kênh/điều kiện; phân tích lỗi; điều chỉnh ngưỡng; chạy lại các phép đo bị ảnh hưởng; hoàn thiện báo cáo và hướng dẫn.", "Bảng/biểu đồ từ dữ liệu thực; phiên bản phần mềm và báo cáo giới hạn."],
    ]
    body += table(["Thời gian", "Nội dung công việc", "Kết quả dự kiến"], schedule, [1500, 5100, 3200], size=19)
    body += p("Mốc thời gian cụ thể cho từng giai đoạn: điền theo nhật ký và lịch thực tế; bảng trên là trình tự kế hoạch, không phải xác nhận các công việc đã hoàn thành.", size=20, italic=True, color="5A5A5A", after=120)

    body += section("5. Quy trình thực nghiệm và thu thập dữ liệu", [
        "Chuẩn bị: chọn cùng webcam/máy tính; ghi mã phiên, ngày giờ, kênh, điều kiện ánh sáng/khoảng cách, cấu hình và trạng thái LIVE/mô phỏng. Không đưa tên, hình ảnh khuôn mặt hoặc giọng nói có thể nhận dạng cá nhân vào báo cáo nếu không có đồng ý phù hợp.",
        "Mỗi tác vụ được thực hiện theo số lượt định trước. Ghi nhãn kỳ vọng (expected), đầu ra thực tế (predicted), đúng/sai (correct), độ trễ từ tín hiệu đến hành động, FPS/frame_ms và ghi chú. Lượt lỗi thiết bị hoặc không đủ tín hiệu phải được đánh dấu rõ, không tự xóa khỏi dữ liệu.",
        "Có thể dùng các tình huống: nhận diện cử chỉ riêng lẻ; di chuyển trỏ tới mục tiêu; click/cuộn/kéo-thả; phát lệnh mở ứng dụng; vào ô tìm kiếm/soạn thảo và đọc chính tả; kiểm tra phản hồi TTS; kiểm tra mất camera/micro/model; nhấn ESC khi đang điều khiển.",
        "Nếu thử với người tham gia, cần có sự đồng ý, hướng dẫn trước, giám sát của người lớn/người hướng dẫn và dừng ngay nếu người tham gia mỏi hoặc không thoải mái. Dữ liệu cá nhân chỉ thu ở mức tối thiểu; ưu tiên mã phiên ẩn danh và không lưu video/âm thanh thô."
    ])
    body += section("6. Phương pháp xử lý và đánh giá", [
        "Tỷ lệ nhận diện đúng = số lượt đúng / tổng số lượt hợp lệ × 100%. Tỷ lệ hoàn thành tác vụ = số tác vụ hoàn tất / tổng số tác vụ hợp lệ × 100%. Báo cáo riêng theo kênh, cử chỉ/lệnh và điều kiện thử.",
        "Độ trễ: thống kê trung bình và khoảng dao động của action_latency_ms; hiệu năng khung hình: FPS và frame_ms; kích hoạt nhầm: số lần có hành động khi không có tín hiệu/lệnh dự định trên mỗi phiên. Nêu rõ số lượt (n), thiết bị và điều kiện để người đọc hiểu giới hạn của kết quả.",
        "Dùng log benchmark/evaluation trong thư mục cục bộ logs/ làm dữ liệu gốc sau khi kiểm tra nguồn gốc và nội dung. Các file mẫu, dữ liệu tạo minh họa hoặc bản ghi chưa qua thử nghiệm không được xem là kết quả thực nghiệm."
    ])
    body += section("7. Nguyên tắc an toàn và quyền riêng tư", [
        "Toàn bộ nhận dạng dự kiến chạy trên máy; không gửi hình ảnh/âm thanh lên máy chủ. Chỉ đưa các model ngoại tuyến đã có vào thư mục cục bộ. Ứng dụng không huấn luyện mô hình bằng dữ liệu người dùng.",
        "Điều khiển chuột/phím Windows có thể gây thay đổi trên máy thật. Trước mỗi phiên cần thông báo rõ trạng thái, kiểm tra ESC, bắt đầu bằng mô phỏng nếu phù hợp và chỉ bật LIVE khi người dùng hiểu thao tác. Tắt LIVE hoặc dừng khẩn cấp nếu xuất hiện hành động ngoài ý muốn."
    ])
    body += section("8. Sản phẩm dự kiến", [
        "Ứng dụng desktop Windows tiếng Việt hỗ trợ điều khiển bằng cử chỉ tay, hướng đầu/thao tác mặt, lệnh thoại và đọc chính tả; đọc dẫn đường và phản hồi TTS cục bộ; cấu hình, benchmark và log thử nghiệm lưu tại máy.",
        "Mã nguồn, cấu hình mẫu, hướng dẫn cài đặt/sử dụng, bản portable nếu đóng gói thành công; bộ dữ liệu thử nghiệm gốc do nhóm tự thu thập; báo cáo kết quả kèm bảng và biểu đồ được tạo từ dữ liệu thật."
    ])
    body += section("9. Giới hạn và hướng phát triển", [
        "Kết quả phụ thuộc webcam, ánh sáng, tư thế, tiếng ồn, micro, model ngoại tuyến và cấu hình máy. Điều khiển đầu bằng webcam thông thường không thay thế thiết bị eye-tracking chuyên dụng; nhận dạng giọng nói có thể sai và thao tác Windows phụ thuộc ứng dụng đang được focus.",
        "Hướng phát triển: hiệu chỉnh dễ hơn; cải thiện lọc nhiễu và thông báo lỗi; mở rộng cấu hình thiết bị; đánh giá có người tham gia theo quy trình được đồng ý; tăng kiểm tra tương thích Windows và khả năng tiếp cận."
    ])
    body += p("Học sinh thực hiện: ____________________________        Người hướng dẫn: ____________________________", size=22, after=100)

    document = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                f'<w:body>{body}<w:sectPr><w:pgSz w:w="11906" w:h="16838"/>'
                '<w:pgMar w:top="1134" w:right="1134" w:bottom="1134" w:left="1134"/>'
                '</w:sectPr></w:body></w:document>')
    styles = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
              '<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
              '<w:docDefaults><w:rPrDefault><w:rPr>' + FONT
              + '<w:lang w:val="vi-VN"/></w:rPr></w:rPrDefault></w:docDefaults></w:styles>')
    parts = {
        "[Content_Types].xml": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/></Types>',
        "_rels/.rels": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>',
        "word/document.xml": document,
        "word/styles.xml": styles,
        "word/_rels/document.xml.rels": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>',
    }
    with ZipFile(OUT, "w", ZIP_DEFLATED) as z:
        for name, content in parts.items():
            z.writestr(name, content.encode("utf-8"))
    print(f"Created {OUT}")


if __name__ == "__main__":
    main()
