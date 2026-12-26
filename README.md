# VIPs of Atlanta Soccer: Interviews

Downloads YouTube captions for Atlanta soccer interviews and press conferences, and turns them into readable, timestamped Markdown transcripts.

**Status:** being rewritten. The configuration is in place; the download scripts are not here yet.

## Setup

Requires Python 3.11+ and [FFmpeg](https://ffmpeg.org/).

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Configuration

Settings are in [config.toml](config.toml): caption language, title filters, retry timing, and transcript cleanup rules.
