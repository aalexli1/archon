"""
System Operations Tools: run_command, processes, packages.
"""

import os
import subprocess
import signal
from .base import _ensure_workspace, classify_action_safety, notify_human, WORKSPACE_DIR

_background_processes: dict = {}


def run_command(command: str, timeout: int = 60) -> dict:
    """Run a shell command in the workspace directory."""
    if not classify_action_safety("command", command):
        res = notify_human(
            message=f"🔒 Semantic Gating blocked command: '{command}'. Do you approve?",
            level=3
        )
        if not res.get("approved"):
            return {"success": False, "error": f"Command blocked by human: {res.get('human_response')}"}

    _ensure_workspace()
    try:
        result = subprocess.run(
            command, shell=True, capture_output=True, text=True,
            timeout=timeout, cwd=WORKSPACE_DIR
        )
        return {
            "success": result.returncode == 0,
            "exit_code": result.returncode,
            "stdout": result.stdout[-3000:] if result.stdout else "",
            "stderr": result.stderr[-3000:] if result.stderr else "",
        }
    except Exception as e:
        return {"success": False, "error": str(e)}


def start_process(command: str, name: str) -> dict:
    """ Start a long-running background process. """
    _ensure_workspace()
    global _background_processes

    if name in _background_processes:
        proc = _background_processes[name]["process"]
        if proc.poll() is None:
            return {"success": False, "error": f"Process '{name}' is already running (PID {proc.pid})"}
        else:
            del _background_processes[name]

    try:
        if hasattr(os, 'setsid'):
            proc = subprocess.Popen(
                command, shell=True,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                cwd=WORKSPACE_DIR,
                preexec_fn=os.setsid,
            )
        else:
            # Fallback for OS without setsid (like windows, though mac has it)
            proc = subprocess.Popen(
                command, shell=True,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                cwd=WORKSPACE_DIR,
            )
        _background_processes[name] = {"process": proc, "command": command}

        import time
        time.sleep(2)
        if proc.poll() is not None:
            stdout = proc.stdout.read().decode()[-1000:] if proc.stdout else ""
            stderr = proc.stderr.read().decode()[-1000:] if proc.stderr else ""
            del _background_processes[name]
            return {"success": False, "error": "Process crashed immediately", "stdout": stdout, "stderr": stderr}

        return {"success": True, "name": name, "pid": proc.pid}
    except Exception as e:
        return {"success": False, "error": str(e)}


def stop_process(name: str) -> dict:
    """Stop a background process."""
    global _background_processes

    if name not in _background_processes:
        return {"success": False, "error": f"No process named '{name}' is running."}

    proc = _background_processes[name]["process"]
    try:
        if proc.poll() is None:
            if hasattr(os, 'killpg') and hasattr(os, 'getpgid'):
                os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
            else:
                proc.terminate()
            proc.wait(timeout=5)
        del _background_processes[name]
        return {"success": True, "message": f"Process '{name}' stopped."}
    except Exception:
        try:
            if hasattr(os, 'killpg') and hasattr(os, 'getpgid'):
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            else:
                proc.kill()
            del _background_processes[name]
        except Exception:
            pass
        return {"success": True, "message": f"Process '{name}' force-killed."}


def install_package(package: str, manager: str = "pip") -> dict:
    """Install a package using pip or npm."""
    if manager == "pip":
        cmd = f"pip install {package}"
    elif manager == "npm":
        cmd = f"npm install {package}"
    else:
        return {"success": False, "error": f"Unknown package manager: {manager}"}

    try:
        result = subprocess.run(
            cmd, shell=True, capture_output=True, text=True,
            timeout=120, cwd=WORKSPACE_DIR
        )
        return {"success": result.returncode == 0, "stdout": result.stdout[-2000:], "stderr": result.stderr[-2000:]}
    except Exception as e:
        return {"success": False, "error": str(e)}
