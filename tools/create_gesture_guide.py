"""Create the Vietnamese two-column gesture and voice command guide."""
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile
from xml.sax.saxutils import escape


OUT = Path(__file__).resolve().parents[1] / "dist" / "Huong_dan_cu_chi_lenh_va_hanh_dong.docx"
ROWS = [
    ("ĐẦU – MẮT – MIỆNG | Quay/ngẩng/cúi đầu", "Di chuyển con trỏ theo hướng đầu. Di chuyển chậm, giữ đầu gần vị trí trung tâm và hiệu chỉnh lại nếu con trỏ lệch."),
    ("ĐẦU – MẮT – MIỆNG | Nghiêng đầu trái", "Cuộn lên sau khi giữ nghiêng đủ thời gian; có khoảng nghỉ giữa các nhịp để tránh cuộn quá nhanh."),
    ("ĐẦU – MẮT – MIỆNG | Nghiêng đầu phải", "Cuộn xuống sau khi giữ nghiêng đủ thời gian."),
    ("ĐẦU – MẮT – MIỆNG | Nháy/wink có chủ đích", "Click phải tại vị trí con trỏ. Cần giữ ngưỡng/thời lượng theo cấu hình; chớp mắt tự nhiên được lọc để hạn chế bấm nhầm."),
    ("ĐẦU – MẮT – MIỆNG | Há miệng ngắn", "Click trái hoặc kích hoạt mục đang được trỏ tới."),
    ("ĐẦU – MẮT – MIỆNG | Há miệng giữ/lặp lại", "Bắt đầu kéo hoặc thả chuột nếu tính năng kéo bằng miệng được bật trong cấu hình. Khi mất dấu, app tự nhả nút chuột đang giữ."),
    ("ĐẦU – MẮT – MIỆNG | Há miệng lâu", "Thực hiện hành động phụ đã cấu hình; mặc định có thể đọc nội dung/trạng thái hiện tại bằng giọng đọc cục bộ."),
    ("CỬ CHỈ TAY | Rê lòng bàn tay", "Di chuyển con trỏ theo bàn tay. Bộ lọc làm mượt và vùng chết giúp giảm rung; khi mất tay, con trỏ dừng tại chỗ."),
    ("CỬ CHỈ TAY | Gập ngón trỏ (INDEX_CURL)", "Click trái tại vị trí hiện tại hoặc kích hoạt nút đang được trỏ tới; cần giữ ổn định đủ thời gian và qua chống lặp."),
    ("CỬ CHỈ TAY | Gập ngón giữa (MIDDLE_CURL)", "Click phải tại vị trí hiện tại."),
    ("CỬ CHỈ TAY | Cụp ngón cái (THUMB_CURL)", "Nháy đúp tại vị trí hiện tại."),
    ("CỬ CHỈ TAY | Giơ ngón trỏ (POINT_INDEX)", "Cuộn lên/xuống theo ánh xạ của chế độ tay đang chọn. Mặc định cấu hình chung: cuộn lên; chế độ Cuộn có thể đảo chiều."),
    ("CỬ CHỈ TAY | Giơ chữ V (VICTORY)", "Cuộn lên/xuống theo ánh xạ của chế độ tay đang chọn. Mặc định cấu hình chung: cuộn xuống; chế độ Cuộn có thể đảo chiều."),
    ("CỬ CHỈ TAY | Nắm tay rồi xòe tay", "Trong chế độ Kéo: nắm tay nhấn giữ chuột trái để kéo; xòe tay nhả chuột để thả."),
    ("CỬ CHỈ TAY | Giữ tư thế ổn định", "Cử chỉ chỉ được xác nhận sau số khung hình/thời gian giữ quy định; cooldown hạn chế kích hoạt liên tiếp ngoài ý muốn."),
    ("GIỌNG NÓI | “tiếp”, “lùi”", "Cuộn xuống hoặc cuộn lên một nhịp."),
    ("GIỌNG NÓI | “chọn”, “ô kê”", "Click trái/chọn mục đang được trỏ tới."),
    ("GIỌNG NÓI | “click trái”; “click phải”; “nháy đúp”", "Click trái; click phải; hoặc nháy đúp tại vị trí con trỏ."),
    ("GIỌNG NÓI | “bắt đầu kéo”; “thả chuột”", "Nhấn giữ chuột trái để bắt đầu kéo; nhả chuột để thả."),
    ("GIỌNG NÓI | “cuộn lên”; “cuộn xuống”; “chuyển cửa sổ”", "Cuộn trang lên/xuống; hoặc chuyển cửa sổ bằng Alt+Tab."),
    ("GIỌNG NÓI | “mở Word/Excel/Notepad/Chrome/Zalo…”", "Mở ứng dụng đã khai báo trong danh sách đích. Ứng dụng tương ứng phải được cài trên máy; Google/YouTube/Facebook/Messenger mở bằng trình duyệt mặc định."),
    ("GIỌNG NÓI | “thanh tìm kiếm”; “tìm kiếm”", "Đưa focus tới thanh tìm kiếm/địa chỉ theo phím tắt cấu hình và chuyển sang đọc chính tả để nhập từ khóa."),
    ("GIỌNG NÓI | “tìm kiếm [từ khóa]”; “tìm”", "Đưa từ khóa vào ô tìm kiếm; lệnh “tìm”/“enter” gửi tìm kiếm."),
    ("GIỌNG NÓI | “tìm trong trang”", "Focus chức năng tìm trong trang (Ctrl+F theo cấu hình)."),
    ("GIỌNG NÓI | “vào soạn thảo”; “soạn văn bản”; “tài liệu mới”", "Sẵn sàng đọc chính tả vào ô đang focus; “tài liệu mới” gửi Ctrl+N khi đang điều khiển thật."),
    ("GIỌNG NÓI | “bật chế độ nhập chữ/đọc chính tả”", "Chuyển sang chế độ đọc chính tả. Văn bản nhận dạng được nối vào nội dung và gửi tới ô đang focus trên Windows khi LIVE."),
    ("GIỌNG NÓI | Nói nội dung tự do khi đang đọc chính tả", "Nhập phần lời nói đã nhận dạng vào vùng soạn thảo của app và ô đang focus trên Windows (khi LIVE). Đây là nhận dạng offline; kết quả phụ thuộc micro, môi trường và model."),
    ("GIỌNG NÓI | “dừng gõ”; “chuyển sang lệnh”", "Thoát đọc chính tả và quay lại chế độ lệnh thoại."),
    ("GIỌNG NÓI | “đọc”; “đọc lại”", "Đọc lại nội dung hiện tại bằng TTS cục bộ nếu giọng đọc sẵn sàng."),
    ("GIỌNG NÓI | “chậm lại/chính xác”; “tốc độ bình thường”", "Bật/tắt chế độ chính xác: giảm tốc độ con trỏ và hỗ trợ hút nhẹ vào mục tiêu gần."),
    ("GIỌNG NÓI | “tắt chuột thật”; “bật chuột thật”", "Tắt/bật điều khiển Windows thật. Bật LIVE chỉ khi người dùng chủ động yêu cầu; trạng thái được báo trên giao diện."),
    ("GIỌNG NÓI | “mở ô gửi tin nhắn”; “tìm bạn bè”", "Chuyển tới vùng nhập tin nhắn hoặc tìm liên hệ bằng phím tắt cấu hình; kết quả phụ thuộc ứng dụng đang mở và focus hiện tại."),
    ("GIỌNG NÓI | “tắt máy”", "Chỉ khởi tạo yêu cầu chờ xác nhận; cần nói chính xác “xác nhận tắt máy” trong thời hạn hiển thị. “Hủy tắt máy” hoặc “hủy” để hủy yêu cầu/lịch tắt."),
    ("GIỌNG NÓI | “hủy”; “thôi”; “dừng lại”", "Hủy yêu cầu thoại đang chờ, yêu cầu tắt máy, hoặc thoát đọc chính tả tùy trạng thái hiện tại."),
    ("ĐIỀU KHIỂN AN TOÀN | ESC", "Dừng khẩn cấp ngay: ngắt điều khiển thật và giải phóng thao tác chuột đang giữ."),
    ("ĐIỀU KHIỂN AN TOÀN | Tạm khóa / mở khóa trên giao diện", "Tạm ngưng/tiếp tục nhận thao tác để tránh kích hoạt nhầm. Khi tạm khóa, thao tác chuột đang giữ được nhả."),
]


