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
    config.py             # TypedDict config class (appears unused by main code)
  tiktok/                 # empty stub
utils/logger.py           # rotating file logger → logs/douyin_downloader.log
```

## Key details

- **X-Bogus**: reverse-engineered anti-bot signature in `apiproxy/common/utils.py`. The `getXbogus()` function must be called before most API requests or they will fail.
- **Database**: `data.db` (gitignored). Used for incremental download tracking. Set `database: false` to skip. Tables: `t_user_post`, `t_user_like`, `t_mix`, `t_music`.
- **aiohttp** is optional — async downloads only work if installed (`pip install aiohttp`).
- **Rich** is used for terminal progress bars during paginated API fetches and downloads.
- **Filename sanitization**: `utils.replaceStr()` keeps Chinese+alphanumeric, truncates to 20 chars.
- **Config priority**: CLI args override YAML config when `--cmd True`.
- **Link types**: user profile, single post (aweme), collection (mix), music, live.

## Code quality

- Formatter: `black .` (no config file needed)
- Tests: `pytest` is in requirements but **no tests exist yet**.
- Commit style: `.gitmessage` template uses conventional commits (`feat:`, `fix:`, etc.).
- No CI/CD, no pre-commit hooks, no type checker configured.
