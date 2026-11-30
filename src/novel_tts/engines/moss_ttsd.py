"""MOSS-TTSD v1.0 8B 多人对白引擎适配层（支持 Transformers 原生推理与 SGLang）。"""

from __future__ import annotations

import gc
import importlib.util
from pathlib import Path

from novel_tts.config import MossTTSDConfig
from novel_tts.engines.base import BaseTTSEngine
from novel_tts.models.character import DialogueBatch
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


class MossTTSDEngine(BaseTTSEngine):
    def __init__(self, config: MossTTSDConfig) -> None:
        self.cfg = config
        self._ready = False
        self._model = None
        self._processor = None
        self._device = "cpu"

    def load(self) -> None:
        if self.cfg.backend == "sglang":
            import httpx

            resp = httpx.get(f"{self.cfg.sglang_url.rstrip('/')}/health", timeout=5.0)
            resp.raise_for_status()
            self._ready = True
            return

        try:
            import torch
            from transformers import AutoModel, AutoProcessor, BitsAndBytesConfig
        except ImportError as exc:
            raise RuntimeError(
                "当前环境未安装 GPU 依赖（torch / transformers），请先执行 `pip install -e '.[gpu,dev]'`。"
            ) from exc

        torch.backends.cuda.enable_cudnn_sdp(False)
        torch.backends.cuda.enable_flash_sdp(True)
        torch.backends.cuda.enable_mem_efficient_sdp(True)
        torch.backends.cuda.enable_math_sdp(True)

        self._device = "cuda" if torch.cuda.is_available() else "cpu"
        dtype = torch.bfloat16 if self._device == "cuda" else torch.float32
        attn_impl = _resolve_attn_implementation(self._device, dtype)

        self._processor = AutoProcessor.from_pretrained(
            self.cfg.model_path,
            trust_remote_code=True,
        )
        # audio_tokenizer 仅在编码参考音频与解码输出时使用，留在 CPU 可省下约 2-3GB 显存给 8B 主干与 KV Cache
        if hasattr(self._processor, "audio_tokenizer") and self._processor.audio_tokenizer is not None:
            self._processor.audio_tokenizer = self._processor.audio_tokenizer.to("cpu")

        model_kwargs: dict = {
            "trust_remote_code": True,
            "attn_implementation": attn_impl,
        }
        quant = (self.cfg.quantization or "none").lower()
        if self._device == "cuda" and quant == "int8":
            model_kwargs["quantization_config"] = BitsAndBytesConfig(load_in_8bit=True)
            model_kwargs["device_map"] = "auto"
        elif self._device == "cuda" and quant == "int4":
            model_kwargs["quantization_config"] = BitsAndBytesConfig(
                load_in_4bit=True,
                bnb_4bit_compute_dtype=torch.bfloat16,
                bnb_4bit_quant_type="nf4",
            )
            model_kwargs["device_map"] = "auto"
        else:
            model_kwargs["torch_dtype"] = dtype

        self._model = AutoModel.from_pretrained(self.cfg.model_path, **model_kwargs)
        if "device_map" not in model_kwargs:
            self._model = self._model.to(self._device)
        self._model.eval()
        self._ready = True

    def unload(self) -> None:
        self._ready = False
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
        batch = DialogueBatch(segments=[segment], speaker_to_slot={segment.speaker_id: "S1"})
        return self.synthesize_dialogue_batch(batch, output_path)

    def synthesize_dialogue_batch(self, batch: DialogueBatch, output_path: Path) -> int:
        if not self._ready:
            raise RuntimeError("MossTTSDEngine 尚未就绪。")
        if self.cfg.backend == "sglang":
            raise NotImplementedError("SGLang HTTP 推理将在接入独立 SGLang 服务后启用，当前请使用 backend: transformers。")

        import torch
        import torchaudio

        output_path.parent.mkdir(parents=True, exist_ok=True)
        target_sr = int(self._processor.model_config.sampling_rate)

        # 按 slot 顺序收集每个说话人的参考音频和参考文本
        slot_to_seg: dict[str, ScriptSegment] = {}
        for seg in batch.segments:
            slot = batch.speaker_to_slot[seg.speaker_id]
            if slot not in slot_to_seg:
                slot_to_seg[slot] = seg

        ordered_slots = sorted(slot_to_seg.keys(), key=lambda s: int(s[1:]))
        wav_list: list[torch.Tensor] = []
        prompt_text_parts: list[str] = []

        for slot in ordered_slots:
            seg = slot_to_seg[slot]
            ref_path = Path(seg.reference_audio)
            if not seg.reference_audio or not ref_path.exists():
                raise FileNotFoundError(
                    f"MOSS-TTSD 说话人 {seg.speaker_id} ({slot}) 缺少有效的参考音频: {seg.reference_audio}"
                )
            wav, sr = torchaudio.load(str(ref_path))
            if wav.shape[0] > 1:
                wav = wav.mean(dim=0, keepdim=True)
            if sr != target_sr:
                wav = torchaudio.functional.resample(wav, sr, target_sr)
            wav_list.append(wav)
            ref_txt = seg.reference_text.strip() or "你好，这是一段参考音频。"
            prompt_text_parts.append(f"[{slot}] {ref_txt}")

        reference_audio_codes = self._processor.encode_audios_from_wav(wav_list, sampling_rate=target_sr)
        concat_prompt_wav = torch.cat(wav_list, dim=-1)
        prompt_audio = self._processor.encode_audios_from_wav([concat_prompt_wav], sampling_rate=target_sr)[0]

        transcript = batch.format_ttsd_transcript()
        full_text = f"{' '.join(prompt_text_parts)} {transcript}".strip()

        conversations = [
            [
                self._processor.build_user_message(
                    text=full_text,
                    reference=reference_audio_codes,
                ),
                self._processor.build_assistant_message(
                    audio_codes_list=[prompt_audio]
                ),
            ]
        ]

        inputs = self._processor(conversations, mode="continuation")
        input_ids = inputs["input_ids"].to(self._device)
        attention_mask = inputs["attention_mask"].to(self._device)

        total_chars = sum(len(seg.text) for seg in batch.segments)
        # 动态限制 max_new_tokens，防止短对白丢失 EOS 后生成长达 2 分半的噪声
        max_tokens = min(2048, max(120, total_chars * 8))
        max_allowed_ms = max(8000, total_chars * 700)

        for attempt in range(3):
            with torch.no_grad():
                outputs = self._model.generate(
                    input_ids=input_ids,
                    attention_mask=attention_mask,
                    max_new_tokens=max_tokens,
                )

            decoded = list(self._processor.decode(outputs))
            if not decoded or not decoded[0].audio_codes_list:
                raise RuntimeError("MOSS-TTSD 未生成有效音频")

            audio = decoded[0].audio_codes_list[0].detach().cpu()
            if audio.dim() == 1:
                audio = audio.unsqueeze(0)
            duration_ms = int(audio.shape[-1] / target_sr * 1000)
            if duration_ms <= max_allowed_ms or attempt == 2:
                if duration_ms > max_allowed_ms:
                    raise RuntimeError(
                        f"MOSS-TTSD 生成时长异常 ({duration_ms}ms > {max_allowed_ms}ms)，文本: {transcript[:40]}"
                    )
                torchaudio.save(str(output_path), audio, target_sr)
                return duration_ms
        raise RuntimeError("MOSS-TTSD 生成失败")
