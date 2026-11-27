"""FFmpeg 音频后处理：统一采样率与响度、插入过渡停顿、拼接并导出 MP3 / M4B。"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

from novel_tts.config import AudioConfig


class AudioPostProcessor:
    def __init__(self, config: AudioConfig) -> None:
        self.cfg = config

    @staticmethod
    def ensure_ffmpeg() -> str:
        binary = shutil.which("ffmpeg")
        if not binary:
            raise RuntimeError("未找到 ffmpeg，请先安装（macOS: `brew install ffmpeg`，Ubuntu: `apt install ffmpeg`）。")
        return binary

    def normalize_segment(self, input_wav: Path, output_wav: Path) -> Path:
        """统一采样率、单声道、EBU R128 响度归一化，缓解双引擎声学断层。"""
        ffmpeg = self.ensure_ffmpeg()
        output_wav.parent.mkdir(parents=True, exist_ok=True)
        af_filter = f"loudnorm=I={self.cfg.target_lufs}:TP=-1.5:LRA=11"
        cmd = [
            ffmpeg,
            "-y",
            "-i",
            str(input_wav),
            "-ar",
            str(self.cfg.sample_rate),
            "-ac",
            str(self.cfg.channels),
            "-af",
            af_filter,
            str(output_wav),
        ]
        subprocess.run(cmd, check=True, capture_output=True)
        return output_wav

    def generate_silence(self, duration_ms: int, output_wav: Path) -> Path:
        ffmpeg = self.ensure_ffmpeg()
        duration_sec = duration_ms / 1000.0
        cmd = [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"anullsrc=r={self.cfg.sample_rate}:cl={'mono' if self.cfg.channels == 1 else 'stereo'}",
            "-t",
            f"{duration_sec:.3f}",
            str(output_wav),
        ]
        subprocess.run(cmd, check=True, capture_output=True)
        return output_wav

    def concat_to_chapter(
        self,
        segment_wavs: list[Path],
        output_file: Path,
        pause_ms: int | None = None,
    ) -> Path:
        """按顺序拼接片段并编码为目标格式（MP3 / M4B）。"""
        if not segment_wavs:
            raise ValueError("待拼接的音频片段列表为空")

        ffmpeg = self.ensure_ffmpeg()
        output_file.parent.mkdir(parents=True, exist_ok=True)
        gap = self.cfg.pause_ms.same_type if pause_ms is None else pause_ms

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            silence_wav = self.generate_silence(gap, tmp / "silence.wav") if gap > 0 else None
            concat_list = tmp / "concat.txt"

            lines: list[str] = []
            for idx, wav in enumerate(segment_wavs):
                norm_wav = self.normalize_segment(wav, tmp / f"norm_{idx:04d}.wav")
                lines.append(f"file '{norm_wav.resolve()}'")
                if silence_wav and idx < len(segment_wavs) - 1:
                    lines.append(f"file '{silence_wav.resolve()}'")

            concat_list.write_text("\n".join(lines), encoding="utf-8")

            codec_args = (
                ["-c:a", "aac", "-b:a", self.cfg.bitrate]
                if output_file.suffix.lower() == ".m4b"
                else ["-c:a", "libmp3lame", "-b:a", self.cfg.bitrate]
            )
            cmd = [
                ffmpeg,
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(concat_list),
                *codec_args,
                str(output_file),
            ]
            subprocess.run(cmd, check=True, capture_output=True)
        return output_file
