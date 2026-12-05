"""Fill known fields in the supplied IIIa report template without inventing results."""
from __future__ import annotations

from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile
from xml.etree import ElementTree as ET

SOURCE = Path(r"E:\Downloads\Phu_luc_IIIa_Bao_cao_ket_qua_du_an.docx")
OUTPUT = SOURCE.with_name("Phu_luc_IIIa_Bao_cao_ket_qua_du_an_da_dien.docx")
NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
ET.register_namespace("w", NS)
ET.register_namespace("r", "http://schemas.openxmlformats.org/officeDocument/2006/relationships")
W = f"{{{NS}}}"


def paragraph_text(paragraph: ET.Element) -> str:
    return "".join(node.text or "" for node in paragraph.iter(W + "t"))


def replace_node_text(root: ET.Element, old: str, new: str) -> None:
    matches = [node for node in root.iter(W + "t") if node.text == old]
    if not matches:
        raise ValueError(f"Text not found as a complete run: {old}")
    matches[0].text = new


def replace_paragraph(root: ET.Element, startswith: str, new_text: str) -> None:
    for paragraph in root.iter(W + "p"):
        if paragraph_text(paragraph).startswith(startswith):
            nodes = list(paragraph.iter(W + "t"))
            if not nodes:
                raise ValueError(f"Paragraph has no text runs: {startswith}")
            nodes[0].text = new_text
            for node in nodes[1:]:
                node.text = ""
            return
    raise ValueError(f"Paragraph not found: {startswith}")


def fill_document(xml: bytes) -> bytes:
    root = ET.fromstring(xml)

    # Competition form fields. Keep the city competition's stated field name.
    replace_node_text(root, "[Phần mềm hệ thống]", "Phần mềm hệ thống")
    replace_node_text(
        root,
        "[Phần mềm hệ thống – đối chiếu với Phụ lục 1 Thông tư 84/2026/TT-BGDĐT trước khi nộp]",
        "Phần mềm hệ thống (theo tên lĩnh vực trong kế hoạch cuộc thi cấp thành phố)",
    )

    # Versions observed in the project's .venv, with model/library distinctions explicit.
    replace_node_text(root, "[điền giấy phép]", "Apache License 2.0")
    replace_node_text(root, "[điền phiên bản, giấy phép]", "Vosk Python 0.3.45; Apache-2.0. Model: vosk-model-vn-0.4, Apache-2.0")
    # Same placeholder text occurs more than once in the reference list/table.
    replace_node_text(root, "[điền phiên bản, giấy phép]", "faster-whisper 1.2.1; MIT. Model small (CTranslate2), MIT")
    replace_node_text(root, "[điền phiên bản, giấy phép]", "pyttsx3 2.99; MPL-2.0. Piper chưa cài trong môi trường dự án")
    replace_node_text(root, "[điền phiên bản]", "OpenCV contrib 4.11.0.86 (Apache-2.0); NumPy 1.26.4 (BSD-3-Clause); PyYAML 6.0.3 (MIT)")
    replace_node_text(root, "[điền]", "6.12.0; LGPL-3.0-only/GPL-2.0-only/GPL-3.0-only theo lựa chọn giấy phép Qt")
    replace_node_text(
        root,
        "[điền hãng/mẫu webcam, độ phân giải, tốc độ khung hình, cấu hình máy]",
        "Cấu hình camera trong app: chỉ số 1, 640 × 480; hãng/mẫu webcam và FPS thực tế chưa được ghi. Máy phát triển: Intel Core i5-11400F (6 lõi), RAM 16 GB; Python 3.12.4",
    )
    replace_node_text(
        root,
        "[Nếu kịp thử nghiệm trước hạn nộp, bổ sung số liệu vào đây]",
        "",
    )
    replace_node_text(
        root,
        "[Điền nếu đã có thử nghiệm với người dùng, kèm phiếu đồng ý]",
        "Chưa tổ chức thử nghiệm người dùng có kiểm soát; chưa có phiếu đồng ý.",
    )

    # The student's contribution is limited to what the conversation supports;
    # disclose the AI-assisted implementation instead of claiming sole authorship.
    replace_node_text(
        root,
        "Học sinh tự thiết kế, lập trình",
        "Người thực hiện xác định yêu cầu, chạy thử và phản hồi; có trợ lý AI hỗ trợ viết/sửa mã",
    )
    replace_paragraph(
        root,
        "Học sinh tự thiết kế, tích hợp và lập trình:",
        "Người thực hiện xác định mục tiêu, yêu cầu chức năng và ánh xạ thao tác; chạy thử ứng dụng, cung cấp phản hồi lỗi và lựa chọn hướng cải tiến. Trong quá trình phát triển, Codex (trợ lý AI) đã hỗ trợ viết/sửa một số mã nguồn, cấu trúc xử lý, kiểm thử và biên tập báo cáo. MediaPipe, Vosk, faster-whisper và các công cụ TTS là công nghệ/model có sẵn; dự án không tự huấn luyện các model này. Việc dùng AI cần được khai báo trung thực tại Phiếu khai báo (Phụ lục VI).",
    )
    replace_paragraph(
        root,
        "Phạm vi: dự án là nguyên mẫu.",
        "Phạm vi: dự án là nguyên mẫu. Model nhận dạng là công cụ có sẵn, không huấn luyện lại. Người thực hiện xác định yêu cầu, ánh xạ, chạy thử và phản hồi; Codex hỗ trợ viết/sửa một số phần mã và biên tập báo cáo (xem mục IV.2 và Phiếu khai báo AI).",
    )

    # Replace source references' remaining version prompts.
    replace_node_text(root, "[điền phiên bản]", "Vosk 0.3.45; model tiếng Việt vosk-model-vn-0.4, Apache-2.0")
    replace_node_text(root, "[điền phiên bản]", "faster-whisper 1.2.1; model small CTranslate2, MIT")
    replace_node_text(root, "[điền phiên bản]", "PySide6 6.12.0; giấy phép LGPL/GPL theo lựa chọn Qt")
    replace_node_text(root, "[điền phiên bản]", "OpenCV contrib 4.11.0.86; NumPy 1.26.4; PyYAML 6.0.3; pyttsx3 2.99. Piper chưa cài")

    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def main() -> None:
    replacements: dict[str, bytes] = {}
    with ZipFile(SOURCE, "r") as src:
        replacements["word/document.xml"] = fill_document(src.read("word/document.xml"))
        with ZipFile(OUTPUT, "w", ZIP_DEFLATED) as dst:
            for info in src.infolist():
                dst.writestr(info, replacements.get(info.filename, src.read(info.filename)))

    # Validate package structure and ensure no fill-in prompts remain.
    with ZipFile(OUTPUT, "r") as result:
        doc = ET.fromstring(result.read("word/document.xml"))
        text = "\n".join(paragraph_text(p) for p in doc.iter(W + "p"))
        remaining = [line for line in text.splitlines() if "[điền" in line.lower() or "[nếu kịp" in line.lower() or "[phần mềm hệ thống" in line.lower()]
        if remaining:
            raise RuntimeError("Unfilled placeholders remain: " + " | ".join(remaining))
    print(OUTPUT)


if __name__ == "__main__":
    main()
