"""阶段一：RTX 4090 显存峰值、RTF 与模型切换耗时基准测试脚本模板。"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path


def get_gpu_memory_mb() -> float:
    try:
        import torch

        if torch.cuda.is_available():
            return torch.cuda.max_memory_allocated() / (1024 * 1024)
    except ImportError:
        pass
    return 0.0


def main() -> None:
    parser = argparse.ArgumentParser(description="RTX 4090 双引擎显存与 RTF 基准测试")
    parser.add_argument("--output", type=Path, default=Path("data/outputs/benchmark_4090.json"))
    args = parser.parse_args()

    t0 = time.perf_counter()
    report = {
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "peak_vram_mb": round(get_gpu_memory_mb(), 2),
        "elapsed_sec": round(time.perf_counter() - t0, 3),
        "cases": {
            "narration_500_chars": {"status": "todo", "rtf": None, "peak_vram_mb": None},
            "dialogue_2_speakers_10_turns": {"status": "todo", "rtf": None, "peak_vram_mb": None},
            "dialogue_5_speakers_switch": {"status": "todo", "rtf": None, "peak_vram_mb": None},
            "model_switch_tts_to_ttsd": {"status": "todo", "switch_sec": None},
        },
        "note": "请在远端 4090 完成模型权重下载与引擎接入后填充真实推理测量。",
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"已生成基准测试模板报告: {args.output}")


if __name__ == "__main__":
    main()
