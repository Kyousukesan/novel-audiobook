#!/usr/bin/env bash
# 将不进入 Git 的大文件（参考音频、小说原文、本地 .env）通过 rsync 同步到远端 4090 机器
set -euo pipefail

if [[ -f .env ]]; then
  set -a
  source .env
  set +a
fi

: "${REMOTE_HOST:?请在 .env 中配置 REMOTE_HOST，例如 user@192.168.1.100}"
: "${REMOTE_DIR:?请在 .env 中配置 REMOTE_DIR，例如 /home/user/novel-tts}"

echo "==> 同步 data/voices/ 与 data/books/ 到 ${REMOTE_HOST}:${REMOTE_DIR}"
rsync -avz --progress data/voices/ "${REMOTE_HOST}:${REMOTE_DIR}/data/voices/"
rsync -avz --progress data/books/ "${REMOTE_HOST}:${REMOTE_DIR}/data/books/"
echo "==> 同步完成"
