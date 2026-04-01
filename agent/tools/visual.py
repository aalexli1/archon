"""
Visual Verification Tools: screenshot, visual_verify.
"""

import os
from .base import _ensure_workspace, WORKSPACE_DIR


def screenshot(url: str, full_page: bool = False, wait_seconds: int = 2) -> dict:
    """Take a screenshot of a URL using a headless browser."""
    _ensure_workspace()
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return {"success": False, "error": "Playwright not installed."}

    screenshot_dir = os.path.join(WORKSPACE_DIR, ".agent", "screenshots")
    os.makedirs(screenshot_dir, exist_ok=True)

    import time
    filename = f"screenshot_{int(time.time())}.png"
    filepath = os.path.join(screenshot_dir, filename)

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1280, "height": 720})
            page.goto(url, wait_until="networkidle", timeout=15000)

            if wait_seconds > 0:
                time.sleep(wait_seconds)

            page.screenshot(path=filepath, full_page=full_page)
            title = page.title()
            browser.close()

        return {"success": True, "path": filepath, "title": title, "url": url}
    except Exception as e:
        return {"success": False, "error": str(e)}


def visual_verify(url: str, prompt: str = "", full_page: bool = False, wait_seconds: int = 2) -> dict:
    """Take a screenshot and analyze it with Gemini Vision."""
    shot = screenshot(url, full_page=full_page, wait_seconds=wait_seconds)
    if not shot.get("success"):
        return shot

    filepath = shot["path"]

    try:
        from google import genai
        from google.genai import types

        with open(filepath, "rb") as f:
            image_bytes = f.read()

        client = genai.Client()

        analysis_prompt = prompt or "Analyze this screenshot. Describe layout and bugs."

        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=[
                types.Content(
                    role="user",
                    parts=[
                        types.Part.from_bytes(data=image_bytes, mime_type="image/png"),
                        types.Part(text=analysis_prompt),
                    ]
                )
            ],
            config=types.GenerateContentConfig(temperature=0.2),
        )

        return {
            "success": True,
            "screenshot_path": filepath,
            "analysis": response.text if response.text else "No analysis.",
        }
    except Exception as e:
        return {"success": True, "screenshot_path": filepath, "analysis": f"Vision failed: {e}"}
