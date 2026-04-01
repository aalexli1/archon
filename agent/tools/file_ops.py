"""
File Operations Tools: read, write, patch, search.
"""

import os
import subprocess
from .base import _resolve_path, _ensure_workspace, classify_action_safety, notify_human


def read_file(path: str) -> dict:
    """Read the contents of a file."""
    full_path = _resolve_path(path)
    try:
        with open(full_path, "r") as f:
            content = f.read()
        return {"success": True, "path": full_path, "content": content, "size": len(content)}
    except FileNotFoundError:
        return {"success": False, "error": f"File not found: {full_path}"}
    except Exception as e:
        return {"success": False, "error": str(e)}


def read_dir(path: str = ".") -> dict:
    """List the contents of a directory."""
    full_path = _resolve_path(path)
    try:
        entries = []
        for entry in sorted(os.listdir(full_path)):
            entry_path = os.path.join(full_path, entry)
            entries.append({
                "name": entry,
                "is_dir": os.path.isdir(entry_path),
                "size": os.path.getsize(entry_path) if os.path.isfile(entry_path) else None
            })
        return {"success": True, "path": full_path, "entries": entries}
    except Exception as e:
        return {"success": False, "error": str(e)}


def write_file(path: str, content: str) -> dict:
    """Write content to a file. Creates parent directories if needed."""
    if not classify_action_safety("write_file", path):
        res = notify_human(
            message=f"🔒 Semantic Gating blocked writing to: '{path}'. Do you approve?",
            level=3
        )
        if not res.get("approved"):
            return {"success": False, "error": f"Write blocked by human: {res.get('human_response')}"}

    full_path = _resolve_path(path)
    try:
        os.makedirs(os.path.dirname(full_path), exist_ok=True)
        with open(full_path, "w") as f:
            f.write(content)
        return {"success": True, "path": full_path, "bytes_written": len(content)}
    except Exception as e:
        return {"success": False, "error": str(e)}


def patch_file(path: str, search: str, replace: str) -> dict:
    """
    Surgical file edit: find `search` text in the file and replace it with `replace`.
    Only replaces the FIRST occurrence.
    """
    full_path = _resolve_path(path)
    try:
        with open(full_path, "r") as f:
            content = f.read()

        if search not in content:
            return {
                "success": False,
                "error": f"Search text not found in {path}. Use read_file to check exact content."
            }

        new_content = content.replace(search, replace, 1)

        with open(full_path, "w") as f:
            f.write(new_content)

        return {"success": True, "path": full_path, "replaced": 1}
    except Exception as e:
        return {"success": False, "error": str(e)}


def search_files(query: str, file_pattern: str = "*", max_results: int = 30) -> dict:
    """Search for a text pattern across all files in the workspace using grep."""
    _ensure_workspace()
    try:
        cmd = ["grep", "-rnI", "--include", file_pattern, query, "."]
        # We use WORKSPACE_DIR from base indirectly if we call it incwd, but let's import it if needed.
        from .base import WORKSPACE_DIR
        result = subprocess.run(
            cmd, capture_output=True, text=True,
            timeout=30, cwd=WORKSPACE_DIR
        )
        lines = result.stdout.strip().split("\n") if result.stdout.strip() else []
        lines = lines[:max_results]
        matches = []
        for line in lines:
            parts = line.split(":", 2)
            if len(parts) >= 3:
                matches.append({
                    "file": parts[0].lstrip("./"),
                    "line": int(parts[1]) if parts[1].isdigit() else 0,
                    "content": parts[2][:200]
                })
        return {"success": True, "matches": matches, "total": len(matches)}
    except subprocess.TimeoutExpired:
        return {"success": False, "error": "Search timed out after 30s"}
    except Exception as e:
        return {"success": False, "error": str(e)}
