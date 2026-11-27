"""novel-tts 统一命令行入口。"""

from __future__ import annotations

from pathlib import Path

import typer
from rich.console import Console

from novel_tts.config import load_config
from novel_tts.engines import MockTTSEngine, MossTTSDEngine, MossTTSEngine
from novel_tts.ingest import load_novel
from novel_tts.models import CharacterRegistry, EngineType
from novel_tts.parser import LLMNovelParser
from novel_tts.scheduler import ExclusiveGPUDispatcher, SQLiteTaskStore

app = typer.Typer(help="中文小说 AI 配音系统（MOSS-TTS + MOSS-TTSD 双引擎）")
console = Console()


@app.command()
def inspect_book(book_path: Path) -> None:
    """导入小说并检查分章情况（本机可直接运行）。"""
    chapters = load_novel(book_path)
    console.print(f"[green]成功导入 {len(chapters)} 个章节[/green]：{book_path.name}")
    for ch in chapters[:10]:
        console.print(f"  - {ch.chapter_id}: {ch.title} ({len(ch.content)} 字)")
    if len(chapters) > 10:
        console.print(f"  ... 其余 {len(chapters) - 10} 章已省略")


@app.command()
def smoke_run(
    text: str = typer.Option(
        '夜幕降临，城市陷入沉寂。他转过身，冷冷地说：“你为什么现在才回来？”',
        help="用于本机端到端冒烟测试的示例小说片段",
    ),
    config_path: Path = typer.Option(Path("configs/default.yaml"), help="配置文件路径"),
    characters_path: Path = typer.Option(Path("configs/characters.example.yaml"), help="角色档案路径"),
) -> None:
    """使用 Mock 引擎在本机跑通 解析 -> IR入库 -> 单卡互斥调度 -> 音频输出 闭环。"""
    cfg = load_config(config_path)
    registry = CharacterRegistry.from_yaml(characters_path)
    parser = LLMNovelParser(cfg.llm, registry)
    scene = parser.parse_scene_rule_based("smoke_book", "chapter_0001", "scene_0001", text)

    store = SQLiteTaskStore(cfg.project.db_path)
    enqueued = store.enqueue_segments(scene.segments)
    console.print(f"解析得到 [cyan]{len(scene.segments)}[/cyan] 个片段，本次入队 [cyan]{enqueued}[/cyan] 个。")

    def factory(engine_type: EngineType):
        if cfg.engines.mode == "mock":
            return MockTTSEngine(sample_rate=cfg.audio.sample_rate)
        if engine_type == EngineType.MOSS_TTS:
            return MossTTSEngine(cfg.engines.moss_tts)
        return MossTTSDEngine(cfg.engines.moss_ttsd)

    out_dir = Path(cfg.project.data_dir) / "outputs" / "smoke"
    dispatcher = ExclusiveGPUDispatcher(store=store, engine_factory=factory, output_dir=out_dir)
    result = dispatcher.drain_all()
    console.print(f"[green]调度完成[/green]：{result}，输出目录：{out_dir}")


if __name__ == "__main__":
    app()
