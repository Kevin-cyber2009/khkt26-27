"""Create the Project engineering project report as a formatted DOCX."""
from __future__ import annotations

from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile
from xml.sax.saxutils import escape


OUT = Path(__file__).resolve().parents[1] / "Bao_cao_du_an_Project_2026_cap_nhat.docx"
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def run(text: str, *, bold: bool = False, size: int = 26, italic: bool = False) -> str:
    props = f'<w:rPr><w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:eastAsia="Times New Roman"/><w:sz w:val="{size}"/>'
    if bold:
        props += "<w:b/>"
    if italic:
        props += "<w:i/>"
    props += "</w:rPr>"
    return f'<w:r>{props}<w:t xml:space="preserve">{escape(text)}</w:t></w:r>'


def p(text: str = "", *, style: str = "Normal", align: str | None = None,
      bold: bool = False, size: int = 26, italic: bool = False, before: int = 0,
      after: int = 60, keep: bool = False) -> str:
    jc = f'<w:jc w:val="{align}"/>' if align else ""
    keep_xml = "<w:keepNext/>" if keep else ""
    pp = f'<w:pPr><w:pStyle w:val="{style}"/><w:spacing w:before="{before}" w:after="{after}" w:line="240" w:lineRule="auto"/>{jc}{keep_xml}</w:pPr>'
    content = "<w:br/>".join(run(line, bold=bold, size=size, italic=italic) for line in text.split("\n")) if text else ""
    return f"<w:p>{pp}{content}</w:p>"


def rich(items: list[tuple[str, bool]], *, after: int = 60) -> str:
    pp = f'<w:pPr><w:pStyle w:val="Normal"/><w:spacing w:after="{after}" w:line="240" w:lineRule="auto"/></w:pPr>'
    return "<w:p>" + pp + "".join(run(t, bold=b) for t, b in items) + "</w:p>"


def heading(text: str, level: int = 1) -> str:
    return p(text, style=f"Heading{level}", bold=True, size=32 if level == 1 else 28,
             before=180 if level == 1 else 120, after=80, keep=True)


def bullet(text: str) -> str:
    return f'<w:p><w:pPr><w:pStyle w:val="Normal"/><w:ind w:left="360" w:hanging="180"/><w:spacing w:after="45" w:line="240" w:lineRule="auto"/></w:pPr>{run("• " + text)}</w:p>'


