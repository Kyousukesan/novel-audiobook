"""MOSS-TTSD v1.0 8B 多人对白引擎适配层（支持 SGLang 服务或本地 Transformers）。"""

from __future__ import annotations

import gc
from pathlib import Path

from novel_tts.config import MossTTSDConfig
from novel_tts.engines.base import BaseTTSEngine
from novel_tts.models.character import DialogueBatch
from novel_tts.models.ir import ScriptSegment


class MossTTSDEngine(BaseTTSEngine):
    def __init__(self, config: MossTTSDConfig) -> None:
        self.cfg = config
        self._ready = False

    def load(self) -> None:
        if self.cfg.backend == "sglang":
            # SGLang 模式：检查本地 30000 端口服务健康状态（或由调度脚本按需拉起/关闭）
            import httpx

            resp = httpx.get(f"{self.cfg.sglang_url.rstrip('/')}/health", timeout=5.0)
            resp.raise_for_status()
            self._ready = True
            return

        # Transformers 模式：按官方 OpenMOSS/MOSS-TTSD 最新接口加载
        raise NotImplementedError(
            f"请先在远端 4090 机器核对 OpenMOSS/MOSS-TTSD 最新推理接口（模型路径: {self.cfg.model_path}）。"
        )

    def unload(self) -> None:
        self._ready = False
        gc.collect()
        try:
            import torch

            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except ImportError:
            pass

    def synthesize_segment(self, segment: ScriptSegment, output_path: Path) -> int:
        batch = DialogueBatch(segments=[segment], speaker_to_slot={segment.speaker_id: "S1"})
        return self.synthesize_dialogue_batch(batch, output_path)

    def synthesize_dialogue_batch(self, batch: DialogueBatch, output_path: Path) -> int:
        if not self._ready:
            raise RuntimeError("MossTTSDEngine 尚未就绪。")
        # TODO(阶段一): 将 batch.format_ttsd_transcript() 与对应角色参考音频发送到 SGLang / TTSD 推理接口
        raise NotImplementedError("待阶段一实测 OpenMOSS SGLang 接口字段后补全请求体。")
