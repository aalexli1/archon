---
name: web-ui-testing
description: Use Playwright in Python to perform visual validations, take screenshots, and click UI elements on running preview servers.
language: python
---

# Web UI automated Visual Validations Playbook

Use this playbook when you need to verify if a UI was built correctly, if it renders broken HTML, or contains visual bugs.

## Prerequisites
You need `pytest-playwright` and standard pytest installed:
```bash
pip install pytest-playwright
playwright install
```

## Python Snippet: Take a Screenshot

Save this snippet as `test_screenshot.py` and run it using python code execution or `run_command`:

```python
from playwright.sync_api import sync_playwright

def run():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        
        # Navigate to your local dev file or server
        page.goto("http://localhost:8000") # Or local path file:///...
        
        print(f"Loaded Page Title: {page.title()}")
        
        # Take a screenshot to verify layout
        page.screenshot(path="ui_preview.png")
        print("✅ Saved screenshot to 'ui_preview.png'")
        
        browser.close()

if __name__ == "__main__":
    run()
```

## Running the Verification
1. Start your local server (`npm run dev` or `python -m http.server 8000` in the background).
2. Execute the python snippet using `python3 test_screenshot.py`.
3. Read the visual output or logs to confirm rendering.

## Edge Cases
- **Port collisions**: If 8000 is taken, use 8001 or find active ports.
- **Headless failures**: Ensure you run in `headless=True` for containerized environments.