def table(rows: list[list[str]], widths: list[int] | None = None) -> str:
    cols = len(rows[0])
    widths = widths or [9000 // cols] * cols
    grid = "".join(f'<w:gridCol w:w="{w}"/>' for w in widths)
    out = ['<w:tbl><w:tblPr><w:tblW w:w="0" w:type="auto"/><w:tblBorders>'
           '<w:top w:val="single" w:sz="5" w:color="666666"/><w:left w:val="single" w:sz="5" w:color="666666"/>'
           '<w:bottom w:val="single" w:sz="5" w:color="666666"/><w:right w:val="single" w:sz="5" w:color="666666"/>'
           '<w:insideH w:val="single" w:sz="4" w:color="999999"/><w:insideV w:val="single" w:sz="4" w:color="999999"/>'
           '</w:tblBorders><w:tblCellMar><w:top w:w="70" w:type="dxa"/><w:bottom w:w="70" w:type="dxa"/><w:left w:w="90" w:type="dxa"/><w:right w:w="90" w:type="dxa"/></w:tblCellMar></w:tblPr><w:tblGrid>' + grid + '</w:tblGrid>']
    for ri, row in enumerate(rows):
        out.append("<w:tr>")
        for ci, val in enumerate(row):
            fill = '<w:shd w:fill="DDEBF7"/>' if ri == 0 else ""
            text = f'<w:p><w:pPr><w:spacing w:after="25" w:line="240" w:lineRule="auto"/></w:pPr>{run(val, bold=(ri == 0), size=26)}</w:p>'
            out.append(f'<w:tc><w:tcPr><w:tcW w:w="{widths[ci]}" w:type="dxa"/>{fill}</w:tcPr>{text}</w:tc>')
        out.append("</w:tr>")
    out.append("</w:tbl>")
    return "".join(out)


parts: list[str] = []
# Cover page: deliberately omits school, student names, logos, links and QR codes.
parts += [p("BÁO CÁO KẾT QUẢ THỰC HIỆN DỰ ÁN DỰ THI (IIIa)", align="center", bold=True, size=32, before=1800, after=700),
          p("DỰ ÁN KỸ THUẬT", align="center", bold=True, size=32, after=500),
          p("PROJECT", align="center", bold=True, size=48, after=250),
          p("ỨNG DỤNG GIAO TIẾP HỖ TRỢ VÀ ĐIỀU KHIỂN MÁY TÍNH RẢNH TAY NGOẠI TUYẾN", align="center", bold=True, size=30, after=900),
          p("Báo cáo kết quả thực hiện nguyên mẫu phần mềm", align="center", size=26, after=1000),
          p("Năm 2026", align="center", size=26, before=900),
          '<w:p><w:pPr><w:pageBreakBefore/></w:pPr></w:p>']

parts += [heading("TÓM TẮT DỰ ÁN"),
          p("Project là nguyên mẫu ứng dụng máy tính nhằm hỗ trợ giao tiếp và một số thao tác truy cập máy tính cho người gặp khó khăn khi nói hoặc sử dụng tay. Ứng dụng kết hợp thẻ câu, bàn phím ảo, điều khiển bằng cử chỉ tay, chuyển động đầu và một số tín hiệu mắt/miệng, nhận dạng tiếng Việt ngoại tuyến và giọng đọc tổng hợp cục bộ."),
          p("Đây là dự án kỹ thuật: vấn đề được chuyển thành yêu cầu thiết kế, sau đó xây dựng nguyên mẫu và kiểm tra phần mềm. Mã dự án không huấn luyện mô hình. Khi có model cục bộ, MediaPipe, Vosk hoặc faster-whisper thực hiện suy luận trên thiết bị; các quyết định thao tác được bổ sung bằng luật hình học, bộ lọc và ngưỡng thời gian. Vì vậy, không nên hiểu “không huấn luyện” là “không dùng mô hình học máy có sẵn”."),
          p("Tại lần kiểm tra ngày 22/11/2026, bộ kiểm thử tự động trong môi trường dự án đạt 53/53 bài. Các log benchmark có sẵn là số đo thăm dò trên một máy, không kèm điều kiện thử nghiệm được kiểm soát; hai phiên có kết quả khác nhau và RAM ghi nhận tăng theo thời gian. Nhật ký đánh giá độ chính xác hiện chưa có lượt thử. Do đó báo cáo xác nhận trạng thái nguyên mẫu và kiểm tra mã, chưa kết luận độ chính xác nhận dạng, mức giảm sức lực hay hiệu quả lâm sàng."),
          heading("1. Vấn đề nghiên cứu hoặc cần giải quyết", 2),
          heading("1.1. Nhu cầu thực tế", 3),
          p("Người hạn chế vận động tay có thể gặp khó khăn khi điều khiển chuột, bàn phím và nhập câu. Người có thị lực kém có thể cần mục giao diện lớn, phản hồi bằng âm thanh và cách chọn không phụ thuộc thao tác chuột chính xác. Những nhu cầu này khác nhau giữa từng người; một kiểu điều khiển duy nhất khó phù hợp cho tất cả."),
          p("Các giải pháp dựa trên thiết bị chuyên dụng có thể cần phần cứng hoặc cấu hình riêng. Điều khiển bằng camera phổ thông và nhận dạng giọng nói ngoại tuyến là hướng có thể khảo sát để giảm nhu cầu phần cứng, đồng thời giữ hình ảnh và âm thanh tại máy. Tuy nhiên, ánh sáng, vị trí webcam, môi trường ồn, khả năng cử động và cấu hình máy có thể làm thay đổi kết quả."),
          heading("1.2. Vấn đề và mục tiêu kỹ thuật", 3),
          p("Vấn đề cần giải quyết là thiết kế một nguyên mẫu phần mềm desktop có thể cung cấp nhiều cách giao tiếp và điều khiển cơ bản, vận hành cục bộ, dự phòng khi thiếu thiết bị/phụ thuộc, và có cơ chế tránh thao tác hệ thống ngoài ý muốn."),
          p("Mục tiêu cụ thể: (1) xây dựng giao diện tiếng Việt với thẻ câu và bàn phím ảo; (2) tích hợp ít nhất ba kênh đầu vào gồm tay, đầu–mắt–miệng và giọng nói; (3) lọc nhiễu và yêu cầu giữ tín hiệu ổn định trước khi kích hoạt; (4) mặc định chạy mô phỏng, có dừng khẩn cấp và tự ngắt khi mất theo dõi trong chế độ thật; (5) ghi số đo hiệu năng và cung cấp bài kiểm thử tự động."),
          p("Mục tiêu hiện tại là chứng minh tính khả thi kỹ thuật của nguyên mẫu. Chưa đặt mục tiêu chứng minh thiết bị thay thế công cụ hỗ trợ y tế, phù hợp với mọi dạng khuyết tật hoặc đạt một tỷ lệ chính xác người dùng cụ thể."),
          heading("1.3. Tiêu chí thiết kế", 3),
          table([["Tiêu chí", "Cách kiểm tra trong nguyên mẫu"],
                 ["Chạy cục bộ", "Không cần máy chủ ứng dụng; model nhận dạng được nạp từ thư mục máy."],
                 ["Nhiều cách nhập", "Kiểm tra thẻ câu, bàn phím ảo, đầu vào tay/đầu và giọng nói."],
                 ["An toàn", "Kiểm tra dry_run mặc định, yêu cầu xác nhận khi bật LIVE, ESC và tự ngắt mất dấu."],
                 ["Chống rung", "Kiểm tra bộ lọc, vùng chết, thời gian giữ và cooldown bằng bài kiểm thử."],
                 ["Dự phòng", "Khởi chạy và hiển thị trạng thái khi thiếu camera, micro, model hoặc thư viện tùy chọn."],
                 ["Đo được", "Lưu FPS, frame_ms, CPU/RAM nếu có và kết quả đánh giá theo lượt."]], [3000, 6000]),
          p("Bảng 1. Tiêu chí thiết kế và cách kiểm tra do nhóm dự án tổng hợp từ yêu cầu sản phẩm.", italic=True)]

parts += [heading("2. Thiết kế và phương pháp nghiên cứu", 2),
          heading("2.1. So sánh phương án", 3),
          table([["Phương án", "Ưu điểm", "Hạn chế", "Quyết định"],
                 ["Chỉ dùng chuột/bàn phím", "Đơn giản, quen thuộc", "Khó tiếp cận với người khó dùng tay", "Không đủ đáp ứng mục tiêu"],
                 ["Chỉ dùng nhận dạng đám mây", "Có thể tận dụng dịch vụ mạnh", "Cần mạng, dữ liệu rời thiết bị, phụ thuộc dịch vụ", "Loại khỏi phạm vi"],
                 ["Webcam + luật hình học + model local + giao diện đa kênh", "Tận dụng thiết bị phổ biến, xử lý tại máy, nhiều lựa chọn", "Nhạy với ánh sáng/vị trí; hiệu năng phụ thuộc máy", "Chọn làm nguyên mẫu"]], [2100, 2300, 2600, 2000]),
          p("Bảng 2. So sánh phương án thiết kế do nhóm dự án thực hiện.", italic=True),
          heading("2.2. Kiến trúc nguyên mẫu", 3),
          p("Ứng dụng được viết bằng Python, giao diện desktop PySide6/Qt Widgets. Pipeline hình ảnh dùng webcam và wrapper tương thích MediaPipe để lấy landmarks khuôn mặt/bàn tay. Các bộ luật hình học diễn giải trạng thái ngón tay và đặc trưng mắt/miệng; bộ lọc EMA hoặc One-Euro làm mượt tín hiệu. Lớp điều phối hành động nối tín hiệu với con trỏ, bàn phím ảo, thẻ câu, TTS và thao tác Windows."),
          p("Kênh thoại có Vosk với model tiếng Việt đặt cục bộ; tùy chọn faster-whisper dùng model cục bộ để đối chiếu. Có thể dùng pyttsx3/SAPI5 hoặc Piper cục bộ để đọc phản hồi. Thiếu một mô-đun tùy chọn thì giao diện báo trạng thái và các chức năng còn lại tiếp tục hoạt động nếu có thể."),
          p("Dữ liệu camera/micro được xử lý tại máy. Ứng dụng không huấn luyện mô hình và không gửi yêu cầu đến API nhận dạng bên ngoài. Lệnh mở website chỉ khởi chạy trình duyệt trên máy; việc tải nội dung website phụ thuộc kết nối Internet và không thuộc xử lý ngoại tuyến của ứng dụng."),
          heading("2.3. Nguyên lý xử lý tín hiệu", 3),
          bullet("Bàn tay: landmarks tạo thành các điểm khớp. Trạng thái duỗi/gập được ước lượng từ vị trí tương đối, khoảng cách chuẩn hóa theo lòng bàn tay và góc giữa các đoạn khớp. Nhãn chỉ được xác nhận sau khi ổn định đủ thời gian/số khung hình và qua cooldown."),
          bullet("Mắt: EAR (Eye Aspect Ratio) là tỷ số giữa tổng khoảng cách dọc mí mắt và khoảng cách ngang mắt; ví dụ EAR = (d(p2,p6)+d(p3,p5))/(2d(p1,p4)). EAR thấp hơn ngưỡng cá nhân có thể biểu thị mắt khép, nhưng cần thời lượng để tránh nhầm chớp mắt tự nhiên."),
          bullet("Miệng: MAR (Mouth Aspect Ratio) so sánh khoảng cách dọc giữa môi với bề rộng miệng. Ngưỡng cùng thời gian giữ/cooldown được dùng để phân biệt há miệng kích hoạt với chuyển động ngắn."),
          bullet("Đầu: thay đổi yaw/pitch/roll tương đối với tư thế đã căn chỉnh được ánh xạ sang tọa độ con trỏ hoặc thao tác cuộn. Đây là điều khiển dựa trên webcam phổ thông, không phải phép đo gaze chính xác như thiết bị theo dõi mắt chuyên dụng."),
          bullet("Làm mượt: EMA cập nhật yₜ = αxₜ + (1−α)yₜ₋₁. One-Euro điều chỉnh tần số cắt theo tốc độ tín hiệu để giảm rung khi đứng yên và giảm độ trễ tương đối khi di chuyển nhanh."),
          bullet("An toàn: dry_run mặc định chỉ mô phỏng/ghi nhận. Chế độ LIVE cần chủ động bật và xác nhận; ESC dừng khẩn cấp; khi mất dấu vượt thời hạn, điều khiển thật bị ngắt và trạng thái được đưa về an toàn."),
          heading("2.4. Biến số và phương pháp đánh giá", 3),
          table([["Nhóm biến", "Biến/đại lượng", "Cách ghi nhận"],
                 ["Đầu vào độc lập", "Kênh điều khiển; ngưỡng/hold/cooldown; ánh sáng và khoảng cách (nếu tổ chức thử nghiệm)", "Cấu hình YAML và phiếu kịch bản"],
                 ["Kết quả", "Nhãn cử chỉ/lệnh; thao tác đúng-sai; độ trễ; FPS; frame_ms; CPU/RAM", "Eval CSV/JSON và benchmark CSV"],
                 ["Kiểm soát", "Máy tính, camera, độ phân giải, phiên bản phần mềm, vị trí webcam", "Ghi rõ trước mỗi phiên thử"],
                 ["Chưa thu được", "Tỷ lệ đúng của người dùng, ma trận nhầm lẫn, WER, mức mỏi/khả dụng", "Chưa có dữ liệu đánh giá hợp lệ trong logs hiện có"]], [1800, 3900, 3300]),
          p("Bảng 3. Các biến dùng hoặc dự kiến dùng khi đánh giá. Nguồn: thiết kế thử nghiệm của dự án.", italic=True),
          p("Phương pháp gồm rà soát yêu cầu, thiết kế mô-đun, kiểm thử đơn vị bằng dữ liệu giả lập, chạy benchmark phần mềm và dự kiến đánh giá có kiểm soát bằng các lượt thử gắn nhãn. Chỉ phương pháp kiểm thử tự động và log benchmark đã có kết quả lưu; đánh giá người dùng chưa được thực hiện theo quy trình chuẩn hóa.")]

parts += ['<w:p><w:pPr><w:pageBreakBefore/></w:pPr></w:p>',
          heading("3. Thực hiện, chế tạo và kiểm tra", 2),
          heading("3.1. Quá trình xây dựng", 3),
          p("Nguyên mẫu được phát triển theo các mô-đun: giao diện; trích xuất landmarks; lọc và luật cử chỉ; điều phối hành động; nhận dạng tiếng nói/TTS; telemetry và kiểm thử. Trong quá trình sử dụng thử nội bộ, giao diện và ánh xạ được điều chỉnh để người dùng có thể chọn thẻ, nhập chữ, di chuyển con trỏ và chuyển kênh điều khiển. Các thiếu sót về phụ thuộc tùy chọn được xử lý bằng trạng thái dự phòng thay vì làm dừng toàn ứng dụng."),
          p("Các chức năng chính hiện có gồm thẻ câu tiếng Việt; bàn phím ảo và bàn phím nổi; điều khiển con trỏ bằng tay hoặc đầu; một số cử chỉ click/cuộn/kéo-thả; lệnh thoại và đọc chính tả; mở đích đã cấu hình; TTS; đọc dẫn đường; hiệu chỉnh; giảm tốc gần mục tiêu; nhắc nghỉ; ghi benchmark và phiên đánh giá. Tính năng quét tự động tuần tự đã bị loại khỏi trải nghiệm theo quyết định phát triển trước đó, vì vậy không được tính là chức năng hiện có."),
          heading("3.2. Kiểm tra tự động", 3),
          p("Ngày 22/11/2026, chạy lệnh ` .\\.venv\\Scripts\\python.exe -m pytest ` tại thư mục dự án: 53 bài kiểm thử đạt. Các bài kiểm tra bao phủ logic lọc, luật cử chỉ, thời gian giữ/cooldown, dry_run và an toàn, định tuyến lệnh thoại/đích mở, ghi log, đặc trưng mặt, TTS nền, giảm tốc chính xác và nhắc nghỉ. Đây là bằng chứng về hành vi của các thành phần phần mềm trong môi trường kiểm thử; không chứng minh webcam nhận đúng trong mọi điều kiện hoặc người dùng có thể dùng lâu dài."),
          p("Không đưa ảnh người vào báo cáo. Nếu bổ sung ảnh giao diện ở bản nộp sau, cần chụp màn hình không có mặt người, loại thông tin cá nhân và ghi chú “Ảnh giao diện do nhóm dự án tự chụp”."),
          heading("3.3. Số liệu benchmark hiện có", 3),
          p("Hai tệp benchmark ngày 20/11/2026 được đọc để mô tả trạng thái thử nghiệm phần mềm. Đã bỏ 10 dòng đầu như khoảng khởi động khi tính trung vị và phân vị 95. Đây là log thăm dò, không có biên bản điều kiện thử, trạng thái tải máy hay cấu hình webcam kèm theo; vì thế các con số không phải so sánh công bằng giữa chế độ."),
          table([["Tệp log", "Số dòng phân tích", "FPS trung vị", "frame_ms trung vị / P95", "RAM trung vị → cuối (MB)", "CPU tiến trình trung vị", "Độ trễ hành động"],
                 ["benchmark_20261120_210348.csv", "6.130", "34,63", "28,88 / 52,63", "582,64 → 2.075,72", "66,5%", "Không có mẫu"],
                 ["benchmark_20261120_211043.csv", "2.189", "27,17", "36,80 / 64,11", "1.173,62 → 1.571,00", "223,2%", "Không có mẫu"]], [1900, 1050, 850, 1550, 1700, 1050, 900]),
          p("Bảng 4. Tóm tắt log benchmark hiện có. Nguồn: logs/benchmark_20261120_210348.csv và logs/benchmark_20261120_211043.csv; phép tổng hợp bằng Python.", italic=True),
          p("FPS là số khung hình/giây do logger ghi; frame_ms là thời gian xử lý một khung hình, P95 là phân vị 95 thực nghiệm; CPU là mức sử dụng của tiến trình và có thể vượt 100% trên máy nhiều lõi; RAM là bộ nhớ resident của tiến trình theo MB. Không có mẫu action_latency_ms nên chưa thể báo độ trễ thao tác. RAM cuối phiên cao hơn trung vị ở cả hai tệp; cần điều tra bằng thử nghiệm lặp có kiểm soát trước khi kết luận về rò rỉ bộ nhớ hay độ ổn định."),
          heading("3.4. Kết quả đánh giá độ chính xác", 3),
          p("Tệp logs/eval_20261120_211043.csv chỉ có tiêu đề cột; tệp JSON tương ứng có trials rỗng. Vì vậy hiện chưa có số liệu để tính accuracy, độ trễ theo hành động, ma trận nhầm lẫn cử chỉ hoặc tỷ lệ lỗi nhận dạng tiếng nói. Không suy diễn con số chính xác từ các bài unit test."),
          heading("3.5. Kế hoạch thử nghiệm tiếp theo", 3),
          p("Để có kết luận định lượng, cần cố định webcam, độ phân giải, khoảng cách, ánh sáng, cấu hình và phiên bản; ghi mỗi lượt với nhãn kỳ vọng, kết quả, thời gian từ tín hiệu đến phản hồi và ghi chú. Thử riêng từng kênh rồi thử tích hợp; lặp lại ở điều kiện sáng đủ/yếu và gần/xa. Với nhận dạng tiếng nói, dùng cùng danh sách câu tiếng Việt do người đọc nói tự nhiên và chấm WER hoặc tỷ lệ lệnh đúng. Báo số lượt, tỷ lệ, khoảng tin cậy hoặc ít nhất số lần đúng/tổng số; không chỉ báo phần trăm đơn lẻ."),
          p("Nếu thử với người tham gia, cần có sự đồng ý, bảo vệ dữ liệu, không lưu hình/âm thanh nếu không cần thiết, cho phép dừng khi mỏi/khó chịu, và không trình bày thử nghiệm nhỏ như bằng chứng hiệu quả y tế.")]

parts += [heading("4. Kết quả, kết luận và khả năng ứng dụng", 2),
          heading("4.1. Kết quả đạt được", 3),
          bullet("Hoàn thành nguyên mẫu desktop tiếng Việt tích hợp các đường giao tiếp AAC và thao tác máy tính bằng nhiều phương thức."),
          bullet("Xây dựng kiến trúc xử lý cục bộ với model có sẵn; dự án không thu thập dataset để huấn luyện mô hình."),
          bullet("Bổ sung cơ chế chạy an toàn: mô phỏng mặc định, xác nhận LIVE, ESC, tự ngắt khi mất dấu và trạng thái dự phòng cho thiết bị/phụ thuộc thiếu."),
          bullet("53/53 bài kiểm thử tự động đạt trong lần chạy 22/11/2026; log benchmark đã được tạo nhưng cần kiểm soát điều kiện và điều tra RAM tăng."),
          bullet("Chưa có lượt evaluation được ghi; chưa thể định lượng độ chính xác, khả năng sử dụng, độ mỏi, lợi ích giao tiếp hoặc mức phù hợp với từng nhóm người dùng."),
          heading("4.2. Kết luận", 3),
          p("Dự án đã tạo được nguyên mẫu kỹ thuật chạy trên máy tính Windows, tích hợp giao tiếp bằng câu mẫu/văn bản/giọng nói và một số điều khiển qua webcam. Kết quả 53 bài kiểm thử cho thấy các logic phần mềm được kiểm tra tự động đang hoạt động theo kỳ vọng của test. Các log hiệu năng chỉ cung cấp số liệu thăm dò và bộc lộ nhu cầu kiểm tra bộ nhớ, đo độ trễ hành động và tái lập kịch bản."),
          p("Kết luận phù hợp với bằng chứng hiện có là tính khả thi của một nguyên mẫu đa phương thức cục bộ. Chưa đủ bằng chứng để tuyên bố sản phẩm đã sẵn sàng thương mại, nhận dạng chính xác rộng rãi hoặc cải thiện độc lập chất lượng sống."),
          heading("4.3. Giá trị và hướng phát triển", 3),
          p("Nguyên mẫu có thể dùng để trình diễn các nguyên lý giao diện tiếp cận, lọc tín hiệu và điều khiển bằng landmarks; có thể tiếp tục phát triển thành công cụ thử nghiệm trong môi trường học tập và nghiên cứu. Trước triển khai thực tế cần: (1) sửa/đo lại mức dùng RAM qua phiên dài; (2) chạy đánh giá định lượng từng cử chỉ và từng lệnh thoại; (3) thử khả năng dùng với người thuộc nhóm đích có giám sát và sự đồng ý; (4) cải thiện hiệu chỉnh cá nhân, hướng dẫn, khả năng tương thích thiết bị và dự phòng; (5) rà giấy phép thư viện/model và bảo mật trước phân phối."),
          heading("TÀI LIỆU THAM KHẢO", 1),
          p("[1] Zhang, F. và cộng sự. MediaPipe Hands: On-device Real-time Hand Tracking. CVPR Workshop on Computer Vision for Augmented and Virtual Reality, 2020."),
          p("[2] Kartynnik, Y., Ablavatski, A., Grishchenko, I. và Grundmann, M. Real-time Facial Surface Geometry from Monocular Video on Mobile GPUs. arXiv:1907.06724, 2019."),
          p("[3] Casiez, G., Roussel, N. và Vogel, D. 1€ Filter: A Simple Speed-based Low-pass Filter for Noisy Input in Interactive Systems. Proceedings of CHI, 2012, tr. 2527–2530."),
          p("[4] Kim, G. và cộng sự. OpenAI Whisper: Robust Speech Recognition via Large-Scale Weak Supervision. Proceedings of ICML, 2023."),
          p("[5] Alpha Cephei. Vosk Speech Recognition API and offline speech recognition toolkit. Tài liệu phần mềm Vosk."),
          p("[6] Qt for Python. PySide6 documentation, Qt Widgets. Tài liệu chính thức của Qt for Python."),
          p("Các tài liệu tham khảo được dùng để định hướng kỹ thuật; báo cáo không sao chép hình minh họa hoặc đồ thị từ các nguồn này.", italic=True),
          heading("PHỤ LỤC A. HƯỚNG DẪN TÁI KIỂM TRA", 1),
          p("1. Mở PowerShell tại thư mục dự án D:\\2026.\n2. Chạy: .\\.venv\\Scripts\\python.exe -m pytest\n3. Ghi nhận số bài đạt/không đạt và phiên bản mã.\n4. Để thử thao tác an toàn, khởi chạy app từ mã nguồn bằng .\\run_app.bat; giữ chế độ thử nghiệm, xác nhận webcam và thử ESC. Chỉ thử LIVE sau khi đã kiểm tra dry_run và có người hỗ trợ."),
          p("5. Mỗi phiên đo mới cần tạo bản ghi evaluation có expected/predicted/correct/latency_ms/notes; benchmark cần ghi cả điều kiện máy và kịch bản. Không dùng log hiện tại để tuyên bố tỷ lệ chính xác."),
          p("Phụ lục này mô tả quy trình kiểm tra phần mềm; không thay thế đánh giá an toàn hoặc khả năng sử dụng với người dùng.", italic=True)]


def make_docx() -> None:
    body = "".join(parts) + '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1134" w:right="1134" w:bottom="1134" w:left="1701" w:header="567" w:footer="567" w:gutter="0"/></w:sectPr>'
    document = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document xmlns:w="{W}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><w:body>{body}</w:body></w:document>'
    styles = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="{W}">
<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:eastAsia="Times New Roman"/><w:sz w:val="26"/></w:rPr></w:rPrDefault><w:pPrDefault><w:pPr><w:spacing w:after="60" w:line="240" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>
<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>
<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/><w:pPr><w:keepNext/></w:pPr></w:style>
<w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/><w:basedOn w:val="Normal"/><w:pPr><w:keepNext/></w:pPr></w:style>
<w:style w:type="paragraph" w:styleId="Heading3"><w:name w:val="heading 3"/><w:basedOn w:val="Normal"/><w:pPr><w:keepNext/></w:pPr></w:style>
</w:styles>'''
    content_types = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/><Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/></Types>'''
    rels = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>'''
    doc_rels = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>'''
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(OUT, "w", ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", rels)
        zf.writestr("word/document.xml", document)
        zf.writestr("word/styles.xml", styles)
        zf.writestr("word/_rels/document.xml.rels", doc_rels)
    print(OUT)


if __name__ == "__main__":
    make_docx()
