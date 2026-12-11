import http.server
import json
import os
import subprocess
import sys

PORT = 8000
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
GAME_SCRIPT = os.path.join(BASE_DIR, "fingerfruitninja.py")

game_process = None

HTML_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Finger Fruit Ninja - Live Server</title>
  <style>
    body {
      font-family: system-ui, -apple-system, sans-serif;
      background: #100b1e;
      color: #f8fafc;
      display: flex;
      align-items: center;
      justify-content: center;
      height: 100vh;
      margin: 0;
    }
    .card {
      background: #1b1330;
      border: 1px solid #00f5d4;
      border-radius: 12px;
      padding: 28px 32px;
      text-align: center;
      max-width: 420px;
    }
    h1 { margin-top: 0; color: #00f5d4; }
    button {
      background: #00f5d4;
      color: #100b1e;
      border: none;
      border-radius: 8px;
      padding: 12px 22px;
      font-size: 16px;
      font-weight: 700;
      cursor: pointer;
      margin: 8px 6px;
    }
    button.stop { background: #ff3444; color: #fff; }
    #status { margin-top: 14px; color: #b4bcd2; font-size: 14px; }
  </style>
</head>
<body>
  <div class="card">
    <h1>Finger Fruit Ninja</h1>
    <p>Launch the Python Pygame + MediaPipe game from this live server.</p>
    <button onclick="control('start')">Start Game</button>
    <button class="stop" onclick="control('stop')">Stop Game</button>
    <div id="status">Checking status...</div>
  </div>
  <script>
    async function control(action) {
      const res = await fetch('/api/' + action, { method: 'POST' });
      const data = await res.json();
      document.getElementById('status').textContent = data.message;
    }
    async function refresh() {
      const res = await fetch('/api/status');
      const data = await res.json();
      document.getElementById('status').textContent = data.message;
    }
    refresh();
  </script>
</body>
</html>
"""


class GameServerHandler(http.server.BaseHTTPRequestHandler):
    def _send_json(self, code, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/":
            body = HTML_PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/api/status":
            running = game_process is not None and game_process.poll() is None
            msg = "Game is running." if running else "Game is not running."
            self._send_json(200, {"running": running, "message": msg})
        else:
            self.send_error(404)

    def do_POST(self):
        global game_process
        if self.path == "/api/start":
            if game_process is not None and game_process.poll() is None:
                self._send_json(200, {"running": True, "message": "Game is already running."})
                return
            game_process = subprocess.Popen([sys.executable, GAME_SCRIPT], cwd=BASE_DIR)
            self._send_json(200, {"running": True, "message": "Game started!"})
        elif self.path == "/api/stop":
            if game_process is not None and game_process.poll() is None:
                game_process.terminate()
                game_process = None
                self._send_json(200, {"running": False, "message": "Game stopped."})
            else:
                self._send_json(200, {"running": False, "message": "Game is not running."})
        else:
            self.send_error(404)


if __name__ == "__main__":
    server = http.server.HTTPServer(("127.0.0.1", PORT), GameServerHandler)
    print(f"Live server running at http://127.0.0.1:{PORT}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        if game_process is not None and game_process.poll() is None:
            game_process.terminate()
        server.server_close()
