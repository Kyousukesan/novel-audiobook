"""MOSS-TTS Local 1.7B 旁白引擎适配层（远端 RTX 4090 运行）。"""

from __future__ import annotations

import gc
from pathlib import Path

from novel_tts.config import MossTTSConfig
from novel_tts.engines.base import BaseTTSEngine
from novel_tts.models.ir import ScriptSegment


class MossTTSEngine(BaseTTSEngine):
    def __init__(self, config: MossTTSConfig) -> None:
        self.cfg = config
        self._model = None
        self._processor = None

    def load(self) -> None:
        try:
            import torch
        except ImportError as exc:
            raise RuntimeError(
                "当前环境未安装 GPU 依赖（torch），请在远端 4090 机器安装 `pip install -e '.[gpu]'`。"
            ) from exc

        if not torch.cuda.is_available():
            raise RuntimeError("未检测到 CUDA GPU，MOSS-TTS 需在远端 4090 机器运行。")

        # TODO(阶段一): 按 OpenMOSS/MOSS-TTS 官方仓库当前版本的模型卡与推理 API 接入加载逻辑
        raise NotImplementedError(
            f"请先在远端 4090 机器核对 OpenMOSS/MOSS-TTS 最新推理接口后补全加载逻辑（模型路径: {self.cfg.model_path}）。"
        )

    def unload(self) -> None:
        self._model = None
        self._processor = None
        gc.collect()
        try:
            import torch

            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except ImportError:
            pass

    def synthesize_segment(self, segment: ScriptSegment, output_path: Path) -> int:
        if self._model is None:
            raise RuntimeError("MossTTSEngine 尚未加载模型。")
        raise NotImplementedError("待阶段一接入 MOSS-TTS Local 1.7B 推理调用。")
