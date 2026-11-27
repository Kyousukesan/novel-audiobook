"""LLM 小说剧本解析器：将原文解析为结构化 Audiobook Script IR。"""

from __future__ import annotations

import json
import re

import httpx

from novel_tts.config import LLMConfig
from novel_tts.models.character import CharacterRegistry
from novel_tts.models.ir import EngineType, SceneScript, ScriptSegment, SegmentType

SYSTEM_PROMPT = """你是一个中文有声书剧本解析专家。
请将输入的小说片段解析为严格 JSON，输出格式如下：
{
  "segments": [
    {
      "type": "narration" | "dialogue",
      "speaker": "旁白 或 角色名",
      "text": "原文文本（不得增删改原文）",
      "emotion": "calm | angry | sad | happy | whisper | tense | neutral"
    }
  ]
}
规则：
1. 尽量按自然段或完整语义组织，不要把连续旁白碎拆成单句；
2. 必须优先使用已知角色表中的标准名称（别名归一）；
3. 严格输出合法 JSON，不要附带任何解释。
"""


class LLMNovelParser:
    def __init__(self, llm_config: LLMConfig, registry: CharacterRegistry) -> None:
        self.cfg = llm_config
        self.registry = registry

    def build_known_characters_hint(self) -> str:
        lines = []
        for ch in self.registry.characters:
            alias_str = f"（别名: {', '.join(ch.aliases)}）" if ch.aliases else ""
            lines.append(f"- {ch.speaker_id}: {ch.name}{alias_str} [{ch.description}]")
        return "\n".join(lines)

    def parse_scene(
        self,
        book_id: str,
        chapter_id: str,
        scene_id: str,
        raw_text: str,
    ) -> SceneScript:
        """调用 OpenAI 兼容接口解析场景；若未配置 API Key，抛出清晰提示。"""
        if not self.cfg.api_key:
            raise RuntimeError("未配置 LLM_API_KEY，请在 .env 中设置后再调用 LLM 解析。")

        user_prompt = (
            f"已知角色表：\n{self.build_known_characters_hint()}\n\n"
            f"请解析以下小说片段：\n{raw_text}"
        )
        resp = httpx.post(
            f"{self.cfg.base_url.rstrip('/')}/chat/completions",
            headers={"Authorization": f"Bearer {self.cfg.api_key}"},
            json={
                "model": self.cfg.model,
                "temperature": self.cfg.temperature,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt},
                ],
            },
            timeout=120.0,
        )
        resp.raise_for_status()
        content = resp.json()["choices"][0]["message"]["content"]
        data = json.loads(content)
        return self._to_scene_script(book_id, chapter_id, scene_id, data.get("segments", []))

    def parse_scene_rule_based(
        self,
        book_id: str,
        chapter_id: str,
        scene_id: str,
        raw_text: str,
    ) -> SceneScript:
        """无 LLM API Key 时的本地启发式解析（仅用于本机冒烟测试）。"""
        quote_re = re.compile(r'([“"「][^”"」]+[”"」])')
        raw_segments: list[dict[str, str]] = []
        for para in [p.strip() for p in raw_text.splitlines() if p.strip()]:
            parts = [p.strip() for p in quote_re.split(para) if p.strip()]
            for part in parts:
                if part[0] in '“"「' and part[-1] in '”"」':
                    raw_segments.append(
                        {
                            "type": "dialogue",
                            "speaker": "男主",
                            "text": part.strip('“”"「」'),
                            "emotion": "neutral",
                        }
                    )
                else:
                    raw_segments.append(
                        {
                            "type": "narration",
                            "speaker": "旁白",
                            "text": part,
                            "emotion": "calm",
                        }
                    )
        return self._to_scene_script(book_id, chapter_id, scene_id, raw_segments)

    def _to_scene_script(
        self,
        book_id: str,
        chapter_id: str,
        scene_id: str,
        raw_segments: list[dict[str, str]],
    ) -> SceneScript:
        segments: list[ScriptSegment] = []
        for idx, item in enumerate(raw_segments, start=1):
            seg_type = SegmentType(item.get("type", "narration"))
            engine = (
                EngineType.MOSS_TTS if seg_type == SegmentType.NARRATION else EngineType.MOSS_TTSD
            )
            speaker_name = item.get("speaker", "旁白")
            profile = self.registry.resolve_name(speaker_name)
            speaker_id = profile.speaker_id if profile else ("N001" if seg_type == SegmentType.NARRATION else "S_UNKNOWN")

            segments.append(
                ScriptSegment(
                    index=idx,
                    type=seg_type,
                    speaker_id=speaker_id,
                    text=item.get("text", "").strip(),
                    emotion=item.get("emotion", "neutral"),
                    engine=engine,
                    reference_audio=profile.reference_audio if profile else "",
                    reference_text=profile.reference_text if profile else "",
                    model_version=profile.model_version if profile else "",
                )
            )
        scene = SceneScript(
            book_id=book_id,
            chapter_id=chapter_id,
            scene_id=scene_id,
            segments=segments,
        )
        scene.assign_stable_ids()
        return scene
