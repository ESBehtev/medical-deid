"""Verify service discovery, readiness and real OCR from the frontend container."""

import os
import sys

import httpx


def main():
    url = os.environ["DEID_API_URL"]
    with httpx.Client(timeout=40) as client:
        ready = client.get(f"{url}/readyz").raise_for_status().json()
        if not ready["ocr"]:
            raise RuntimeError("Russian OCR is not ready")
        body = {"file": ("sample.txt", "Пациент: Учебнов Павел.".encode())}
        text = (
            client.post(f"{url}/api/v1/anonymize", files=body).raise_for_status().json()
        )
        if text["anonymized_text"] != "Пациент: [PERSON].":
            raise RuntimeError("Unexpected TXT masking result")
        if "--pdf-stdin" in sys.argv:
            scan = sys.stdin.buffer.read(10 * 1024 * 1024 + 1)
            if scan:
                body = {"file": ("synthetic.pdf", scan)}
                result = (
                    client.post(f"{url}/api/v1/anonymize", files=body)
                    .raise_for_status()
                    .json()
                )
                if (
                    "ocr_may_miss_text" not in result["warnings"]
                    or not result["entities"]
                ):
                    raise RuntimeError("The PDF did not pass through OCR and detection")
                print("Scanned PDF and OCR: OK")
        print("Service discovery, readiness and TXT masking: OK")


if __name__ == "__main__":
    main()
