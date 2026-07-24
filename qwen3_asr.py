#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path

try:
    import torch
    from qwen_asr import Qwen3ASRModel
except ImportError as exc:
    raise SystemExit("缺少依赖：请先安装 qwen-asr，例如 pip install -U qwen-asr") from exc


DEFAULT_MODEL = Path("/Volumes/jd/models/Qwen3-ASR-0.6B")
DEFAULT_CONTEXT = ""
LANGUAGE_MAP = {
    "auto": None,
    "zh": "Chinese",
    "cn": "Chinese",
    "chinese": "Chinese",
    "en": "English",
    "english": "English",
    "yue": "Cantonese",
    "cantonese": "Cantonese",
}


def choose_device(device: str) -> str:
    if device != "auto":
        return device
    if torch.cuda.is_available():
        return "cuda:0"
    if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
        return "mps"
    return "cpu"


def choose_dtype(dtype: str, device: str):
    if dtype == "float32":
        return torch.float32
    if dtype == "float16":
        return torch.float16
    if dtype == "bfloat16":
        return torch.bfloat16
    if device.startswith("cuda"):
        return torch.bfloat16
    return torch.float32


def normalize_language(language: str | None) -> str | None:
    if not language:
        return None
    return LANGUAGE_MAP.get(language.lower(), language)


def simplify_text(text: str) -> str:
    try:
        from opencc import OpenCC
    except ImportError:
        return text
    return OpenCC("t2s").convert(text)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="使用本地 Qwen3-ASR 做 ASR。")
    parser.add_argument("audio", nargs="?", help="音频或视频文件路径")
    parser.add_argument("--model", type=Path, default=DEFAULT_MODEL, help="本地模型目录")
    parser.add_argument(
        "--language", default="Chinese", help="Chinese / English / zh / en / auto"
    )
    parser.add_argument("--device", default="auto", help="auto / cpu / mps / cuda:0")
    parser.add_argument(
        "--dtype", default="auto", choices=("auto", "float32", "float16", "bfloat16")
    )
    parser.add_argument("--max-new-tokens", type=int, default=1024)
    parser.add_argument("--batch-size", type=int, default=1)
    parser.add_argument("--context", default=DEFAULT_CONTEXT, help="上下文提示")
    parser.add_argument("--format", choices=("txt", "json"), default="txt")
    parser.add_argument("--output", type=Path, help="输出文件；不填则打印到终端")
    parser.add_argument("--simplify", action="store_true", help="安装 OpenCC 后可转简体")
    parser.add_argument(
        "--preprocess-audio", action="store_true", help="先做 16k mono 预处理"
    )
    parser.add_argument("--demucs", action="store_true", help="预处理时启用 Demucs 人声分离")
    parser.add_argument("--check-model", action="store_true", help="只检查并加载模型")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    model_dir = args.model.expanduser().resolve()
    if not model_dir.exists():
        raise SystemExit(f"模型目录不存在：{model_dir}")

    device = choose_device(args.device)
    dtype = choose_dtype(args.dtype, device)
    model = Qwen3ASRModel.from_pretrained(
        str(model_dir),
        dtype=dtype,
        device_map=device,
        max_inference_batch_size=args.batch_size,
        max_new_tokens=args.max_new_tokens,
    )

    if args.check_model:
        print(f"模型可用：{model_dir} ({device}, {dtype})")
        return

    if not args.audio:
        raise SystemExit("请提供音频或视频文件路径，或使用 --check-model 只检查模型。")

    audio = Path(args.audio).expanduser().resolve()
    if not audio.is_file():
        raise SystemExit(f"输入文件不存在：{audio}")
    if args.preprocess_audio or args.demucs:
        from audio_preprocess import preprocess_audio

        audio = preprocess_audio(audio, use_demucs=args.demucs)

    results = model.transcribe(
        audio=str(audio),
        context=args.context,
        language=normalize_language(args.language),
    )

    if args.format == "json":
        payload = [
            {
                "language": getattr(item, "language", None),
                "text": getattr(item, "text", ""),
                "time_stamps": getattr(item, "time_stamps", None),
            }
            for item in results
        ]
        output = json.dumps(payload, ensure_ascii=False, indent=2)
    else:
        lines = [getattr(item, "text", "").strip() for item in results]
        output = "\n".join(line for line in lines if line)
        if args.simplify:
            output = simplify_text(output)

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(output, encoding="utf-8")
        print(f"已写入：{args.output}")
    else:
        print(output)


if __name__ == "__main__":
    main()
