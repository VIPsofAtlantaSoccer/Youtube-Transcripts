# VIPs of Atlanta Soccer: Interviews

Downloads YouTube captions for Atlanta soccer interviews and press conferences, and turns them into readable Markdown transcripts.

## Setup

Requires Python 3.11 or newer.

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```


## Usage

```sh
# One video
python Get_Transcripts.py "https://www.youtube.com/watch?v=..."

# A playlist or channel
python Get_Transcripts.py "https://www.youtube.com/@AtlantaUnited/videos"

# Only titles that match the filters in config.toml
python Get_Transcripts.py "https://www.youtube.com/@AtlantaUnited/videos" --filter

# Continue where the last run stopped
python Get_Transcripts.py
```

Put quotes around the URL. Playlists and channels show how many videos they found and ask before downloading.

Transcripts are saved in `interviews/`, which is not in git.

## If YouTube blocks requests

YouTube sometimes answers with "too many requests" (HTTP 429). The script waits and tries again. If it is still blocked after several tries, it stops. Run it again later without a URL to continue.

## Accuracy

Transcripts use YouTube's captions word for word. Automatic captions often misspell names, so check quotes against the video.

A new speaker is marked `(speaker change)` when YouTube's captions show one. If a video has no original English captions, YouTube's English translation is used.

## Configuration

Settings are in [config.toml](config.toml): caption language, title filters, wait times, and paragraph length.
