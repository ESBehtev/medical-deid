"""Local single-request GLM-OCR worker for Apple Silicon."""

import io
from http.server import BaseHTTPRequestHandler, HTTPServer
from PIL import Image
from mlx_vlm import load, generate
from mlx_vlm.prompt_utils import apply_chat_template

LIMIT = 2048


class Handler(BaseHTTPRequestHandler):
    timeout = 10

    def log_message(self, *args):
        pass

    def reply(self, status, body=b""):
        self.send_response(status)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/health":
            self.reply(200, b"glm-ocr")
        else:
            self.reply(404)

    def do_POST(self):
        if self.path != "/ocr" or self.headers.get("Content-Type") != "image/png":
            return self.reply(400)
        try:
            n = int(self.headers.get("Content-Length", "0"))
            if not 0 < n <= 10 * 1024 * 1024:
                return self.reply(413)
            with Image.open(io.BytesIO(self.rfile.read(n)), formats=["PNG"]) as im:
                if max(im.size) > 1536:
                    return self.reply(413)
                image = im.convert("RGB")
            output = generate(
                model,
                processor,
                prompt,
                image=[image],
                max_tokens=LIMIT,
                temperature=0.0,
                verbose=False,
            )
            if output.generation_tokens >= LIMIT:
                return self.reply(422)
            data = output.text.strip().encode()
        except Exception as exc:
            print("OCR failed", type(exc).__name__, flush=True)
            return self.reply(503)
        self.reply(200, data)


if __name__ == "__main__":
    model, processor = load("artifacts/models/GLM-OCR-4bit")
    prompt = apply_chat_template(
        processor, model.config, "Text Recognition:", num_images=1
    )
    with HTTPServer(("127.0.0.1", 18089), Handler) as server:
        server.serve_forever()