def paragraph(text: str, *, bold: bool = False, size: int = 20, color: str = "18243A") -> str:
    bold_xml = "<w:b/>" if bold else ""
    font = '<w:rFonts w:ascii="Arial" w:hAnsi="Arial" w:eastAsia="Arial" w:cs="Arial"/>'
    return (f'<w:p><w:pPr><w:spacing w:after="80"/></w:pPr><w:r><w:rPr>{font}{bold_xml}'
            f'<w:color w:val="{color}"/><w:sz w:val="{size}"/><w:szCs w:val="{size}"/>'
            f'</w:rPr><w:t xml:space="preserve">{escape(text)}</w:t></w:r></w:p>')


def make_cell(text: str, width: int, fill: str, bold: bool = False) -> str:
    return (f'<w:tc><w:tcPr><w:tcW w:w="{width}" w:type="dxa"/><w:shd w:fill="{fill}"/>'
            f'<w:vAlign w:val="center"/></w:tcPr>{paragraph(text, bold=bold, size=19)}</w:tc>')


def build_table() -> str:
    header = '<w:tr><w:trPr><w:tblHeader/><w:cantSplit/></w:trPr>'
    header += make_cell("Cử chỉ / câu lệnh sử dụng", 4200, "17365D", True).replace(
        '<w:color w:val="18243A"/>', '<w:color w:val="FFFFFF"/>')
    header += make_cell("Hành động tương ứng trên máy tính", 5400, "17365D", True).replace(
        '<w:color w:val="18243A"/>', '<w:color w:val="FFFFFF"/>') + '</w:tr>'
    body = []
    for i, (gesture, action) in enumerate(ROWS):
        fill = "DCEAF7" if i % 2 == 0 else "FFFFFF"
        body.append('<w:tr><w:trPr><w:cantSplit/></w:trPr>'
                    + make_cell(gesture, 4200, fill, True)
                    + make_cell(action, 5400, fill) + '</w:tr>')
    borders = ('<w:tblBorders><w:top w:val="single" w:sz="8" w:color="7890A8"/>'
               '<w:left w:val="single" w:sz="8" w:color="7890A8"/>'
               '<w:bottom w:val="single" w:sz="8" w:color="7890A8"/>'
               '<w:right w:val="single" w:sz="8" w:color="7890A8"/>'
               '<w:insideH w:val="single" w:sz="4" w:color="B7C7D8"/>'
               '<w:insideV w:val="single" w:sz="4" w:color="B7C7D8"/></w:tblBorders>')
    props = ('<w:tblPr><w:tblW w:w="0" w:type="auto"/><w:tblLayout w:type="fixed"/>'
             + borders + '<w:tblCellMar><w:top w:w="90" w:type="dxa"/>'
             '<w:start w:w="110" w:type="dxa"/><w:bottom w:w="90" w:type="dxa"/>'
             '<w:end w:w="110" w:type="dxa"/></w:tblCellMar></w:tblPr>')
    return (f'<w:tbl>{props}<w:tblGrid><w:gridCol w:w="4200"/><w:gridCol w:w="5400"/>'
            f'</w:tblGrid>{header}{"".join(body)}</w:tbl>')


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    body = (paragraph("BẢNG CỬ CHỈ, CÂU LỆNH VÀ HÀNH ĐỘNG", bold=True, size=32, color="087E8B")
            + paragraph("Hướng dẫn nhanh sử dụng Project trên Windows", size=22, color="52627A")
            + paragraph("Lưu ý: lệnh thoại cần bật micro và có model nhận dạng cục bộ. Lệnh điều khiển hệ thống chỉ thực hiện thật khi LIVE đang bật; nếu chạy thử an toàn, ứng dụng chỉ mô phỏng. Một số cử chỉ có thể thay đổi theo chế độ và ánh xạ trong cấu hình.", size=18, color="52627A")
            + build_table())
    document = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                f'<w:body>{body}<w:sectPr><w:pgSz w:w="12240" w:h="15840"/>'
                '<w:pgMar w:top="850" w:right="850" w:bottom="850" w:left="850"/>'
                '</w:sectPr></w:body></w:document>')
    styles = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
              '<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
              '<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Arial" w:hAnsi="Arial" '
              'w:eastAsia="Arial" w:cs="Arial"/><w:lang w:val="vi-VN"/></w:rPr></w:rPrDefault>'
              '</w:docDefaults></w:styles>')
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
    with ZipFile(OUT, "w", ZIP_DEFLATED) as docx:
        for name, content in parts.items():
            docx.writestr(name, content.encode("utf-8"))
    print(f"Created {OUT} with {len(ROWS) + 1} table rows")


if __name__ == "__main__":
    main()
