#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path

try:
    from funasr import AutoModel
except ImportError as exc:
    raise SystemExit("缺少依赖：请先安装 funasr，例如 pip install funasr modelscope") from exc


DEFAULT_MODEL = Path("/Volumes/jd/models/SenseVoiceSmall")
DEFAULT_HOTWORDS = ""


def simplify_text(text: str) -> str:
    try:
        from opencc import OpenCC
    except ImportError:
        return text
    return OpenCC("t2s").convert(text)


def clean_text(text: str) -> str:
    for tag in (
        "<|zh|>",
        "<|en|>",
        "<|yue|>",
        "<|ja|>",
        "<|ko|>",
        "<|nospeech|>",
        "<|Speech|>",
        "<|withitn|>",
        "<|woitn|>",
    ):
        text = text.replace(tag, "")
    for tag in ("<|HAPPY|>", "<|SAD|>", "<|ANGRY|>", "<|NEUTRAL|>", "<|BGM|>"):
        text = text.replace(tag, "")
    return text.strip()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="使用本地 SenseVoiceSmall/FunASR 做 ASR。")
    parser.add_argument("audio", nargs="?", help="音频或视频文件路径")
    parser.add_argument("--model", type=Path, default=DEFAULT_MODEL, help="本地模型目录")
    parser.add_argument(
        "--language", default="zh", help="zh / yue / en / ja / ko / auto"
    )
    parser.add_argument("--output", type=Path, help="输出文件；不填则打印到终端")
    parser.add_argument("--format", choices=("txt", "json"), default="txt")
    parser.add_argument("--hotwords", default=DEFAULT_HOTWORDS, help="热词提示")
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

    model = AutoModel(
        model=str(model_dir),
        trust_remote_code=True,
        disable_update=True,
    )

    if args.check_model:
        print(f"模型可用：{model_dir}")
        return

    if not args.audio:
        raise SystemExit("请提供音频或视频文件路径，或使用 --check-model 只检查模型。")

    audio = Path(args.audio).expanduser().resolve()
    if not audio.is_file():
        raise SystemExit(f"输入文件不存在：{audio}")
    if args.preprocess_audio or args.demucs:
        from audio_preprocess import preprocess_audio

        audio = preprocess_audio(audio, use_demucs=args.demucs)

    result = model.generate(
        input=str(audio),
        language=args.language,
        use_itn=True,
        batch_size_s=60,
        hotword=args.hotwords,
    )

    if args.format == "json":
        output = json.dumps(result, ensure_ascii=False, indent=2)
    else:
        texts = [clean_text(item.get("text", "")) for item in result]
        output = "\n".join(text for text in texts if text)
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
