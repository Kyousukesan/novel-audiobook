"""阶段一双引擎真实试听脚本：生成「旁白(MOSS-TTS 1.7B) + 多人对白(MOSS-TTSD 8B)」有声书试听 MP3。"""

from __future__ import annotations

import time
from pathlib import Path

from novel_tts.audio import AudioPostProcessor
from novel_tts.config import load_config
from novel_tts.engines import MossTTSDEngine, MossTTSEngine
from novel_tts.models import DialogueBatch, EngineType, ScriptSegment, SegmentType


def get_peak_vram_gb() -> float:
    import torch

    if torch.cuda.is_available():
        return torch.cuda.max_memory_allocated() / (1024**3)
    return 0.0


def reset_peak_vram() -> None:
    import torch

    if torch.cuda.is_available():
        torch.cuda.reset_peak_memory_stats()


def main() -> None:
    cfg = load_config("configs/default.yaml")
    out_dir = Path("data/outputs/audition")
    out_dir.mkdir(parents=True, exist_ok=True)

    # 使用官方仓库自带的中文参考音频作为试听音色
    ref_narrator = Path("third_party/MOSS-TTS/assets/audio/reference_zh.wav")
    ref_male = Path("third_party/MOSS-TTS/assets/audio/reference_zh_0.wav")
    ref_female = Path("third_party/MOSS-TTS/assets/audio/reference_zh_1.wav")

    narration_1 = ScriptSegment(
        segment_id="aud_001",
        index=1,
        type=SegmentType.NARRATION,
        speaker_id="N001",
        text="夜幕低垂，细雨打在老旧的青石板路上。陈默站在巷口，望着窗前那盏始终没有熄灭的灯，眉头微微皱起。",
        emotion="calm",
        engine=EngineType.MOSS_TTS,
        reference_audio=str(ref_narrator),
    )
    narration_2 = ScriptSegment(
        segment_id="aud_003",
        index=3,
        type=SegmentType.NARRATION,
        speaker_id="N001",
        text="空气仿佛在这一刻凝固。屋檐上的雨水顺着瓦片滑落，滴答作响。",
        emotion="calm",
        engine=EngineType.MOSS_TTS,
        reference_audio=str(ref_narrator),
    )

    dialogue_segs = [
        ScriptSegment(
            segment_id="aud_002_a",
            index=2,
            type=SegmentType.DIALOGUE,
            speaker_id="S001",
            text="这么晚了，你为什么还站在这里淋雨？",
            emotion="tense",
            engine=EngineType.MOSS_TTSD,
            reference_audio=str(ref_male),
            reference_text="你好，请问有什么我可以帮您的吗？",
        ),
        ScriptSegment(
            segment_id="aud_002_b",
            index=2,
            type=SegmentType.DIALOGUE,
            speaker_id="S002",
            text="我在等你把当年的真相说清楚。今天不说明白，我不会走的。",
            emotion="sad",
            engine=EngineType.MOSS_TTSD,
            reference_audio=str(ref_female),
            reference_text="你好，请问有什么我可以帮您的吗？",
        ),
        ScriptSegment(
            segment_id="aud_002_c",
            index=2,
            type=SegmentType.DIALOGUE,
            speaker_id="S001",
            text="有些事，不知道反而比知道更安全。进来吧，外面太冷了。",
            emotion="calm",
            engine=EngineType.MOSS_TTSD,
            reference_audio=str(ref_male),
            reference_text="你好，请问有什么我可以帮您的吗？",
        ),
    ]
    dialogue_batch = DialogueBatch(
        segments=dialogue_segs,
        speaker_to_slot={"S001": "S1", "S002": "S2"},
    )

    wav_1 = out_dir / "01_narration.wav"
    wav_2 = out_dir / "02_dialogue.wav"
    wav_3 = out_dir / "03_narration.wav"

    # 1. 旁白引擎（MOSS-TTS 1.7B）互斥加载并生成
    print("==> [1/3] 加载 MOSS-TTS Local 1.7B 生成旁白...")
    reset_peak_vram()
    t0 = time.perf_counter()
    tts_engine = MossTTSEngine(cfg.engines.moss_tts)
    tts_engine.load()
    d1 = tts_engine.synthesize_segment(narration_1, wav_1)
    d3 = tts_engine.synthesize_segment(narration_2, wav_3)
    t_tts = time.perf_counter() - t0
    vram_tts = get_peak_vram_gb()
    tts_engine.unload()
    print(f"    旁白完成: {d1 + d3}ms 音频，耗时 {t_tts:.2f}s，峰值显存 {vram_tts:.2f} GB")

    # 2. 对白引擎（MOSS-TTSD 8B）互斥加载并生成多人连续对白
    print("==> [2/3] 加载 MOSS-TTSD v1.0 8B 生成多人对白...")
    reset_peak_vram()
    t1 = time.perf_counter()
    ttsd_engine = MossTTSDEngine(cfg.engines.moss_ttsd)
    ttsd_engine.load()
    d2 = ttsd_engine.synthesize_dialogue_batch(dialogue_batch, wav_2)
    t_ttsd = time.perf_counter() - t1
    vram_ttsd = get_peak_vram_gb()
    ttsd_engine.unload()
    print(f"    对白完成: {d2}ms 音频，耗时 {t_ttsd:.2f}s，峰值显存 {vram_ttsd:.2f} GB")

    # 3. FFmpeg 响度统一与拼接导出 MP3
    print("==> [3/3] FFmpeg 响度统一 (-16 LUFS) 与拼接导出...")
    final_mp3 = out_dir / "novel_audition.mp3"
    AudioPostProcessor(cfg.audio).concat_to_chapter([wav_1, wav_2, wav_3], final_mp3, pause_ms=350)
    print(f"==> 试听成品已生成: {final_mp3} ({final_mp3.stat().st_size / 1024:.1f} KB)")


if __name__ == "__main__":
    main()
