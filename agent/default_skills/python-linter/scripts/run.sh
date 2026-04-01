#!/usr/bin/env bash
# Skill: python-linter
# Run flake8 and black style checks.

set -e

echo "🔍 Running Python Style Checks..."

if ! command -v flake8 &> /dev/null; then
    echo "⚠️ flake8 not found. Installing..."
    pip install flake8
fi

if ! command -v black &> /dev/null; then
    echo "⚠️ black not found. Installing..."
    pip install black
fi

echo "--- flake8 ---"
flake8 . --count --select=E9,F63,F7,F82 --show-source --statistics || echo "🔴 flake8 failed"

echo "--- black ---"
black --check . || echo "🔴 black failed"

echo "✅ Style checks finished."
