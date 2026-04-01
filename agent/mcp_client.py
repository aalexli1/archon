import json
import os
import subprocess
import threading
from typing import Dict, Any

class MCPClient:
    """A lightweight persistent MCP client over stdio JSON-RPC."""

    def __init__(self, name: str, command: str, args: list):
        self.name = name
        self.command = command
        self.args = args
        self.process = None
        self.running = False
        self.request_id = 0
        self.responses: Dict[int, str] = {}
        self.lock = threading.Lock()

    def start(self):
        """Start the MCP server subprocess."""
        cmd = [self.command] + self.args
        try:
            self.process = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=1
            )
            self.running = True
            # Start background thread to read stdout
            threading.Thread(target=self._read_loop, daemon=True).start()
            print(f"✅ Launched MCP Server: {self.name}")
            return True
        except Exception as e:
            print(f"❌ Failed to launch MCP Server {self.name}: {e}")
            return False

    def stop(self):
        """Terminate the server subprocess."""
        self.running = False
        if self.process:
            self.process.terminate()
            self.process = None

    def _read_loop(self):
        while self.running and self.process:
            try:
                line = self.process.stdout.readline()
                if not line:
                    break
                try:
                    data = json.loads(line)
                    if "id" in data:
                        with self.lock:
                            self.responses[data["id"]] = data
                except json.JSONDecodeError:
                    # Log raw stderr or malformed lines if needed
                    pass
            except Exception:
                break

    def _send_request(self, method: str, params: dict, timeout: int = 15) -> dict:
        if not self.process:
            return {"success": False, "error": "Server not started"}

        with self.lock:
            self.request_id += 1
            req_id = self.request_id

        req = {
            "jsonrpc": "2.0",
            "id": req_id,
            "method": method,
            "params": params
        }

        try:
            self.process.stdin.write(json.dumps(req) + "\n")
            self.process.stdin.flush()
        except Exception as e:
            return {"success": False, "error": f"Write failed: {e}"}

        # Wait for response
        import time
        start = time.time()
        while time.time() - start < timeout:
            with self.lock:
                if req_id in self.responses:
                    return self.responses.pop(req_id)
            time.sleep(0.1)

        return {"success": False, "error": f"Timeout waiting for response to {method}"}

    def list_tools(self) -> dict:
        return self._send_request("tools/list", {})

    def call_tool(self, tool_name: str, arguments: dict) -> dict:
        return self._send_request("tools/call", {"name": tool_name, "arguments": arguments})


def load_mcp_config(config_path: str) -> dict:
    if not os.path.exists(config_path):
        return {}
    try:
        with open(config_path, "r") as f:
            return json.load(f)
    except Exception as e:
        print(f"⚠️ Failed to load MCP config: {e}")
        return {}

# Global registry of active client processes
active_clients: Dict[str, MCPClient] = {}

def get_or_start_client(name: str, config: dict) -> Dict[str, Any]:
    if name in active_clients:
        return active_clients[name]

    client = MCPClient(name, config["command"], config.get("args", []))
    if client.start():
        active_clients[name] = client
        return client
    return None
