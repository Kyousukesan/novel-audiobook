"""TTS 引擎抽象基类（统一 load / unload / synthesize 生命周期以支持单卡互斥加载）。"""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path

from novel_tts.models.character import DialogueBatch
from novel_tts.models.ir import ScriptSegment


class BaseTTSEngine(ABC):
    @abstractmethod
    def load(self) -> None:
        """将模型加载到显存（或建立远端推理服务连接）。"""

    @abstractmethod
    def unload(self) -> None:
        """释放模型与显存（torch.cuda.empty_cache / gc.collect）。"""

    @abstractmethod
    def synthesize_segment(self, segment: ScriptSegment, output_path: Path) -> int:
        """合成单个片段并保存到 output_path，返回音频时长（毫秒）。"""

    def synthesize_dialogue_batch(self, batch: DialogueBatch, output_path: Path) -> int:
        """合成多人对白批次（MOSS-TTSD 使用），默认按单段兜底。"""
        if not batch.segments:
            raise ValueError("DialogueBatch 为空")
        return self.synthesize_segment(batch.segments[0], output_path)
