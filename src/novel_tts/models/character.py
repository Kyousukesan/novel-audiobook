"""全书角色声音档案管理与 TTSD 场景级说话人槽位映射（最多 5 人/任务）。"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml
from pydantic import BaseModel, Field

from novel_tts.models.ir import EngineType, ScriptSegment, SegmentType


class CharacterProfile(BaseModel):
    speaker_id: str
    name: str
    aliases: list[str] = Field(default_factory=list)
    role_type: SegmentType = SegmentType.DIALOGUE
    description: str = ""
    engine: EngineType = EngineType.MOSS_TTSD
    reference_audio: str = ""
    reference_text: str = ""
    model_version: str = ""
    manual_notes: str = ""


class CharacterRegistry(BaseModel):
    book_id: str
    book_title: str = ""
    characters: list[CharacterProfile] = Field(default_factory=list)

    @classmethod
    def from_yaml(cls, path: str | Path) -> "CharacterRegistry":
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
        return cls.model_validate(data)

    def to_yaml(self, path: str | Path) -> None:
        Path(path).write_text(
            yaml.safe_dump(self.model_dump(mode="json"), allow_unicode=True, sort_keys=False),
            encoding="utf-8",
        )

    def get_by_id(self, speaker_id: str) -> CharacterProfile | None:
        for ch in self.characters:
            if ch.speaker_id == speaker_id:
                return ch
        return None

    def resolve_name(self, name_or_alias: str) -> CharacterProfile | None:
        target = name_or_alias.strip()
        for ch in self.characters:
            if ch.name == target or target in ch.aliases:
                return ch
        return None


@dataclass
class DialogueBatch:
    """单个 MOSS-TTSD 生成任务：保留原始顺序且说话人数 <= max_speakers。"""

    segments: list[ScriptSegment] = field(default_factory=list)
    # 全书 speaker_id -> 当前任务槽位（如 "S1", "S2"...）
    speaker_to_slot: dict[str, str] = field(default_factory=dict)

    def format_ttsd_transcript(self) -> str:
        """按 [S1]...[S5] 槽位格式化当前批次对白文本。"""
        lines: list[str] = []
        for seg in self.segments:
            slot = self.speaker_to_slot[seg.speaker_id]
            lines.append(f"[{slot}]{seg.text}")
        return "\n".join(lines)


def split_dialogue_batches(
    dialogue_segments: list[ScriptSegment],
    max_speakers: int = 5,
    max_chars: int = 800,
) -> list[DialogueBatch]:
    """按自然对话边界切分连续对白，确保每批说话人数 <= max_speakers 且不打乱原文顺序。"""
    if max_speakers < 1:
        raise ValueError("max_speakers must be >= 1")

    batches: list[DialogueBatch] = []
    current_segs: list[ScriptSegment] = []
    current_speakers: dict[str, str] = {}
    current_chars = 0

    for seg in dialogue_segments:
        is_new_speaker = seg.speaker_id not in current_speakers
        would_exceed_speakers = is_new_speaker and len(current_speakers) >= max_speakers
        would_exceed_chars = bool(current_segs) and (current_chars + len(seg.text) > max_chars)

        if would_exceed_speakers or would_exceed_chars:
            batches.append(DialogueBatch(segments=current_segs, speaker_to_slot=current_speakers))
            current_segs = []
            current_speakers = {}
            current_chars = 0

        if seg.speaker_id not in current_speakers:
            slot_idx = len(current_speakers) + 1
            current_speakers[seg.speaker_id] = f"S{slot_idx}"

        current_segs.append(seg)
        current_chars += len(seg.text)

    if current_segs:
        batches.append(DialogueBatch(segments=current_segs, speaker_to_slot=current_speakers))

    return batches
