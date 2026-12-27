import base64
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Gateway(BaseHTTPRequestHandler):
    def do_POST(self):
        scheme, _, value = self.headers.get("Authorization", "").partition(" ")
        login, _, password = base64.b64decode(value).decode().partition(":")
        good = (scheme, self.path) == ("Basic", "/perodua/api/v1/batches") and password.startswith("made-up-")
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        body = json.dumps({"batch_id": 1} if good else {"code": "AUTH_INVALID"}).encode()
        self.send_response(202 if good else 401)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        print("batch", sys.argv[1], login, "taken" if good else "refused", flush=True)

    def log_message(self, *arguments):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8069), Gateway).serve_forever()
