"""Audiobook Script IR（统一剧本中间层）数据模型。"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class SegmentType(str, Enum):
    NARRATION = "narration"
    DIALOGUE = "dialogue"


class EngineType(str, Enum):
    MOSS_TTS = "moss_tts"
    MOSS_TTSD = "moss_ttsd"


class GenerationStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def compute_input_hash(
    text: str,
    speaker_id: str,
    engine: str,
    model_version: str,
    reference_audio: str = "",
    emotion: str = "neutral",
    extra_params: dict[str, Any] | None = None,
) -> str:
    """根据输入文本、音色与模型参数生成稳定的 SHA256 缓存键，用于幂等与局部重生成。"""
    payload = {
        "text": text.strip(),
        "speaker_id": speaker_id,
        "engine": engine,
        "model_version": model_version,
        "reference_audio": reference_audio,
        "emotion": emotion,
        "extra_params": extra_params or {},
    }
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


class ScriptSegment(BaseModel):
    segment_id: str = ""
    index: int
    type: SegmentType
    speaker_id: str
    text: str
    emotion: str = "neutral"
    engine: EngineType
    reference_audio: str = ""
    reference_text: str = ""
    model_version: str = ""
    generation_status: GenerationStatus = GenerationStatus.PENDING
    audio_path: str = ""
    duration_ms: int = 0
    retry_count: int = 0
    input_hash: str = ""
    created_at: datetime = Field(default_factory=_utc_now)
    updated_at: datetime = Field(default_factory=_utc_now)

    def ensure_hash(self, extra_params: dict[str, Any] | None = None) -> str:
        self.input_hash = compute_input_hash(
            text=self.text,
            speaker_id=self.speaker_id,
            engine=self.engine.value,
            model_version=self.model_version,
            reference_audio=self.reference_audio,
            emotion=self.emotion,
            extra_params=extra_params,
        )
        return self.input_hash


class SceneScript(BaseModel):
    book_id: str
    chapter_id: str
    scene_id: str
    segments: list[ScriptSegment] = Field(default_factory=list)

    def assign_stable_ids(self) -> None:
        """为场景内每个片段生成稳定 ID 与输入哈希。"""
        for seg in self.segments:
            if not seg.segment_id:
                seg.segment_id = f"{self.book_id}_{self.chapter_id}_{self.scene_id}_{seg.index:04d}"
            seg.ensure_hash()
