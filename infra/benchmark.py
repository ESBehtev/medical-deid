"""Measure the local API with synthetic TXT, DOCX and a scanned PDF."""

import argparse
import hashlib
import io
import json
import math
import time
import zipfile
from collections import Counter
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from xml.sax.saxutils import escape

TEXT = "Пациент: Учебнов Павел\nПочта: sample@example.test\nКонтроль через 14 дней."
BOUNDARY = "medical-deid-benchmark-94e37568"


def docx_fixture():
    paragraphs = "".join(
        f"<w:p><w:r><w:t>{escape(line)}</w:t></w:r></w:p>" for line in TEXT.splitlines()
    )
    parts = {
        "[Content_Types].xml": (
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Override PartName="/word/document.xml" ContentType="application/vnd.'
            'openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>'
        ),
        "word/document.xml": (
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            f"<w:body>{paragraphs}</w:body></w:document>"
        ),
    }
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, value in parts.items():
            archive.writestr(zipfile.ZipInfo(name), value)
    return buffer.getvalue()


def request_document(url, name, payload):
    head = (
        f'--{BOUNDARY}\r\nContent-Disposition: form-data; name="file"; filename="{name}"'
        "\r\nContent-Type: application/octet-stream\r\n\r\n"
    ).encode()
    body = head + payload + f"\r\n--{BOUNDARY}--\r\n".encode()
    return Request(
        f"{url}/api/v1/anonymize",
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={BOUNDARY}"},
    )


def percentile95(values):
    return (
        round(sorted(values)[math.ceil(len(values) * 0.95) - 1], 3) if values else None
    )


def measure(request, samples, warmup, expected_ocr, model):
    end_to_end = []
    api = []
    errors = Counter()
    window = 0.0
    for index in range(warmup + samples):
        started = time.perf_counter()
        try:
            with urlopen(request, timeout=45) as response:
                body = response.read()
            duration = time.perf_counter() - started
            data = json.loads(body)
            if (
                data["status"] != "ok"
                or data["model_version"] != model
                or ("ocr_may_miss_text" in data["warnings"]) != expected_ocr
                or not data["anonymized_text"]
            ):
                code = "unexpected_response"
            else:
                code = None
        except HTTPError as exc:
            duration = time.perf_counter() - started
            code = f"http_{exc.code}"
            exc.close()
        except (URLError, TimeoutError, OSError):
            duration = time.perf_counter() - started
            code = "transport_error"
        except (ValueError, KeyError, TypeError):
            duration = time.perf_counter() - started
            code = "invalid_response"
        if index < warmup:
            if code:
                raise RuntimeError(f"Warm-up for {model} failed: {code}")
            continue
        window += duration
        if code:
            errors[code] += 1
        else:
            end_to_end.append(duration * 1000)
            api.append(data["processing_ms"])
    return {
        "requests": samples,
        "successful": len(api),
        "errors": dict(errors),
        "error_rate": sum(errors.values()) / samples,
        "http_5xx": sum(n for code, n in errors.items() if code.startswith("http_5")),
        "p95_http_ms": percentile95(end_to_end),
        "p95_api_ms": percentile95(api),
        "successful_per_second": round(len(api) / window, 3),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:18512")
    parser.add_argument(
        "--pdf", type=Path, required=True, help="Synthetic image-only PDF"
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--samples", type=int, default=100, help="Requests per format")
    parser.add_argument(
        "--warmup", type=int, default=3, help="Warm-up requests per format"
    )
    args = parser.parse_args()
    if args.samples < 1 or args.warmup < 0:
        parser.error("--samples must be positive and --warmup nonnegative")
    url = args.url.rstrip("/")
    with urlopen(f"{url}/readyz", timeout=5) as response:
        ready = json.load(response)
    model = ready["model"]
    results = {}
    for name, payload in (
        ("synthetic.txt", TEXT.encode()),
        ("synthetic.docx", docx_fixture()),
        ("synthetic.pdf", args.pdf.read_bytes()),
    ):
        results[name] = {
            "sha256": hashlib.sha256(payload).hexdigest(),
            "bytes": len(payload),
            **measure(
                request_document(url, name, payload),
                args.samples,
                args.warmup,
                name.endswith(".pdf"),
                model,
            ),
        }
    report = {
        "model": model,
        "concurrency": 1,
        "warmup_per_format": args.warmup,
        "formats": results,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
