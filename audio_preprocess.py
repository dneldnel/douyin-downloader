#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEFAULT_OUTPUT_DIR = ROOT / "temp" / "audio_preprocess"
DEFAULT_VOCALS_RATIO = 2.5


def processed_audio_path(
    input_file: Path, output_dir: Path = DEFAULT_OUTPUT_DIR, *, use_demucs: bool = True
) -> Path:
    stem, digest = audio_id(input_file)
    suffix = "demucs_16k_mono" if use_demucs else "16k_mono"
    return output_dir.expanduser().resolve() / f"{stem}_{digest}_{suffix}.mp3"


def audio_id(input_file: Path) -> tuple[str, str]:
    source = input_file.expanduser().resolve()
    if source.exists():
        stat = source.stat()
        key = f"{source}\0{stat.st_size}\0{stat.st_mtime_ns}"
    else:
        key = str(source)
    digest = hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]
    stem = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in source.stem)
    return stem[:80] or "audio", digest


def demucs_paths(
    input_file: Path, output_dir: Path = DEFAULT_OUTPUT_DIR
) -> tuple[Path, Path, Path]:
    stem, digest = audio_id(input_file)
    base = output_dir.expanduser().resolve()
    return (
        base / f"{stem}_{digest}_vocal.mp3",
        base / f"{stem}_{digest}_background.mp3",
        base / f"{stem}_{digest}_enhanced_vocals.mp3",
    )


def run_ffmpeg(cmd: list[str], output: Path, label: str) -> None:
    try:
        result = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError as exc:
        raise SystemExit("找不到 ffmpeg，请先安装 ffmpeg 并确认它在 PATH 中。") from exc

    if result.returncode != 0:
        if output.exists():
            output.unlink()
        raise SystemExit(
            f"{label}失败：\n" f"命令：{' '.join(cmd)}\n" f"stderr：{result.stderr.strip()}"
        )


def separate_vocals(
    input_file: str | Path,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    *,
    force: bool = False,
) -> Path:
    source = Path(input_file).expanduser().resolve()
    vocal_path, background_path, _ = demucs_paths(source, output_dir)
    if force:
        for path in (vocal_path, background_path):
            if path.exists():
                path.unlink()
    if vocal_path.exists() and background_path.exists():
        return vocal_path

    try:
        import gc

        import torch
        from demucs.api import Separator
        from demucs.audio import save_audio
        from demucs.pretrained import get_model
    except ImportError as exc:
        raise SystemExit(
            "缺少 Demucs 依赖：请先执行 "
            "./venv/bin/python -m pip install --no-deps -r requirements-demucs.txt\n"
            f"原始错误：{type(exc).__name__}: {exc}"
        ) from exc

    class PreloadedSeparator(Separator):
        def __init__(self, model):
            self._model = model
            self._audio_channels = model.audio_channels
            self._samplerate = model.samplerate
            device = "cuda" if torch.cuda.is_available() else "cpu"
            if device == "cpu" and getattr(torch.backends, "mps", None):
                device = "mps" if torch.backends.mps.is_available() else "cpu"
            self.update_parameter(
                device=device,
                shifts=1,
                overlap=0.25,
                split=True,
                segment=None,
                jobs=0,
                progress=True,
                callback=None,
                callback_arg=None,
            )

    output_dir.expanduser().resolve().mkdir(parents=True, exist_ok=True)
    print(f"Demucs 人声分离：{source}")
    model = get_model("htdemucs")
    separator = PreloadedSeparator(model)
    _, outputs = separator.separate_audio_file(str(source))
    kwargs = {
        "samplerate": model.samplerate,
        "bitrate": 64,
        "preset": 2,
        "clip": "rescale",
        "as_float": False,
        "bits_per_sample": 16,
    }

    save_audio(outputs["vocals"].cpu(), vocal_path, **kwargs)
    background = sum(audio for name, audio in outputs.items() if name != "vocals")
    save_audio(background.cpu(), background_path, **kwargs)

    del outputs, background, model, separator
    gc.collect()
    return vocal_path


def enhance_vocals(
    vocal_audio: str | Path,
    output_file: str | Path,
    *,
    ratio: float = DEFAULT_VOCALS_RATIO,
    force: bool = False,
) -> Path:
    source = Path(vocal_audio).expanduser().resolve()
    output = Path(output_file).expanduser().resolve()
    if force and output.exists():
        output.unlink()
    if output.exists():
        return output

    output.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(source),
        "-filter:a",
        f"volume={ratio}",
        str(output),
    ]
    print(f"增强人声音量：{source} -> {output}")
    run_ffmpeg(cmd, output, "增强人声音量")
    return output


def preprocess_audio(
    input_file: str | Path,
    output_file: str | Path | None = None,
    *,
    force: bool = False,
    use_demucs: bool = True,
    vocals_ratio: float = DEFAULT_VOCALS_RATIO,
) -> Path:
    source = Path(input_file).expanduser().resolve()
    if not source.is_file():
        raise SystemExit(f"输入文件不存在：{source}")

    output = (
        Path(output_file).expanduser().resolve()
        if output_file
        else processed_audio_path(source, use_demucs=use_demucs)
    )
    if force and output.exists():
        output.unlink()
    if output.exists():
        return output

    audio_for_asr = source
    if use_demucs:
        _, _, enhanced_path = demucs_paths(source, output.parent)
        vocal_path = separate_vocals(source, output.parent, force=force)
        audio_for_asr = enhance_vocals(
            vocal_path, enhanced_path, ratio=vocals_ratio, force=force
        )

    output.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(audio_for_asr),
        "-vn",
        "-b:a",
        "96k",
        "-ar",
        "16000",
        "-ac",
        "1",
        "-metadata",
        "encoding=UTF-8",
        "-f",
        "mp3",
        str(output),
    ]
    print(f"音频预处理：{source} -> {output}")
    run_ffmpeg(cmd, output, "音频预处理")
    return output


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="按 videolingo WhisperX 规则预处理音频。")
    parser.add_argument("audio", type=Path, help="输入音频或视频文件")
    parser.add_argument(
        "--output", type=Path, help="输出 MP3；不填则写入 temp/audio_preprocess"
    )
    parser.add_argument("--force", action="store_true", help="覆盖已存在的预处理文件")
    parser.add_argument("--no-demucs", action="store_true", help="跳过 Demucs 人声分离")
    parser.add_argument(
        "--vocals-ratio", type=float, default=DEFAULT_VOCALS_RATIO, help="人声音量增强倍数"
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    print(
        preprocess_audio(
            args.audio,
            args.output,
            force=args.force,
            use_demucs=not args.no_demucs,
            vocals_ratio=args.vocals_ratio,
        )
    )


if __name__ == "__main__":
    main()
