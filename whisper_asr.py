#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path

try:
    from faster_whisper import WhisperModel
except ImportError as exc:
    raise SystemExit("缺少依赖：请先安装 faster-whisper，例如 pip install faster-whisper") from exc


MODEL_ROOT = Path("/Volumes/jd/models")
MODEL_PRESETS = {
    "medium": MODEL_ROOT / "faster-whisper-medium",
    "large-turbo": MODEL_ROOT / "deepdml--faster-whisper-large-v3-turbo-ct2",
}
DEFAULT_PRESET = "medium"
REQUIRED_MODEL_FILES = ("config.json", "model.bin", "tokenizer.json")
DEFAULT_ZH_PROMPT = ""


def resolve_model_dir(model_dir: Path) -> Path:
    if (model_dir / "config.json").is_file():
        return model_dir

    ref_path = model_dir / "refs" / "main"
    if ref_path.is_file():
        revision = ref_path.read_text(encoding="utf-8").strip()
        if not revision:
            raise SystemExit(f"模型 refs/main 为空：{ref_path}")
        return model_dir / "snapshots" / revision

    return model_dir


def check_model_dir(model_dir: Path) -> None:
    if not model_dir.exists():
        raise SystemExit(f"模型目录不存在：{model_dir}")

    missing = [
        name for name in REQUIRED_MODEL_FILES if not (model_dir / name).is_file()
    ]
    has_vocabulary = (model_dir / "vocabulary.txt").is_file() or (
        model_dir / "vocabulary.json"
    ).is_file()
    if not has_vocabulary:
        missing.append("vocabulary.txt 或 vocabulary.json")
    if missing:
        raise SystemExit(f"模型文件不完整，缺少：{', '.join(missing)}")


def srt_time(seconds: float) -> str:
    millis = round(seconds * 1000)
    hours, rem = divmod(millis, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, millis = divmod(rem, 1000)
    return f"{hours:02}:{minutes:02}:{secs:02},{millis:03}"


def simplify_text(text: str) -> str:
    try:
        from opencc import OpenCC
    except ImportError as exc:
        raise SystemExit("缺少简繁转换依赖：请先安装 opencc-python-reimplemented") from exc

    return OpenCC("t2s").convert(text)


def format_result(segments: list, info, output_format: str, simplify: bool) -> str:
    if output_format == "txt":
        text = "\n".join(
            segment.text.strip() for segment in segments if segment.text.strip()
        )
        return simplify_text(text) if simplify else text

    if output_format == "srt":
        blocks = []
        for index, segment in enumerate(segments, 1):
            text = (
                simplify_text(segment.text.strip())
                if simplify
                else segment.text.strip()
            )
            if text:
                blocks.append(
                    f"{index}\n{srt_time(segment.start)} --> {srt_time(segment.end)}\n{text}"
                )
        return "\n\n".join(blocks) + ("\n" if blocks else "")

    json_segments = []
    for segment in segments:
        item = {
            "id": segment.id,
            "start": segment.start,
            "end": segment.end,
            "text": simplify_text(segment.text.strip())
            if simplify
            else segment.text.strip(),
        }
        if getattr(segment, "words", None):
            item["words"] = [
                {
                    "start": word.start,
                    "end": word.end,
                    "word": simplify_text(word.word) if simplify else word.word,
                    "probability": word.probability,
                }
                for word in segment.words
            ]
        json_segments.append(item)

    payload = {
        "language": info.language,
        "language_probability": info.language_probability,
        "duration": info.duration,
        "segments": json_segments,
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="使用本地 faster-whisper 模型做 ASR。")
    parser.add_argument("audio", nargs="?", help="音频或视频文件路径")
    parser.add_argument(
        "--preset",
        choices=tuple(MODEL_PRESETS),
        default=DEFAULT_PRESET,
        help="预设模型；--model 会覆盖它",
    )
    parser.add_argument("--model", type=Path, help="本地模型目录；可覆盖 --preset")
    parser.add_argument("--language", default=None, help="语言代码，例如 zh；不填则自动识别")
    parser.add_argument("--device", default="cpu", help="cpu / cuda / auto")
    parser.add_argument(
        "--compute-type", default="int8", help="CPU 推荐 int8，CUDA 可用 float16"
    )
    parser.add_argument("--beam-size", type=int, default=5)
    parser.add_argument("--vad-filter", action="store_true", help="过滤静音段")
    parser.add_argument("--word-timestamps", action="store_true", help="输出词级时间戳到 JSON")
    parser.add_argument("--initial-prompt", help="提示模型输出风格和术语，例如要求简体中文")
    parser.add_argument("--hotwords", help="热词提示")
    parser.add_argument("--simplify", action="store_true", help="使用 OpenCC 将输出转为简体中文")
    parser.add_argument("--format", choices=("txt", "json", "srt"), default="txt")
    parser.add_argument("--output", type=Path, help="输出文件；不填则打印到终端")
    parser.add_argument(
        "--preprocess-audio", action="store_true", help="先做 16k mono 预处理"
    )
    parser.add_argument("--demucs", action="store_true", help="预处理时启用 Demucs 人声分离")
    parser.add_argument("--check-model", action="store_true", help="只检查并加载模型")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    model_dir = (args.model or MODEL_PRESETS[args.preset]).expanduser().resolve()
    model_dir = resolve_model_dir(model_dir)
    check_model_dir(model_dir)

    model = WhisperModel(
        str(model_dir),
        device=args.device,
        compute_type=args.compute_type,
        local_files_only=True,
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

    segments_iter, info = model.transcribe(
        str(audio),
        language=args.language,
        beam_size=args.beam_size,
        vad_filter=args.vad_filter,
        word_timestamps=args.word_timestamps,
        initial_prompt=args.initial_prompt
        or (DEFAULT_ZH_PROMPT if args.language == "zh" else None),
        hotwords=args.hotwords,
    )
    result = format_result(list(segments_iter), info, args.format, args.simplify)

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(result, encoding="utf-8")
        print(f"已写入：{args.output}")
    else:
        print(result)


if __name__ == "__main__":
    main()
