"""Package existing local research records without inventing measurements."""
from __future__ import annotations

import csv
import hashlib
import json
import shutil
import zipfile
from collections import Counter
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
LOGS = ROOT / "logs"
EVIDENCE = ROOT / "data" / "research_evidence"
RAW_BENCHMARK = EVIDENCE / "raw_benchmark_csv"
CONFIG_COPY = EVIDENCE / "config_snapshot"
ZIP_PATH = ROOT / "data" / "Project_research_data.zip"


def sha256(path: Path) -> str:
    """Return a file's SHA-256 digest for provenance checks."""
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_rows(path: Path) -> list[dict[str, str]]:
    """Read a UTF-8 CSV while preserving each recorded value as text."""
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def main() -> None:
    """Copy populated benchmark CSVs and rebuild an auditable ZIP archive."""
    RAW_BENCHMARK.mkdir(parents=True, exist_ok=True)
    CONFIG_COPY.mkdir(parents=True, exist_ok=True)
    for old in RAW_BENCHMARK.glob("benchmark_*.csv"):
        old.unlink()

    source_files: list[Path] = []
    for source in sorted(LOGS.glob("benchmark_*.csv")):
        rows = read_rows(source)
        if not rows:
            continue
        destination = RAW_BENCHMARK / source.name
        shutil.copy2(source, destination)
        source_files.append(source)

    settings = ROOT / "config" / "settings.yaml"
    if settings.exists():
        shutil.copy2(settings, CONFIG_COPY / "settings.yaml")

    index_path = EVIDENCE / "benchmark_index.csv"
    with index_path.open("w", encoding="utf-8-sig", newline="") as stream:
        fields = ("source_file", "packaged_file", "row_count", "first_timestamp",
                  "last_timestamp", "modes", "bytes", "sha256")
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for source in source_files:
            rows = read_rows(source)
            stamps = [row.get("timestamp", "") for row in rows if row.get("timestamp")]
            modes = Counter(row.get("mode", "") for row in rows)
            writer.writerow({
                "source_file": f"logs/{source.name}",
                "packaged_file": f"raw_benchmark_csv/{source.name}",
                "row_count": len(rows),
                "first_timestamp": min(stamps) if stamps else "",
                "last_timestamp": max(stamps) if stamps else "",
                "modes": json.dumps(dict(sorted(modes.items())), ensure_ascii=False),
                "bytes": source.stat().st_size,
                "sha256": sha256(source),
            })

    eval_csv = sorted(LOGS.glob("eval_*.csv"))
    eval_rows = sum(len(read_rows(path)) for path in eval_csv)
    eval_json = sorted(LOGS.glob("eval_*.json"))
    eval_trials = 0
    for path in eval_json:
        try:
            eval_trials += len(json.loads(path.read_text(encoding="utf-8")).get("trials", []))
        except (OSError, json.JSONDecodeError, AttributeError):
            continue

    inventory_path = EVIDENCE / "evidence_inventory.csv"
    with inventory_path.open("w", encoding="utf-8-sig", newline="") as stream:
        fields = ("evidence_type", "current_state", "source_or_location", "notes")
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows([
            {"evidence_type": "Benchmark kỹ thuật", "current_state": f"Đã có {len(source_files)} CSV có số đo, tổng {sum(len(read_rows(p)) for p in source_files)} dòng",
             "source_or_location": "logs/benchmark_*.csv; bản sao trong raw_benchmark_csv/",
             "notes": "Bản ghi hiệu năng trong quá trình chạy; không tự xem là thí nghiệm có kiểm soát."},
            {"evidence_type": "Đánh giá đúng/sai theo lượt", "current_state": f"CSV hiện có {len(eval_csv)} file, {eval_rows} lượt; JSON hiện có {len(eval_json)} file, {eval_trials} lượt",
             "source_or_location": "logs/eval_*.csv và logs/eval_*.json",
             "notes": "Hiện chưa có lượt đánh giá được ghi; mẫu trống được cung cấp để ghi dữ liệu thật."},
            {"evidence_type": "Cấu hình phần mềm", "current_state": "Có snapshot cấu hình hiện tại",
             "source_or_location": "config_snapshot/settings.yaml", "notes": "Ghi lại ngưỡng và lựa chọn phần mềm; không phải kết quả thử nghiệm."},
            {"evidence_type": "Ảnh/video người tham gia", "current_state": "Chưa đưa vào gói",
             "source_or_location": "Chưa có minh chứng phiên thử nghiệm đã được duyệt quyền riêng tư",
             "notes": "Chỉ bổ sung ảnh/video không lộ mặt, không chứa thông tin cá nhân và có chú thích nguồn."},
            {"evidence_type": "Nhật ký quá trình", "current_state": "Có mẫu trống để người thực hiện điền từ ghi chép thật",
             "source_or_location": "development_log_template.csv", "notes": "Không tự dựng lại ngày tháng hay sự kiện đã xảy ra."},
        ])

    ZIP_PATH.parent.mkdir(parents=True, exist_ok=True)
    if ZIP_PATH.exists():
        ZIP_PATH.unlink()
    with zipfile.ZipFile(ZIP_PATH, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(EVIDENCE.rglob("*")):
            if path.is_file():
                archive.write(path, path.relative_to(EVIDENCE.parent))
    print(f"Created: {ZIP_PATH}")
    print(f"Populated benchmark CSV files: {len(source_files)}")
    print(f"Benchmark records: {sum(len(read_rows(p)) for p in source_files)}")
    print(f"Recorded accuracy trials: {eval_rows}")


if __name__ == "__main__":
    main()
