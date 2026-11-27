# 中文小说 AI 配音系统（MOSS-TTS + MOSS-TTSD 双引擎）

将中文小说自动转化为多人角色有声书（独立旁白 + 多人对白），采用**本机组织代码与解析测试 + 远端 RTX 4090 运行 GPU 推理**的协同架构。

- 原始部署方案：[docs/小说AI配音系统_MOSS双引擎部署方案.md](docs/小说AI配音系统_MOSS双引擎部署方案.md)
- 方案评估与落地建议：[docs/architecture_review.md](docs/architecture_review.md)

## 项目结构

```text
├── configs/                # 流水线默认配置与角色声音档案模板
├── data/                   # 小说源文件、角色参考音频、输出产物（均不入 Git）
├── docs/                   # 架构方案与评估文档
├── scripts/                # 远端 4090 初始化、基准测试与 rsync 同步脚本
├── src/novel_tts/
│   ├── models/             # Audiobook Script IR、角色档案、场景级 [S1]~[S5] 映射
│   ├── ingest/             # TXT / EPUB / DOCX 导入与分章
│   ├── parser/             # LLM 剧本解析与角色归一
│   ├── scheduler/          # 任务状态存储与单卡互斥批量调度（默认 SQLite）
│   ├── engines/            # Mock / MOSS-TTS 1.7B / MOSS-TTSD 8B 引擎适配层
│   ├── audio/              # FFmpeg 响度统一、停顿拼接与 MP3/M4B 导出
│   └── cli.py              # CLI 统一入口
└── tests/                  # 本机无 GPU 可直接运行的单元测试
```

## 本机开发（macOS / 无 GPU）

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env

# 运行单元测试（IR 哈希、场景说话人槽位映射、>5人切分等）
pytest

# 使用 Mock 引擎验证命令行
novel-tts --help
```

## 远端 RTX 4090 部署（Ubuntu + CUDA）

```bash
# 1. 拉取私有仓库
git clone <你的私有仓库地址> novel-tts && cd novel-tts

# 2. 安装含 GPU 依赖的运行环境并下载模型权重（按脚本提示核对官方最新分支）
bash scripts/setup_remote_4090.sh

# 3. 阶段一：实测 4090 显存峰值、RTF 与模型切换耗时
python scripts/benchmark_4090.py --help
```

## 日常开发与同步流

1. 本机改代码、写测试、`pytest` 通过后 `git push` 到私有仓库；
2. 远端 4090 机器 `git pull` 获取最新代码；
3. 参考音频（`data/voices/`）与小说文件（`data/books/`）不进 Git，使用 `bash scripts/sync_to_remote.sh` 通过 `rsync` 同步。
