#!/usr/bin/env python3
from __future__ import annotations

from pathlib import Path

from funasr import AutoModel

from sensevoice_asr import DEFAULT_HOTWORDS, clean_text, simplify_text

ROOT = Path(__file__).resolve().parent
POST_DIR = Path(
    ROOT
    / "Downloaded/user_源头信息哥_MS4wLjABAAAAWx0KXVnBLrYUgZ7EGaA0TYAXgY2aNyDfSLUnatdrz3NSkwNMtUWy73XsucvaM1GG/post"
)
ASR_DIR = ROOT / "asr"
MODEL_DIR = Path("/Volumes/jd/models/SenseVoiceSmall")


def output_path_for(mp3: Path) -> Path:
    name = mp3.stem
    if (ASR_DIR / f"{name}.txt").exists():
        relative_parent = mp3.parent.relative_to(POST_DIR)
        prefix = "_".join(relative_parent.parts)
        if prefix:
            name = f"{prefix}_{name}"
    return ASR_DIR / f"{name}.txt"


def main() -> None:
    if not POST_DIR.is_dir():
        raise SystemExit(f"目录不存在：{POST_DIR}")
    if not MODEL_DIR.is_dir():
        raise SystemExit(f"模型目录不存在：{MODEL_DIR}")

    ASR_DIR.mkdir(parents=True, exist_ok=True)

    mp3_files = sorted(POST_DIR.rglob("*.mp3"))
    total = len(mp3_files)
    done = 0
    failed: list[tuple[Path, str]] = []

    model = AutoModel(
        model=str(MODEL_DIR),
        trust_remote_code=True,
        disable_update=True,
    )

    for i, mp3 in enumerate(mp3_files, 1):
        out_path = output_path_for(mp3)

        if out_path.exists():
            done += 1
            print(f"[{i}/{total}] SKIP (exists): {out_path.name}")
            continue

        print(f"[{i}/{total}] TRANSCRIBE: {mp3.relative_to(ROOT)}")
        try:
            result = model.generate(
                input=str(mp3),
                language="zh",
                use_itn=True,
                batch_size_s=60,
                hotword=DEFAULT_HOTWORDS,
            )
            texts = [clean_text(item.get("text", "")) for item in result]
            output = simplify_text("\n".join(text for text in texts if text))
            out_path.write_text(output, encoding="utf-8")
            print(f"  DONE -> {out_path}")
            done += 1
        except Exception as exc:
            message = f"{type(exc).__name__}: {exc}"
            failed.append((mp3, message))
            print(f"  ERROR: {message}")

    print(f"\n完成：{done}/{total}")
    if failed:
        print("\n失败列表：")
        for mp3, message in failed:
            print(f"- {mp3.relative_to(ROOT)}: {message}")


if __name__ == "__main__":
    main()
