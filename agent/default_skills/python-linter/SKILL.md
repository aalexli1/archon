---
name: python-linter
description: Run flake8 and black to verify standard PEP8 style compliance. Use before submitting python pull requests or committing code.
language: bash
---

# Python Linter Playbook

## Steps
1. Install dependencies if missing: `pip install flake8 black`
2. Run flake8 check: `flake8 .`
3. Run black format check: `black --check .`

## Edge Cases
- If `flake8` fails, run `autopep8 --in-place` to auto-fix simple errors.
- If `black` fails, run `black .` to auto-format.
