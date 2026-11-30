#!/usr/bin/env bash
# 远端 4090 机器一键拉取更新并回归测试脚本（沿用 /opt 既有项目规范）
set -euo pipefail

cd /opt/novel-audiobook
git fetch origin
git checkout main
git pull --ff-only origin main
source .venv/bin/activate
pip install -e ".[dev]" -q
pytest -q
echo "deploy ok: $(git log -1 --oneline)"
