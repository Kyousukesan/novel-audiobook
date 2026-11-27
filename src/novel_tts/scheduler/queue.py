"""任务状态持久化（SQLite WAL 模式）与单卡 4090 模型互斥批量调度器。"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from novel_tts.engines.base import BaseTTSEngine
from novel_tts.models.ir import EngineType, GenerationStatus, ScriptSegment


class SQLiteTaskStore:
    """第一阶段轻量任务存储与队列（个人单机场景免 Redis 依赖）。"""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS segments (
                    segment_id TEXT PRIMARY KEY,
                    engine TEXT NOT NULL,
                    status TEXT NOT NULL,
                    input_hash TEXT NOT NULL,
                    audio_path TEXT DEFAULT '',
                    duration_ms INTEGER DEFAULT 0,
                    retry_count INTEGER DEFAULT 0,
                    payload_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_segments_engine_status ON segments(engine, status)"
            )

    def enqueue_segments(self, segments: list[ScriptSegment]) -> int:
        """幂等入队：若 segment_id 已存在且 input_hash 未变且已完成，则跳过。"""
        inserted = 0
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            for seg in segments:
                seg.ensure_hash()
                row = conn.execute(
                    "SELECT status, input_hash FROM segments WHERE segment_id = ?",
                    (seg.segment_id,),
                ).fetchone()
                if (
                    row is not None
                    and row["status"] == GenerationStatus.DONE.value
                    and row["input_hash"] == seg.input_hash
                ):
                    continue
                conn.execute(
                    """
                    INSERT INTO segments
                        (segment_id, engine, status, input_hash, audio_path, duration_ms, retry_count, payload_json, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(segment_id) DO UPDATE SET
                        engine=excluded.engine,
                        status=excluded.status,
                        input_hash=excluded.input_hash,
                        payload_json=excluded.payload_json,
                        updated_at=excluded.updated_at
                    """,
                    (
                        seg.segment_id,
                        seg.engine.value,
                        GenerationStatus.PENDING.value,
                        seg.input_hash,
                        seg.audio_path,
                        seg.duration_ms,
                        seg.retry_count,
                        seg.model_dump_json(),
                        now,
                    ),
                )
                inserted += 1
        return inserted

    def fetch_pending(self, engine: EngineType, limit: int = 20) -> list[ScriptSegment]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT payload_json FROM segments
                WHERE engine = ? AND status = ?
                ORDER BY segment_id ASC
                LIMIT ?
                """,
                (engine.value, GenerationStatus.PENDING.value, limit),
            ).fetchall()
        return [ScriptSegment.model_validate_json(r["payload_json"]) for r in rows]

    def mark_done(self, segment_id: str, audio_path: str, duration_ms: int) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json FROM segments WHERE segment_id = ?", (segment_id,)
            ).fetchone()
            if row is None:
                return
            data = json.loads(row["payload_json"])
            data["generation_status"] = GenerationStatus.DONE.value
            data["audio_path"] = audio_path
            data["duration_ms"] = duration_ms
            conn.execute(
                """
                UPDATE segments
                SET status = ?, audio_path = ?, duration_ms = ?, payload_json = ?, updated_at = ?
                WHERE segment_id = ?
                """,
                (
                    GenerationStatus.DONE.value,
                    audio_path,
                    duration_ms,
                    json.dumps(data, ensure_ascii=False),
                    now,
                    segment_id,
                ),
            )

    def mark_failed(self, segment_id: str) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE segments
                SET status = ?, retry_count = retry_count + 1, updated_at = ?
                WHERE segment_id = ?
                """,
                (GenerationStatus.FAILED.value, now, segment_id),
            )


class ExclusiveGPUDispatcher:
    """单 GPU 模型互斥调度器：同引擎批量消化完再卸载切换，降低冷启动损耗。"""

    def __init__(
        self,
        store: SQLiteTaskStore,
        engine_factory: Callable[[EngineType], BaseTTSEngine],
        output_dir: str | Path,
        batch_size: int = 20,
    ) -> None:
        self.store = store
        self.engine_factory = engine_factory
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.batch_size = batch_size

    def drain_all(self) -> dict[str, int]:
        """按引擎顺序依次清空待处理任务（先旁白，后对白）。"""
        summary = {"done": 0, "failed": 0}
        for engine_type in (EngineType.MOSS_TTS, EngineType.MOSS_TTSD):
            pending = self.store.fetch_pending(engine_type, limit=self.batch_size)
            if not pending:
                continue

            engine = self.engine_factory(engine_type)
            engine.load()
            try:
                while pending:
                    for seg in pending:
                        out_path = self.output_dir / f"{seg.segment_id}.wav"
                        try:
                            duration_ms = engine.synthesize_segment(seg, out_path)
                            self.store.mark_done(seg.segment_id, str(out_path), duration_ms)
                            summary["done"] += 1
                        except Exception:
                            self.store.mark_failed(seg.segment_id)
                            summary["failed"] += 1
                    pending = self.store.fetch_pending(engine_type, limit=self.batch_size)
            finally:
                engine.unload()
        return summary
