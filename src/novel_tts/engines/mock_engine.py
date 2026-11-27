"""本机无 GPU 联调用 Mock 引擎：生成短静音 WAV 文件用于端到端验证流水线。"""

from __future__ import annotations

import wave
from pathlib import Path

from novel_tts.engines.base import BaseTTSEngine
from novel_tts.models.ir import ScriptSegment


class MockTTSEngine(BaseTTSEngine):
    def __init__(self, sample_rate: int = 24000) -> None:
        self.sample_rate = sample_rate
        self._loaded = False

    def load(self) -> None:
        self._loaded = True

    def unload(self) -> None:
        self._loaded = False

    def synthesize_segment(self, segment: ScriptSegment, output_path: Path) -> int:
        if not self._loaded:
            raise RuntimeError("MockTTSEngine 尚未 load()")
        output_path.parent.mkdir(parents=True, exist_ok=True)
        # 按字数粗略估算时长（每字约 180ms，最短 300ms）
        duration_ms = max(300, min(len(segment.text) * 180, 10000))
        num_frames = int(self.sample_rate * duration_ms / 1000)

        with wave.open(str(output_path), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)  # 16-bit PCM
            wf.setframerate(self.sample_rate)
            wf.writeframes(b"\x00\x00" * num_frames)

        return duration_ms
