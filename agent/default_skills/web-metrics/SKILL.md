---
name: web-metrics
description: Measure page load times and response headers using curl or python. Useful for verifying speed requirements and metrics.
language: bash
---

# Web Performance Metrics Playbook

## Steps
1. Measure TTFB and total load time: `curl -w "@curl-format.txt" -o /dev/null -s http://localhost:8000`
2. Run code execution test for requests speed.

## Edge Cases
- If `curl-format.txt` is missing, you can use raw python speeds.
- If server is not running, start it using `npm run dev` or `python -m http.server`.
