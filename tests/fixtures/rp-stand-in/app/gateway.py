import base64
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Gateway(BaseHTTPRequestHandler):
    def signs_in(self):
        scheme, _, value = self.headers.get("Authorization", "").partition(" ")
        login, _, password = base64.b64decode(value).decode().partition(":")
        return login, scheme == "Basic" and password.startswith("made-up-")

    def answer(self, status, found):
        body = json.dumps(found).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        _, good = self.signs_in()
        self.answer(*((404, {"code": "GATEWAY.BATCH_NOT_FOUND"}) if good else (401, {"code": "AUTH_INVALID"})))

    def do_POST(self):
        login, known = self.signs_in()
        good = known and self.path == "/perodua/api/v1/batches"
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        self.answer(*((202, {"batch_id": 1}) if good else (401, {"code": "AUTH_INVALID"})))
        print("batch", sys.argv[1], login, "taken" if good else "refused", flush=True)

    def log_message(self, *arguments):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8069), Gateway).serve_forever()
