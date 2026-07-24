import subprocess
from pathlib import Path

import audio_preprocess
from audio_preprocess import preprocess_audio, processed_audio_path


def test_processed_audio_path_is_stable_and_unique(tmp_path: Path) -> None:
    first = tmp_path / "a" / "same name.mp3"
    second = tmp_path / "b" / "same name.mp3"

    assert processed_audio_path(first) == processed_audio_path(first)
    assert processed_audio_path(first) != processed_audio_path(second)


def test_preprocess_audio_uses_videolingo_ffmpeg_args(
    tmp_path: Path, monkeypatch
) -> None:
    source = tmp_path / "input.mp3"
    output = tmp_path / "out.mp3"
    source.write_bytes(b"audio")
    calls = []

    def fake_run(cmd, capture_output, text):
        calls.append(cmd)
        output.write_bytes(b"converted")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(subprocess, "run", fake_run)

    assert preprocess_audio(source, output, use_demucs=False) == output.resolve()
    assert calls == [
        [
            "ffmpeg",
            "-y",
            "-i",
            str(source.resolve()),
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
            str(output.resolve()),
        ]
    ]


def test_preprocess_audio_uses_demucs_by_default(tmp_path: Path, monkeypatch) -> None:
    source = tmp_path / "input.mp3"
    output = tmp_path / "out.mp3"
    source.write_bytes(b"audio")
    calls = []

    def fake_separate(input_file, output_dir, force=False):
        vocal = Path(output_dir) / "vocal.mp3"
        vocal.write_bytes(b"vocal")
        calls.append(("separate", Path(input_file), Path(output_dir), force))
        return vocal

    def fake_enhance(vocal_audio, output_file, ratio=2.5, force=False):
        enhanced = Path(output_file)
        enhanced.write_bytes(b"enhanced")
        calls.append(("enhance", Path(vocal_audio), enhanced, ratio, force))
        return enhanced

    def fake_run(cmd, capture_output, text):
        calls.append(("ffmpeg", cmd))
        output.write_bytes(b"converted")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(audio_preprocess, "separate_vocals", fake_separate)
    monkeypatch.setattr(audio_preprocess, "enhance_vocals", fake_enhance)
    monkeypatch.setattr(subprocess, "run", fake_run)

    assert preprocess_audio(source, output) == output.resolve()
    assert calls[0] == ("separate", source.resolve(), output.parent.resolve(), False)
    assert calls[1][0] == "enhance"
    enhanced_path = calls[1][2]
    assert calls[2] == (
        "ffmpeg",
        [
            "ffmpeg",
            "-y",
            "-i",
            str(enhanced_path),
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
            str(output.resolve()),
        ],
    )
