---
name: git-hygiene
description: Run cleanliness checks on the workspace before committing. Remove untracked files and sync with remote.
language: bash
---

# Git Hygiene Playbook

## Steps
1. Run status check: `git status -s`
2. Stash or remove untracked files: `git stash --include-untracked`
3. Check for remote updates: `git fetch --all`

## Edge Cases
- If untracked files should be ignored, add them to `.gitignore`.
- If unable to fetch, verify internet connection.
