"""
Skill Operations Tools: save, list, read, run.
"""

import os
import subprocess
from .base import WORKSPACE_DIR


def _get_skills_dir() -> str:
    skills_dir = os.path.join(WORKSPACE_DIR, ".agent", "skills")
    os.makedirs(skills_dir, exist_ok=True)
    return skills_dir


def _parse_skill_md(skill_path: str) -> dict:
    with open(skill_path, "r") as f:
        content = f.read()

    metadata = {}
    body = content
    if content.startswith("---"):
        parts = content.split("---", 2)
        if len(parts) >= 3:
            for line in parts[1].strip().split("\n"):
                if ":" in line:
                    key, val = line.split(":", 1)
                    metadata[key.strip()] = val.strip()
            body = parts[2].strip()

    return {"metadata": metadata, "body": body}


def save_skill(name: str, description: str, instructions: str,
               script: str = "", language: str = "bash") -> dict:
    """Save a skill in SKILL.md format."""
    skills_dir = _get_skills_dir()
    skill_dir = os.path.join(skills_dir, name)
    os.makedirs(skill_dir, exist_ok=True)
    scripts_dir = os.path.join(skill_dir, "scripts")
    os.makedirs(scripts_dir, exist_ok=True)

    skill_md = f"""---
name: {name}
description: {description}
language: {language}
---

{instructions}
"""
    try:
        with open(os.path.join(skill_dir, "SKILL.md"), "w") as f:
            f.write(skill_md)

        if script:
            ext = ".sh" if language == "bash" else ".py"
            script_path = os.path.join(scripts_dir, f"run{ext}")
            shebang = "#!/usr/bin/env bash" if language == "bash" else "#!/usr/bin/env python3"
            with open(script_path, "w") as f:
                f.write(f"{shebang}\n# Skill: {name}\n\n{script}")
            os.chmod(script_path, 0o755)

        return {"success": True, "message": f"Skill '{name}' saved."}
    except Exception as e:
        return {"success": False, "error": str(e)}


def list_skills() -> dict:
    """List available skills (progressive disclosure stage 1)."""
    skills_dir = _get_skills_dir()
    skills = []

    if not os.path.exists(skills_dir):
        return {"success": True, "skills": [], "message": "No skills saved yet."}

    for entry in sorted(os.listdir(skills_dir)):
        skill_md_path = os.path.join(skills_dir, entry, "SKILL.md")
        if os.path.isdir(os.path.join(skills_dir, entry)) and os.path.exists(skill_md_path):
            parsed = _parse_skill_md(skill_md_path)
            skills.append({
                "name": parsed["metadata"].get("name", entry),
                "description": parsed["metadata"].get("description", "No description"),
                "language": parsed["metadata"].get("language", "bash"),
            })

    return {"success": True, "skills": skills, "count": len(skills)}


def read_skill(name: str) -> dict:
    """Read the full SKILL.md content (progressive disclosure stage 2)."""
    skills_dir = _get_skills_dir()
    skill_md_path = os.path.join(skills_dir, name, "SKILL.md")

    if not os.path.exists(skill_md_path):
        return {"success": False, "error": f"Skill '{name}' not found."}

    parsed = _parse_skill_md(skill_md_path)
    scripts_dir = os.path.join(skills_dir, name, "scripts")
    scripts = []
    if os.path.exists(scripts_dir):
        scripts = [f for f in os.listdir(scripts_dir) if not f.startswith(".")]

    return {
        "success": True,
        "name": name,
        "metadata": parsed["metadata"],
        "instructions": parsed["body"],
        "scripts": scripts,
    }


def run_skill(name: str, args: str = "") -> dict:
    """Execute a saved skill's script."""
    skills_dir = _get_skills_dir()
    skill_dir = os.path.join(skills_dir, name)
    skill_md_path = os.path.join(skill_dir, "SKILL.md")

    if not os.path.exists(skill_md_path):
        return {"success": False, "error": f"Skill '{name}' not found."}

    parsed = _parse_skill_md(skill_md_path)
    language = parsed["metadata"].get("language", "bash")

    scripts_dir = os.path.join(skill_dir, "scripts")
    ext = ".sh" if language == "bash" else ".py"
    script_path = os.path.join(scripts_dir, f"run{ext}")

    if not os.path.exists(script_path):
        return {"success": False, "error": "No executable script found."}

    cmd = f"bash {script_path} {args}" if language == "bash" else f"python3 {script_path} {args}"

    try:
        result = subprocess.run(
            cmd, shell=True, capture_output=True, text=True,
            timeout=120, cwd=WORKSPACE_DIR
        )
        return {
            "success": result.returncode == 0,
            "stdout": result.stdout[-3000:] if result.stdout else "",
            "stderr": result.stderr[-3000:] if result.stderr else "",
        }
    except Exception as e:
        return {"success": False, "error": str(e)}
