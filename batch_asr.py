#!/usr/bin/env python3
from __future__ import annotations

import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEFAULT_INPUT_DIR = ROOT / "Downloaded"
MODE_DIRS = ("post", "like", "mix")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="批量转写已下载抖音音频。")
    parser.add_argument("input_dir", nargs="?", type=Path, default=DEFAULT_INPUT_DIR)
    parser.add_argument("--input-list", type=Path, help="一行一个音频或视频文件路径")
    parser.add_argument("--model", type=Path, help="本地 faster-whisper 模型目录")
    parser.add_argument(
        "--preprocess-audio", action="store_true", help="先做 16k mono 预处理"
    )
    parser.add_argument("--demucs", action="store_true", help="预处理时启用 Demucs 人声分离")
    parser.add_argument("--language", default="zh", help="语言代码，例如 zh")
    parser.add_argument("--device", default="cpu", help="cpu / cuda / auto")
    parser.add_argument(
        "--compute-type", default="int8", help="CPU 推荐 int8，CUDA 可用 float16"
    )
    parser.add_argument("--beam-size", type=int, default=5)
    parser.add_argument("--force", action="store_true", help="覆盖已存在的 ASR 文本")
    parser.add_argument("--show-model", action="store_true", help="显示实际 ASR 模型后退出")
    return parser.parse_args()


def show_model(args: argparse.Namespace) -> None:
    from whisper_asr import MODEL_PRESETS, check_model_dir, resolve_model_dir

    model_dir = (args.model or MODEL_PRESETS["large-turbo"]).expanduser().resolve()
    model_dir = resolve_model_dir(model_dir)
    check_model_dir(model_dir)
    print("ASR 引擎：faster-whisper")
    print("默认模型：Whisper large-v3-turbo（CTranslate2）")
    print(f"模型目录：{model_dir}")
    print(f"运行参数：device={args.device}, compute_type={args.compute_type}")


def user_dirs_for(input_dir: Path) -> list[Path]:
    if not input_dir.is_dir():
        raise SystemExit(f"目录不存在：{input_dir}")
    if input_dir.name.startswith("user_"):
        return [input_dir]

    user_dirs = sorted(
        path
        for path in input_dir.iterdir()
        if path.is_dir() and path.name.startswith("user_")
    )
    if not user_dirs:
        raise SystemExit(f"未找到 user_* 目录：{input_dir}")
    return user_dirs


def asr_source_files_for(user_dir: Path) -> list[Path]:
    files: list[Path] = []
    for name in MODE_DIRS:
        mode_dir = user_dir / name
        if not mode_dir.is_dir():
            continue

        media_dirs = sorted(
            {
                path.parent
                for pattern in ("*.mp3", "*.mp4")
                for path in mode_dir.rglob(pattern)
            }
        )
        for media_dir in media_dirs:
            mp3_files = sorted(media_dir.glob("*.mp3"))
            if mp3_files:
                files.extend(mp3_files)
                continue
            files.extend(sorted(media_dir.glob("*.mp4")))
    return sorted(files)


def output_path_for(user_dir: Path, mp3: Path) -> Path:
    parts = list(mp3.relative_to(user_dir).parts)
    if len(parts) >= 3:
        parts.pop(-2)
    parts[-1] = f"{mp3.stem}.txt"
    return user_dir / "asr" / Path(*parts)


def sidecar_path_for(mp3: Path) -> Path:
    return mp3.with_suffix(".txt")


def build_jobs(user_dirs: list[Path]) -> list[tuple[Path, Path, Path]]:
    jobs: list[tuple[Path, Path, Path]] = []
    seen: dict[Path, Path] = {}
    for user_dir in user_dirs:
        for source in asr_source_files_for(user_dir):
            out_path = output_path_for(user_dir, source)
            if out_path in seen:
                raise SystemExit(f"输出路径冲突：{seen[out_path]} 和 {source} -> {out_path}")
            seen[out_path] = source
            jobs.append((source, out_path, sidecar_path_for(source)))
    return jobs


def user_dir_for(path: Path) -> Path:
    for parent in (path.parent, *path.parents):
        if parent.name.startswith("user_"):
            return parent
    raise SystemExit(f"路径不在 user_* 目录下：{path}")


def input_files_for(input_list: Path) -> list[Path]:
    if not input_list.is_file():
        raise SystemExit(f"清单文件不存在：{input_list}")
    files: list[Path] = []
    for line_no, line in enumerate(
        input_list.read_text(encoding="utf-8").splitlines(), 1
    ):
        line = line.strip()
        if not line:
            continue
        path = Path(line).expanduser()
        if not path.is_absolute():
            path = input_list.parent / path
        path = path.resolve()
        if not path.is_file():
            raise SystemExit(f"清单第 {line_no} 行文件不存在：{path}")
        files.append(path)
    if not files:
        raise SystemExit(f"清单为空：{input_list}")
    return files


