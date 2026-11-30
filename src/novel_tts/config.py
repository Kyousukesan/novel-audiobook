"""配置加载模块（YAML + 环境变量覆写）。"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, Field


class MossTTSConfig(BaseModel):
    model_version: str = "MOSS-TTS-Local-1.7B"
    model_path: str = "./models/MOSS-TTS-Local-1.7B"
    device: str = "cuda"
    dtype: str = "bfloat16"
    max_chars_per_task: int = 600
    audio_temperature: float = 0.85
    audio_top_p: float = 0.90
    audio_top_k: int = 60
    audio_repetition_penalty: float = 1.0


class MossTTSDConfig(BaseModel):
    model_version: str = "MOSS-TTSD-v1.0-8B"
    backend: str = "sglang"
    quantization: str = "none"  # none | fp8 | int8 | int4
    sglang_url: str = "http://127.0.0.1:30000"
    model_path: str = "./models/MOSS-TTSD-Fused"
    max_speakers_per_task: int = 5
    max_chars_per_task: int = 800
    mem_fraction_static: float = 0.80


class EnginesConfig(BaseModel):
    mode: str = "mock"
    exclusive_gpu: bool = True
    max_batch_before_switch: int = 20
    moss_tts: MossTTSConfig = Field(default_factory=MossTTSConfig)
    moss_ttsd: MossTTSDConfig = Field(default_factory=MossTTSDConfig)


class PauseConfig(BaseModel):
    same_type: int = 200
    narration_dialogue_switch: int = 350
    scene_break: int = 800


class AudioConfig(BaseModel):
    sample_rate: int = 24000
    channels: int = 1
    target_lufs: float = -16.0
    pause_ms: PauseConfig = Field(default_factory=PauseConfig)
    fade_ms: int = 15
    output_format: str = "mp3"
    bitrate: str = "128k"


class LLMConfig(BaseModel):
    provider: str = "openai_compatible"
    model: str = "gpt-4o-mini"
    temperature: float = 0.2
    max_chars_per_chunk: int = 2500
    api_key: str = ""
    base_url: str = "https://api.openai.com/v1"


class ProjectConfig(BaseModel):
    name: str = "novel-tts"
    data_dir: str = "./data"
    db_path: str = "./data/novel_tts.db"


class AppConfig(BaseModel):
    project: ProjectConfig = Field(default_factory=ProjectConfig)
    llm: LLMConfig = Field(default_factory=LLMConfig)
    engines: EnginesConfig = Field(default_factory=EnginesConfig)
    audio: AudioConfig = Field(default_factory=AudioConfig)


def load_config(config_path: str | Path = "configs/default.yaml") -> AppConfig:
    """加载 YAML 配置，并应用 .env / 环境变量覆写。"""
    load_dotenv()
    raw: dict[str, Any] = {}
    path = Path(config_path)
    if path.exists():
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}

    cfg = AppConfig.model_validate(raw)

    if env_mode := os.getenv("NOVEL_TTS_MODE"):
        cfg.engines.mode = env_mode
    if env_key := os.getenv("LLM_API_KEY"):
        cfg.llm.api_key = env_key
    if env_url := os.getenv("LLM_BASE_URL"):
        cfg.llm.base_url = env_url
    if env_model := os.getenv("LLM_MODEL"):
        cfg.llm.model = env_model
    if tts_path := os.getenv("MOSS_TTS_MODEL_PATH"):
        cfg.engines.moss_tts.model_path = tts_path
    if ttsd_path := os.getenv("MOSS_TTSD_MODEL_PATH"):
        cfg.engines.moss_ttsd.model_path = ttsd_path
    if sglang_url := os.getenv("MOSS_TTSD_SGLANG_URL"):
        cfg.engines.moss_ttsd.sglang_url = sglang_url

    return cfg
