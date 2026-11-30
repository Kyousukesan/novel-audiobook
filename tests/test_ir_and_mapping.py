"""本机无 GPU 可直接运行的核心单元测试：IR 哈希、场景说话人槽位映射与 >5 人切分、SQLite 调度。"""

from pathlib import Path

from novel_tts.engines import MockTTSEngine
from novel_tts.models import (
    CharacterRegistry,
    EngineType,
    SceneScript,
    ScriptSegment,
    SegmentType,
    split_dialogue_batches,
)
from novel_tts.scheduler import ExclusiveGPUDispatcher, SQLiteTaskStore


def test_ir_stable_ids_and_hash_changes() -> None:
    seg = ScriptSegment(
        index=1,
        type=SegmentType.NARRATION,
        speaker_id="N001",
        text="夜幕降临，城市逐渐安静下来。",
        emotion="calm",
        engine=EngineType.MOSS_TTS,
        model_version="MOSS-TTS-Local-1.7B",
    )
    scene = SceneScript(
        book_id="book_001",
        chapter_id="chapter_001",
        scene_id="scene_001",
        segments=[seg],
    )
    scene.assign_stable_ids()
    assert seg.segment_id == "book_001_chapter_001_scene_001_0001"
    h1 = seg.input_hash
    assert len(h1) == 64

    # 升级模型版本后 input_hash 必须变化，以支持选择性重生成
    seg.model_version = "MOSS-TTS-Local-v1.5-4B"
    h2 = seg.ensure_hash()
    assert h1 != h2


def test_split_dialogue_batches_respects_5_speaker_limit_and_order() -> None:
    # 7 个不同角色依次发言，必须被切分为 2 批（前 5 人 + 后 2 人），且保持原始顺序
    segs = [
        ScriptSegment(
            index=i,
            type=SegmentType.DIALOGUE,
            speaker_id=f"S00{i}",
            text=f"第{i}句对白",
            engine=EngineType.MOSS_TTSD,
        )
        for i in range(1, 8)
    ]
    batches = split_dialogue_batches(segs, max_speakers=5, max_chars=800)
    assert len(batches) == 2
    assert len(batches[0].speaker_to_slot) == 5
    assert batches[0].speaker_to_slot["S001"] == "S1"
    assert batches[0].speaker_to_slot["S005"] == "S5"
    assert len(batches[1].speaker_to_slot) == 2
    assert batches[1].speaker_to_slot["S006"] == "S1"
    assert batches[1].speaker_to_slot["S007"] == "S2"

    # 验证还原后的顺序与原文一致
    flattened_texts = [s.text for b in batches for s in b.segments]
    assert flattened_texts == [f"第{i}句对白" for i in range(1, 8)]


def test_character_registry_alias_resolution() -> None:
    registry = CharacterRegistry.from_yaml("configs/characters.example.yaml")
    assert registry.resolve_name("陈默").speaker_id == "S001"
    assert registry.resolve_name("晚晚").speaker_id == "S002"
    assert registry.resolve_name("旁白").speaker_id == "N001"


def test_sqlite_store_and_exclusive_dispatcher_mock(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    out_dir = tmp_path / "wavs"
    store = SQLiteTaskStore(db_path)

    segs = [
        ScriptSegment(
            segment_id="s1",
            index=1,
            type=SegmentType.NARRATION,
            speaker_id="N001",
            text="夜幕降临。",
            engine=EngineType.MOSS_TTS,
        ),
        ScriptSegment(
            segment_id="s2",
            index=2,
            type=SegmentType.DIALOGUE,
            speaker_id="S001",
            text="你来了。",
            engine=EngineType.MOSS_TTSD,
        ),
    ]
    assert store.enqueue_segments(segs) == 2

    dispatcher = ExclusiveGPUDispatcher(
        store=store,
        engine_factory=lambda _t: MockTTSEngine(),
        output_dir=out_dir,
    )
    res = dispatcher.drain_all()
    assert res == {"done": 2, "failed": 0}
    assert (out_dir / "s1.wav").exists()
    assert (out_dir / "s2.wav").exists()

    # 幂等性校验：相同 input_hash 再次入队应跳过已完成片段
    assert store.enqueue_segments(segs) == 0


def test_load_gpu_4080_config() -> None:
    from novel_tts.config import load_config

    cfg = load_config("configs/gpu_4080.yaml")
    assert cfg.engines.exclusive_gpu is True
    assert cfg.engines.moss_ttsd.quantization == "fp8"
    assert cfg.engines.moss_ttsd.max_chars_per_task == 450
    assert cfg.engines.moss_ttsd.mem_fraction_static == 0.78