def build_jobs_from_files(files: list[Path]) -> list[tuple[Path, Path, Path]]:
    jobs: list[tuple[Path, Path, Path]] = []
    seen: dict[Path, Path] = {}
    for path in files:
        user_dir = user_dir_for(path)
        out_path = output_path_for(user_dir, path)
        if out_path in seen:
            raise SystemExit(f"输出路径冲突：{seen[out_path]} 和 {path} -> {out_path}")
        seen[out_path] = path
        jobs.append((path, out_path, sidecar_path_for(path)))
    return jobs


def sync_existing_output(out_path: Path, sidecar_path: Path) -> str | None:
    if out_path.exists() and sidecar_path.exists():
        return "skip"
    if out_path.exists():
        sidecar_path.parent.mkdir(parents=True, exist_ok=True)
        sidecar_path.write_text(out_path.read_text(encoding="utf-8"), encoding="utf-8")
        return "copy-sidecar"
    if sidecar_path.exists():
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(sidecar_path.read_text(encoding="utf-8"), encoding="utf-8")
        return "copy-asr"
    return None


def write_outputs(output: str, out_path: Path, sidecar_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sidecar_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(output, encoding="utf-8")
    sidecar_path.write_text(output, encoding="utf-8")


def short_path(path: Path) -> str:
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


def prepare_audio(source: Path, preprocess: bool, demucs: bool) -> Path:
    if source.suffix.lower() != ".mp4" and not preprocess and not demucs:
        return source

    from audio_preprocess import preprocess_audio

    if source.suffix.lower() == ".mp4":
        print(f"  EXTRACT AUDIO: {short_path(source)}")
    return preprocess_audio(source, use_demucs=demucs)


def main() -> None:
    args = parse_args()
    if args.show_model:
        show_model(args)
        return

    if args.input_list:
        input_list = args.input_list.expanduser().resolve()
        input_dir = input_list
        jobs = build_jobs_from_files(input_files_for(input_list))
    else:
        input_dir = args.input_dir.expanduser().resolve()
        jobs = build_jobs(user_dirs_for(input_dir))

    if not jobs:
        raise SystemExit(f"未找到可用于 ASR 的 MP3 或 MP4：{input_dir}")

    total = len(jobs)
    mp3_count = sum(source.suffix.lower() == ".mp3" for source, _, _ in jobs)
    mp4_count = sum(source.suffix.lower() == ".mp4" for source, _, _ in jobs)
    print(f"ASR 任务：独立 MP3 {mp3_count}，从 MP4 提取音轨 {mp4_count}，共 {total}")
    done = 0
    failed: list[tuple[Path, str]] = []
    pending: list[tuple[int, Path, Path, Path]] = []

    for i, (source, out_path, sidecar_path) in enumerate(jobs, 1):
        if not args.force:
            action = sync_existing_output(out_path, sidecar_path)
            if action == "skip":
                done += 1
                print(f"[{i}/{total}] SKIP (exists): {short_path(out_path)}")
                continue
            if action == "copy-sidecar":
                done += 1
                print(f"[{i}/{total}] COPY -> {short_path(sidecar_path)}")
                continue
            if action == "copy-asr":
                done += 1
                print(f"[{i}/{total}] COPY -> {short_path(out_path)}")
                continue
        pending.append((i, source, out_path, sidecar_path))

    if not pending:
        print(f"\n完成：{done}/{total}")
        return

    try:
        from faster_whisper import WhisperModel
        from whisper_asr import (
            DEFAULT_ZH_PROMPT,
            MODEL_PRESETS,
            check_model_dir,
            format_result,
            resolve_model_dir,
        )
    except ImportError as exc:
        raise SystemExit("缺少依赖：请先安装 faster-whisper") from exc

    model_dir = (args.model or MODEL_PRESETS["large-turbo"]).expanduser().resolve()
    model_dir = resolve_model_dir(model_dir)
    check_model_dir(model_dir)

    model = WhisperModel(
        str(model_dir),
        device=args.device,
        compute_type=args.compute_type,
        local_files_only=True,
    )

    for i, source, out_path, sidecar_path in pending:
        if out_path.exists() and sidecar_path.exists() and not args.force:
            done += 1
            print(f"[{i}/{total}] SKIP (exists): {short_path(out_path)}")
            continue

        print(f"[{i}/{total}] TRANSCRIBE: {short_path(source)}")
        try:
            audio = prepare_audio(source, args.preprocess_audio, args.demucs)
            segments_iter, info = model.transcribe(
                str(audio),
                language=args.language,
                beam_size=args.beam_size,
                initial_prompt=DEFAULT_ZH_PROMPT if args.language == "zh" else None,
            )
            output = format_result(list(segments_iter), info, "txt", False)
            write_outputs(output, out_path, sidecar_path)
            print(f"  DONE -> {short_path(out_path)}")
            print(f"       -> {short_path(sidecar_path)}")
            done += 1
        except Exception as exc:
            message = f"{type(exc).__name__}: {exc}"
            failed.append((source, message))
            print(f"  ERROR: {message}")

    print(f"\n完成：{done}/{total}")
    if failed:
        print("\n失败列表：")
        for source, message in failed:
            print(f"- {short_path(source)}: {message}")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
