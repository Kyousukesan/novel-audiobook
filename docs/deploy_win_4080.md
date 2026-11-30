# Windows + RTX 4080 (16GB) 部署指南

> 目标运行环境：**Windows 10/11 + NVIDIA RTX 4080 (16GB) + Intel i5-13600K + 32GB RAM**  
> 协同模式：**Mac 本机组织代码并推送 Git → Windows 4080 机器拉取代码并运行推理生产**

---

## 1. 硬件适配核心评估

| 硬件项 | 本机规格 | 关键限制与调优策略 |
| :--- | :--- | :--- |
| **GPU** | RTX 4080 16GB（Ada Lovelace） | • **旁白 MOSS-TTS 1.7B (BF16)**：峰值 4–6GB，直接原生跑。<br>• **对白 MOSS-TTSD 8B**：原生 BF16（19–23GB）会 OOM，**必须量化**（优先 **FP8**，次选 **INT8**，兜底 **INT4/NF4**），且单次对白上限收紧至 **400–500 字**。<br>• 必须开启**单卡互斥加载**（`exclusive_gpu: true`），严禁双模型常驻。 |
| **内存** | 32GB DDR4/DDR5 | 比原 64GB 方案减半：① WSL2 默认只分 50%（16GB），加载 8B 权重极易被 OOM Kill，**必须配置 `.wslconfig` 分配 24GB 内存 + 16GB Swap**；② 使用内置 **SQLite** 替代 Redis/PostgreSQL，节省常驻内存；③ 切换模型时务必彻底释放 CPU/GPU 内存。 |
| **CPU** | i5-13600K（14核 20线程） | 算力充裕，FFmpeg 响度统一、音频拼接与本地脚本调度毫无压力。 |
| **系统** | Windows 10/11 | **强烈推荐使用 WSL2 (Ubuntu 22.04/24.04)** 运行推理，避免 SGLang / FlashAttention / Triton 在原生 Windows 下的编译与兼容坑；若必须纯原生 Windows，请走第 5 节 Transformers 量化路径。 |

> ⚠️ **Windows 桌面显存提醒**：Windows 桌面（DWM）、浏览器硬件加速、壁纸引擎/录屏软件通常会占用 0.8–1.5GB 显存。运行 8B FP8/INT8 推理前，建议关闭不必要的图形程序，保证 `nvidia-smi` 空闲显存 **≥ 14.5GB**。

---

## 2. 推荐方案：WSL2 (Ubuntu) 部署步骤

### 2.1 Windows 宿主机准备

1. **升级 NVIDIA 显卡驱动**：安装最新 Game Ready 或 Studio 驱动（无需在 WSL2 内单独安装 Linux 驱动）。
2. **安装 WSL2 与 Ubuntu 22.04 / 24.04**（以管理员身份打开 PowerShell）：
   ```powershell
   wsl --install -d Ubuntu-24.04
   ```
3. **关键：配置 `.wslconfig` 防止 32GB 宿主机下加载 8B 权重 OOM**  
   在 Windows 用户目录 `C:\Users\<你的用户名>\.wslconfig` 新建或编辑文件：
   ```ini
   [wsl2]
   memory=24GB
   swap=16GB
   processors=12
   ```
   保存后在 PowerShell 重启 WSL 使配置生效：
   ```powershell
   wsl --shutdown
   ```

### 2.2 进入 WSL2 安装基础环境

打开 Ubuntu 终端，先验证 GPU 直通与内存上限：
```bash
nvidia-smi
free -h   # 确认 Mem 约为 24Gi，Swap 约为 16Gi
```

安装系统依赖（Git、FFmpeg、Python 3.12）：
```bash
sudo apt-get update
sudo apt-get install -y git ffmpeg python3.12 python3.12-venv python3-pip build-essential
```

### 2.3 拉取私有仓库并创建虚拟环境

> ⚠️ **性能提示**：务必将项目和模型放在 WSL2 的 Linux 文件系统内（如 `~/workspace/novel-audiobook`），**不要放在 `/mnt/c/` 或 `/mnt/d/`**，否则跨系统 IO 会大幅拖慢 8B 模型权重加载速度。

```bash
mkdir -p ~/workspace && cd ~/workspace

# 方式 A：使用 GitHub CLI（推荐）或 HTTPS/SSH 拉取私有仓库
git clone https://github.com/Kyousukesan/novel-audiobook.git
cd novel-audiobook

# 创建 Python 3.12 虚拟环境
python3.12 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip

# 安装核心依赖 + GPU 依赖（4080 推荐额外安装 bitsandbytes 作为 INT8/INT4 兜底）
pip install -e ".[gpu,dev]"
pip install bitsandbytes
```

