# AGENTS.md

## Setup

```bash
pip install -r requirements.txt
cp config.example.yml config.yml   # then edit config.yml with real cookies
```

## Run

```bash
python DouYinCommand.py                           # uses config.yml
python DouYinCommand.py --cmd True --link "..."   # CLI-only mode
python DouYinCommand.py --config custom.yml       # explicit config file
```

## Config

- `config.example.yml` is the template; `config.yml` is **gitignored** (contains real cookies).
- Cookies can be set as k/v pairs under `cookies:` in YAML, as a `cookie:` string, via `--cookie` CLI arg, or via the `DOUYIN_COOKIE` env var.
- `path` default is `./downloads`; the active config uses `./Downloaded/`. Both are gitignored.

## Architecture

```
DouYinCommand.py          # entry point: CLI parsing, config loading, orchestration
apiproxy/
  douyin/
    douyin.py             # Douyin class — API calls, pagination, Rich progress bars
    download.py           # Download class — concurrent downloads (threading)
    database.py           # SQLite incremental tracking (4 tables)
    result.py             # Result class — data models
    urls.py               # Urls class — all Douyin API endpoint URLs
    douyinapi.py          # DouyinApi — legacy/low-level API wrapper
  common/
    utils.py              # X-Bogus signature generation, ttwid fetch, filename sanitization
    abogus.py             # a_bogus signature generation (via py_mini_racer + a_bogus.js)
    websign.py            # Argus webSign signature (uifid/timestamp/x-secsdk-web-signature)
    config.py             # TypedDict config class (appears unused by main code)
  tiktok/                 # empty stub
utils/logger.py           # rotating file logger → logs/douyin_downloader.log
```

## Key details

- **X-Bogus / a_bogus / webSign**: reverse-engineered anti-bot signatures in `apiproxy/common/utils.py`, `apiproxy/common/abogus.py`, and `apiproxy/common/websign.py`. Protected web endpoints (`aweme/detail`, `aweme/post`, `aweme/favorite`, `mix/aweme`, `mix/list`, `user/profile/other`) also require `UIFID` (or `UIFID_TEMP`) in cookies so `webSignUrl` can append `uifid`, `timestamp`, and `x-secsdk-web-signature`.
- **Database**: `data.db` (gitignored). Used for incremental download tracking. Set `database: false` to skip. Tables: `t_user_post`, `t_user_like`, `t_mix`, `t_music`.
- **aiohttp** is optional — async downloads only work if installed (`pip install aiohttp`).
- **Rich** is used for terminal progress bars during paginated API fetches and downloads.
- **Filename sanitization**: `utils.replaceStr()` keeps Chinese+alphanumeric, truncates to 20 chars.
- **Config priority**: CLI args override YAML config when `--cmd True`.
- **Link types**: user profile, single post (aweme), collection (mix), music, live.

## Demucs compatibility

- Demucs is optional and runs only when `--demucs` is explicitly enabled.
- Install it with `./venv/bin/python -m pip install --no-deps -r requirements-demucs.txt`; do not let pip downgrade the main environment's `torch` or `torchaudio`.
- The main venv intentionally uses `torch 2.12.0`, `torchaudio 2.11.0`, and `demucs 4.1.0a3`. Consequently, `pip check` reports `demucs 4.1.0a3 has requirement torchaudio<2.2,>=0.8, but you have torchaudio 2.11.0.`
- This is an accepted dependency-metadata warning, not by itself a project defect. A real MP3 smoke has verified model loading, separation, vocal enhancement, MP3 output, and FFmpeg decoding in this environment.
- Do not report or “fix” this warning by itself. Treat Demucs as broken only when an actual `audio_preprocess.py ... --force` run or output decode fails; then return that exact runtime error.

## Code quality

- Formatter: `black .` (no config file needed)
- Tests: run `pytest -q`.
- Commit style: `.gitmessage` template uses conventional commits (`feat:`, `fix:`, etc.).
- No CI/CD, no pre-commit hooks, no type checker configured.
