"""Run optional neural OCR in a bounded subprocess."""

import io
import os
import subprocess
import sys

from PIL import ImageOps

from backend.extract import ExtractionError


def recognize_rapid(image, timeout):
    payload = io.BytesIO()
    ImageOps.exif_transpose(image).convert("RGB").save(payload, format="PNG")
    try:
        result = subprocess.run(
            [sys.executable, "-m", "backend.rapid_ocr"],
            input=payload.getvalue(),
            capture_output=True,
            timeout=timeout,
            check=True,
        )
    except subprocess.TimeoutExpired as exc:
        raise ExtractionError(504, "ocr_timeout") from exc
    except (OSError, subprocess.CalledProcessError) as exc:
        raise ExtractionError(503, "ocr_unavailable") from exc
    return result.stdout.decode("utf-8").strip()


def main():
    from rapidocr import RapidOCR

    ocr = RapidOCR(
        params={
            "Rec.model_path": os.environ["DEID_PPOCR_MODEL"],
            "Rec.rec_img_shape": [3, 48, 640],
            "EngineConfig.onnxruntime.intra_op_num_threads": 4,
            "EngineConfig.onnxruntime.inter_op_num_threads": 1,
        }
    )
    ocr._load_rec_model()
    resize = ocr.text_rec.resize_norm_img
    ocr.text_rec.rec_image_shape = [3, 48, 48]
    ocr.text_rec.resize_norm_img = lambda image, ratio: resize(
        image, max(640 / 48, 1.5 * ratio)
    )
    result = ocr(sys.stdin.buffer.read(), return_word_box=False)
    sys.stdout.write("\n".join(result.txts or ()))


if __name__ == "__main__":
    main()
