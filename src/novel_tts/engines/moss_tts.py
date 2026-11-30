"""MOSS-TTS Local 1.7B 旁白引擎适配层（基于 Transformers 原生推理）。"""

from __future__ import annotations

import gc
import importlib.util
from pathlib import Path

from novel_tts.config import MossTTSConfig
from novel_tts.engines.base import BaseTTSEngine
from novel_tts.models.ir import ScriptSegment


def _resolve_attn_implementation(device: str, dtype) -> str:
    import torch

    if (
        device == "cuda"
        and importlib.util.find_spec("flash_attn") is not None
        and dtype in {torch.float16, torch.bfloat16}
    ):
        major, _ = torch.cuda.get_device_capability()
        if major >= 8:
            return "flash_attention_2"
    if device == "cuda":
        return "sdpa"
    return "eager"


class MossTTSEngine(BaseTTSEngine):
    def __init__(self, config: MossTTSConfig) -> None:
        self.cfg = config
        self._model = None
        self._processor = None
        self._device = "cpu"

    def load(self) -> None:
        try:
            import torch
            from transformers import AutoModel, AutoProcessor
        except ImportError as exc:
            raise RuntimeError(
                "当前环境未安装 GPU 依赖（torch / transformers），请先执行 `pip install -e '.[gpu,dev]'`。"
            ) from exc

        if self.cfg.device == "cuda" and not torch.cuda.is_available():
            raise RuntimeError("未检测到 CUDA GPU，无法在 cuda 上加载 MOSS-TTS。")

        torch.backends.cuda.enable_cudnn_sdp(False)
        torch.backends.cuda.enable_flash_sdp(True)
        torch.backends.cuda.enable_mem_efficient_sdp(True)
        torch.backends.cuda.enable_math_sdp(True)

        self._device = self.cfg.device if torch.cuda.is_available() else "cpu"
        dtype = torch.bfloat16 if self._device == "cuda" else torch.float32
        attn_impl = _resolve_attn_implementation(self._device, dtype)

        self._processor = AutoProcessor.from_pretrained(
            self.cfg.model_path,
            trust_remote_code=True,
        )
        if hasattr(self._processor, "audio_tokenizer") and self._processor.audio_tokenizer is not None:
            self._processor.audio_tokenizer = self._processor.audio_tokenizer.to(self._device)

        self._model = AutoModel.from_pretrained(
            self.cfg.model_path,
            trust_remote_code=True,
            attn_implementation=attn_impl,
            torch_dtype=dtype,
        ).to(self._device)
        self._model.eval()

    def unload(self) -> None:
        self._model = None
        self._processor = None
        gc.collect()
        try:
            import torch

            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except ImportError:
            pass

    def synthesize_segment(self, segment: ScriptSegment, output_path: Path) -> int:
        if self._model is None or self._processor is None:
            raise RuntimeError("MossTTSEngine 尚未加载模型。")

        import torch
        import torchaudio

        output_path.parent.mkdir(parents=True, exist_ok=True)
        ref_list = [segment.reference_audio] if segment.reference_audio and Path(segment.reference_audio).exists() else None
        if ref_list:
            msg = self._processor.build_user_message(text=segment.text, reference=ref_list)
        else:
            msg = self._processor.build_user_message(text=segment.text)

        batch = self._processor([[msg]], mode="generation")
        input_ids = batch["input_ids"].to(self._device)
        attention_mask = batch["attention_mask"].to(self._device)

        sr = int(self._processor.model_config.sampling_rate)
        # 动态限制 max_new_tokens，防止短句丢失 EOS 后无限生成杂音（约 12.5 tokens/s）
        max_tokens = min(2048, max(120, len(segment.text) * 8))
        max_allowed_ms = max(8000, len(segment.text) * 700)

        for attempt in range(3):
            with torch.no_grad():
                outputs = self._model.generate(
                    input_ids=input_ids,
                    attention_mask=attention_mask,
                    max_new_tokens=max_tokens,
                    audio_temperature=self.cfg.audio_temperature,
                    audio_top_p=self.cfg.audio_top_p,
                    audio_top_k=self.cfg.audio_top_k,
                    audio_repetition_penalty=self.cfg.audio_repetition_penalty,
                )

            decoded = list(self._processor.decode(outputs))
            if not decoded or not decoded[0].audio_codes_list:
                raise RuntimeError(f"MOSS-TTS 未生成有效音频: {segment.segment_id}")

            audio = decoded[0].audio_codes_list[0].detach().cpu()
            if audio.dim() == 1:
                audio = audio.unsqueeze(0)
            duration_ms = int(audio.shape[-1] / sr * 1000)
            if duration_ms <= max_allowed_ms or attempt == 2:
                if duration_ms > max_allowed_ms:
                    raise RuntimeError(
                        f"MOSS-TTS 生成时长异常 ({duration_ms}ms > {max_allowed_ms}ms): {segment.segment_id}"
                    )
                torchaudio.save(str(output_path), audio, sr)
                return duration_ms
        raise RuntimeError(f"MOSS-TTS 生成失败: {segment.segment_id}")
