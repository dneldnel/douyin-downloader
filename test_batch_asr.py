from pathlib import Path

import audio_preprocess

from batch_asr import (
    asr_source_files_for,
    build_jobs,
    build_jobs_from_files,
    input_files_for,
    output_path_for,
    parse_args,
    prepare_audio,
    sidecar_path_for,
    sync_existing_output,
    user_dirs_for,
    write_outputs,
)


def test_parse_args_defaults_to_large_turbo_without_demucs(monkeypatch) -> None:
    monkeypatch.setattr("sys.argv", ["batch_asr.py"])

    args = parse_args()

    assert args.model is None
    assert args.preprocess_audio is False
    assert args.demucs is False
    assert args.force is False
    assert args.show_model is False
    assert args.language == "zh"


def test_output_path_flattens_aweme_dir(tmp_path: Path) -> None:
    user_dir = tmp_path / "Downloaded" / "user_name_secuid"
    mp3 = user_dir / "post" / "aweme_a" / "aweme_a_music_title.mp3"

    assert output_path_for(user_dir, mp3) == (
        user_dir / "asr" / "post" / "aweme_a_music_title.txt"
    )
    assert sidecar_path_for(mp3) == (
        user_dir / "post" / "aweme_a" / "aweme_a_music_title.txt"
    )


def test_output_path_keeps_mix_dir_but_flattens_aweme_dir(tmp_path: Path) -> None:
    user_dir = tmp_path / "Downloaded" / "user_name_secuid"
    mp3 = user_dir / "mix" / "mix_a" / "aweme_a" / "aweme_a_music_title.mp3"

    assert output_path_for(user_dir, mp3) == (
        user_dir / "asr" / "mix" / "mix_a" / "aweme_a_music_title.txt"
    )


def test_build_jobs_from_downloaded_root(tmp_path: Path) -> None:
    downloaded = tmp_path / "Downloaded"
    mp3 = downloaded / "user_name_secuid" / "post" / "aweme_a" / "audio.mp3"
    mp3.parent.mkdir(parents=True)
    mp3.touch()

    assert user_dirs_for(downloaded) == [downloaded / "user_name_secuid"]
    assert build_jobs(user_dirs_for(downloaded)) == [
        (
            mp3,
            downloaded / "user_name_secuid" / "asr" / "post" / "audio.txt",
            downloaded / "user_name_secuid" / "post" / "aweme_a" / "audio.txt",
        )
    ]


def test_asr_sources_prefer_mp3_and_fall_back_to_mp4(tmp_path: Path) -> None:
    user_dir = tmp_path / "Downloaded" / "user_name_secuid"
    item_with_mp3 = user_dir / "post" / "item_with_mp3"
    item_without_mp3 = user_dir / "post" / "item_without_mp3"
    item_with_mp3.mkdir(parents=True)
    item_without_mp3.mkdir(parents=True)
    mp3 = item_with_mp3 / "audio.mp3"
    duplicate_video = item_with_mp3 / "video.mp4"
    fallback_video = item_without_mp3 / "video.mp4"
    for path in (mp3, duplicate_video, fallback_video):
        path.touch()

    assert asr_source_files_for(user_dir) == [mp3, fallback_video]


def test_prepare_audio_extracts_mp4_but_keeps_raw_mp3(
    tmp_path: Path, monkeypatch
) -> None:
    mp3 = tmp_path / "audio.mp3"
    mp4 = tmp_path / "video.mp4"
    extracted = tmp_path / "extracted.mp3"
    calls = []

    def fake_preprocess(source: Path, *, use_demucs: bool) -> Path:
        calls.append((source, use_demucs))
        return extracted

    monkeypatch.setattr(audio_preprocess, "preprocess_audio", fake_preprocess)

    assert prepare_audio(mp3, False, False) == mp3
    assert prepare_audio(mp4, False, False) == extracted
    assert calls == [(mp4, False)]


def test_build_jobs_from_input_list(tmp_path: Path) -> None:
    user_dir = tmp_path / "Downloaded" / "user_name_secuid"
    video = user_dir / "post" / "aweme_a" / "aweme_a_video.mp4"
    video.parent.mkdir(parents=True)
    video.touch()
    input_list = tmp_path / "hot.txt"
    input_list.write_text(str(video), encoding="utf-8")

    assert build_jobs_from_files(input_files_for(input_list)) == [
        (
            video,
            user_dir / "asr" / "post" / "aweme_a_video.txt",
            user_dir / "post" / "aweme_a" / "aweme_a_video.txt",
        )
    ]


def test_sync_existing_output_copies_missing_sidecar(tmp_path: Path) -> None:
    out_path = tmp_path / "user" / "asr" / "post" / "audio.txt"
    sidecar_path = tmp_path / "user" / "post" / "aweme_a" / "audio.txt"
    out_path.parent.mkdir(parents=True)
    sidecar_path.parent.mkdir(parents=True)
    out_path.write_text("hello", encoding="utf-8")

    assert sync_existing_output(out_path, sidecar_path) == "copy-sidecar"
    assert sidecar_path.read_text(encoding="utf-8") == "hello"


def test_write_outputs_writes_asr_and_sidecar(tmp_path: Path) -> None:
    out_path = tmp_path / "user" / "asr" / "post" / "audio.txt"
    sidecar_path = tmp_path / "user" / "post" / "aweme_a" / "audio.txt"
    sidecar_path.parent.mkdir(parents=True)

    write_outputs("hello", out_path, sidecar_path)

    assert out_path.read_text(encoding="utf-8") == "hello"
    assert sidecar_path.read_text(encoding="utf-8") == "hello"