验证 PyTorch CUDA 与本机单元测试：
```bash
python -c "import torch; print(torch.__version__, torch.cuda.is_available(), torch.cuda.get_device_name(0))"
pytest -v
```

---

## 3. 模型下载与 4080 量化配置

### 3.1 配置文件切换
复制环境变量模板并使用 4080 专用配置 [configs/gpu_4080.yaml](../configs/gpu_4080.yaml)：
```bash
cp .env.example .env
# 编辑 .env：设置 LLM_API_KEY、NOVEL_TTS_MODE=gpu
```

`configs/gpu_4080.yaml` 已针对 16GB 显存预设以下安全参数：
- `engines.exclusive_gpu: true`（强制旁白 / 对白互斥加载）
- `engines.moss_tts`：原生 `bfloat16`（1.7B 显存无压力）
- `engines.moss_ttsd.quantization: "fp8"`（首选 FP8；如当前框架不支持则改为 `int8` 或 `int4`）
- `engines.moss_ttsd.max_chars_per_task: 450`（防止长对话 KV Cache 撑爆 16GB）
- `engines.moss_ttsd.mem_fraction_static: 0.78`

### 3.2 下载模型权重（按官方最新模型卡核对）

```bash
mkdir -p models

# 1) 旁白引擎：MOSS-TTS Local 1.7B（约 3.4GB）
hf download OpenMOSS-Team/MOSS-TTS-Local-1.7B --local-dir ./models/MOSS-TTS-Local-1.7B

# 2) 多人对白引擎：MOSS-TTSD v1.0 8B + Audio Tokenizer（约 17GB）
hf download OpenMOSS-Team/MOSS-TTSD-v1.0 --local-dir ./models/MOSS-TTSD-v1.0
hf download OpenMOSS-Team/MOSS-Audio-Tokenizer --local-dir ./models/MOSS-Audio-Tokenizer
```

> 如需使用国内镜像加速下载，可在执行前设置：`export HF_ENDPOINT=https://hf-mirror.com`

### 3.3 阶段一：4080 显存与量化实测清单

在正式批量生产前，按优先级实测以下 3 档配置并记录到 `scripts/benchmark_4090.py`（同样适用于 4080）：

1. **MOSS-TTS 1.7B (BF16)**：500 字连续旁白 → 预期峰值显存 **4–6GB**。
2. **MOSS-TTSD 8B (FP8)**（首选）：验证 OpenMOSS SGLang 分支是否支持 `--quantization fp8`（4080 原生硬件加速）→ 预期峰值 **12–14GB**。
3. **MOSS-TTSD 8B (INT8 / INT4 兜底)**：若 SGLang 分支暂不支持 FP8 或显存吃紧，切换 `backend: transformers` + `quantization: int8`（~12–14GB）或 `int4`（~6–8GB），对比听感与 RTF 后定版。

---

## 4. 日常协同开发流（Mac 写代码 + Windows 4080 运行）

1. **Mac 本机**：编写/修改代码 → `pytest` 通过 → `git push origin main`。
2. **Windows 4080 (WSL2)**：
   ```bash
   cd ~/workspace/novel-audiobook
   git pull origin main
   source .venv/bin/activate
   ```
3. **小说文本与角色参考音频同步**：大文件不进 Git，可通过局域网共享、网盘或 `scp/rsync` 放入 `data/books/` 与 `data/voices/`。

---

## 5. 备选方案：纯原生 Windows 部署（不推荐，仅作兜底）

如果不想启用 WSL2，可在原生 Windows 直接运行，但**放弃 SGLang 与 FlashAttention-2**，仅走 Transformers + `bitsandbytes`（INT4/INT8）+ PyTorch SDPA：

1. 安装 **Python 3.12**（勾选 Add to PATH）、**Git for Windows**、**FFmpeg**（`winget install Gyan.FFmpeg`）。
2. 在 PowerShell 中拉取仓库并安装：
   ```powershell
   git clone https://github.com/Kyousukesan/novel-audiobook.git
   cd novel-audiobook
   py -3.12 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install --upgrade pip
   # 安装带 CUDA 的 PyTorch（请以 pytorch.org 最新 CUDA 12.x 命令为准）
   pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu124
   pip install -e ".[gpu,dev]" bitsandbytes
   ```
3. 将 `configs/gpu_4080.yaml` 中 `engines.moss_ttsd.backend` 设为 `transformers`，`quantization` 设为 `int4`（或 `int8`）。
