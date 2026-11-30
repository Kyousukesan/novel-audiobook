#!/usr/bin/env bash
# 远端 Ubuntu + RTX 4090 环境初始化参考脚本
# 执行前请核对 OpenMOSS 官方仓库最新分支与依赖要求：
#   - https://github.com/OpenMOSS/MOSS-TTS
#   - https://github.com/OpenMOSS/MOSS-TTSD
#   - https://github.com/OpenMOSS/sglang
set -euo pipefail

echo "==> 1. 检查 GPU 与 FFmpeg"
nvidia-smi
command -v ffmpeg >/dev/null || { echo "请先安装 ffmpeg: sudo apt-get update && sudo apt-get install -y ffmpeg"; exit 1; }

echo "==> 2. 创建 Python 3.12 虚拟环境并安装核心 + GPU 依赖"
PYTHON_BIN=$(command -v python3.12 || command -v python3)
echo "使用 Python: ${PYTHON_BIN} ($(${PYTHON_BIN} --version))"
"${PYTHON_BIN}" -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -e ".[gpu,dev]"

echo "==> 3. 准备模型目录（请按需取消注释并核对官方最新仓库名）"
mkdir -p models third_party

cat <<'EOF'
------------------------------------------------------------
接下来请在远端 4090 机器按官方文档核对并执行：
1) 下载 MOSS-TTSD v1.0 与 Audio Tokenizer：
   hf download OpenMOSS-Team/MOSS-TTSD-v1.0 --local-dir ./models/MOSS-TTSD-v1.0
   hf download OpenMOSS-Team/MOSS-Audio-Tokenizer --local-dir ./models/MOSS-Audio-Tokenizer

2) 克隆并安装 OpenMOSS SGLang（核对最新分支名）：
   git clone https://github.com/OpenMOSS/sglang -b moss-ttsd-v1.0-with-cat third_party/sglang

3) 融合权重并启动 SGLang（注意先测 --mem-fraction-static）：
   sglang serve --model-path ./models/MOSS-TTSD-Fused --delay-pattern --trust-remote-code --port 30000 --host 127.0.0.1

4) 下载 MOSS-TTS Local 1.7B 并运行 scripts/benchmark_4090.py 测量峰值显存与 RTF。
------------------------------------------------------------
EOF
