"""Container-local mock. No request/body/header logging or persistence."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json


class Handler(BaseHTTPRequestHandler):
    count = 0
    def log_message(self, *args):
        pass

    def do_GET(self):
        encoded = json.dumps({"count": Handler.count}).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("content-length", "0")))
        data = json.loads(body)
        Handler.count += 1
        if data.get("stream"):
            self.send_response(200)
            self.send_header("content-type", "text/event-stream")
            self.end_headers()
            for byte in 'data: {"delta":"नमस्ते 🌍"}\n\ndata: [DONE]\n\n'.encode():
                self.wfile.write(bytes([byte]))
                self.wfile.flush()
        else:
            encoded = json.dumps({"ok": True, "message_count": len(data["messages"]), "input_bytes": len(body)}).encode()
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", 9099), Handler).serve_forever()
