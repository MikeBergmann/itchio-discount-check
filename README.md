# itch.io sale checker

Small script that checks which games in my itch.io collections are currently on sale.

It pulls the games from my collections via the itch.io API, then looks at each game's `data.json` to see if there's an active sale. Results are sorted by discount.

## Setup

```
pip install requests
```

You need an itch.io API key (itch.io > Settings > API keys). Set it as an environment variable:

```
# PowerShell
$env:ITCH_API_KEY = "your-key"

# bash
export ITCH_API_KEY=your-key
```

## Usage

```
python discount.py
```

Options:

- `--extra ID [ID ...]` also check other collections (e.g. someone else's) by ID
- `--delay SECONDS` pause between requests, default 1.0
- `--no-cache` ignore the cache and fetch everything again

Example output:

```
-50%  Some Game: $4.99 (was $9.99) until 2026-12-31 07:01:00
      [My Collection] https://someone.itch.io/some-game
```

## Notes

- Results are cached for an hour in `~/.cache/itch_sales.json`, so repeated runs are fast and don't hammer itch.io.
- Sales with a 0% rate are ignored.
- The first run with a big collection takes a while because of the delay between requests.
