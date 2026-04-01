import http.server
import socketserver
import json
import os
import sqlite3
import urllib.parse

PORT = 8080

class DashboardHandler(http.server.SimpleHTTPRequestHandler):
    """Zero-dependency HTTP Handler for reading memory.db"""

    def _get_db_conn(self):
        workspace = os.environ.get("AGENT_WORKSPACE", os.path.expanduser("~/agent-workspace"))
        db_path = os.path.join(workspace, ".agent", "agent.db")
        if not os.path.exists(db_path):
            return None
        return sqlite3.connect(db_path)

    def do_GET(self):
        parsed_url = urllib.parse.urlparse(self.path)
        
        if parsed_url.path == "/api/goals":
            self._handle_api_goals()
        elif parsed_url.path == "/api/cycles":
            self._handle_api_cycles()
        elif parsed_url.path == "/" or parsed_url.path == "/index.html":
            self._handle_static_html()
        else:
            # Fallback to standard handler for other assets if any
            super().do_GET()

    def _handle_api_goals(self):
        conn = self._get_db_conn()
        if not conn:
            self._send_json({"error": "No database found"}, 404)
            return

        try:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM goals ORDER BY parent_goal_id ASC")
            rows = cursor.fetchall()
            goals = [dict(r) for r in rows]
            self._send_json({"result": goals})
        except Exception as e:
            self._send_json({"error": str(e)}, 500)
        finally:
            conn.close()

    def _handle_api_cycles(self):
        conn = self._get_db_conn()
        if not conn:
            self._send_json({"error": "No database found"}, 404)
            return

        try:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM cycles ORDER BY cycle_id DESC LIMIT 20")
            rows = cursor.fetchall()
            cycles = [dict(r) for r in rows]
            self._send_json({"result": cycles})
        except Exception as e:
            self._send_json({"error": str(e)}, 500)
        finally:
            conn.close()

    def _handle_static_html(self):
        framework_dir = os.path.dirname(os.path.abspath(__file__))
        html_path = os.path.join(framework_dir, "dashboard_assets", "index.html")
        
        if not os.path.exists(html_path):
            # Fallback inline HTML if file missing
            self._send_html("<html><body><h1>Agent Dashboard Read-Only (Local)</h1><p>index.html not found.</p></body></html>")
            return

        try:
            with open(html_path, "r") as f:
                content = f.read()
            self._send_html(content)
        except Exception as e:
            self._send_html(f"<html><body><h1>Error loading index.html</h1><p>{e}</p></body></html>", 500)

    def _send_json(self, data, status=200):
        self.send_response(status)
        self.send_header("Content-type", "application/json")
        self.send_header("Access-Control-Allow-Origin", "*") # Allow CORS for test runs
        self.end_headers()
        self.wfile.write(json.dumps(data).encode("utf-8"))

    def _send_html(self, html, status=200):
        self.send_response(status)
        self.send_header("Content-type", "text/html")
        self.end_headers()
        self.wfile.write(html.encode("utf-8"))


def start_server(port=PORT):
    handler = DashboardHandler
    # Allow port reuse to avoid 'address already in use' during development restarts
    socketserver.TCPServer.allow_reuse_address = True
    with socketserver.TCPServer(("", port), handler) as httpd:
        print(f"📡 Status Dashboard running on http://localhost:{port}")
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\n👋 Stopping dashboard.")
            httpd.server_close()

if __name__ == "__main__":
    start_server()
