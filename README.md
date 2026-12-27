# VIPs of Atlanta Soccer: Youtube Transcripts

Downloads YouTube captions and turns them into readable Markdown transcripts.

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

## Output

Each video becomes one Markdown file in `interviews/`. The folder is created on the first run and is not in git. To save somewhere else, change `dir` under `[output]` in [config.toml](config.toml).

### File names

```
YYYY-MM-DD - Channel_Name - Video_Title.md
```

For example:

```
2026-12-19 - Atlanta_United_FC - The_Journey_to_the_First_Team_Cameron_Dunbar.md
```

- The date is when the video was published, or `0000-00-00` if unknown.
- Spaces in the channel name and title become underscores.
- These characters are removed: `\ / : * ? " < > |`
- A video with the same date, channel, and title as an existing file replaces it.

### Example

```markdown
| Field | Value |
|---|---|
| Title | The Journey to the First Team Cameron Dunbar |
| Source | Atlanta United FC |
| Date Published | 2026-12-19 |
| Link | https://www.youtube.com/watch?v=jFaa1_JFTc8 |

*[00:00]*

Welcome back in 17s to Emory Healthcare Studio. ...

I want to begin with this. Obviously, crazy year for you, right? ...

*[00:44] (speaker change)*

Yeah, it's been um, I mean, a great season. ...
```

Timestamps are `MM:SS`, or `H:MM:SS` after the first hour. They appear at the start and at each speaker change. If the captions don't mark speakers, every paragraph gets a timestamp.

### Unfinished videos

`interviews/transcript_status.json` lists videos that still need to be downloaded. It is deleted when none are left.

## If YouTube blocks requests

YouTube sometimes answers with "too many requests" (HTTP 429). The script waits and tries again. If it is still blocked after several tries, it stops. Run it again later without a URL to continue.

## Accuracy

Transcripts use YouTube's captions word for word. Automatic captions often misspell names, so check quotes against the video.

A new speaker is marked `(speaker change)` when YouTube's captions show one. If a video has no original English captions, YouTube's English translation is used.

## Configuration

Settings are in [config.toml](config.toml): caption language, title filters, wait times, and paragraph length.
