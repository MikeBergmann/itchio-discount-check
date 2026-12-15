# itch.io sale checker

Small script that checks which games in my itch.io collections are currently on sale.

It pulls the games from my collections via the itch.io API, then looks at each game's `data.json` to see if there's an active sale. Results are sorted by discount.

## Setup

Requires **Python 3.12 or newer**

To update Python if `sudo apt install python3.12 python3.12-venv` is not working:

```
# pyenv (any distro)
curl https://pyenv.run | bash # then add pyenv to your shell as it prints
pyenv install 3.12 && pyenv global 3.12
```

Then install the dependency:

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
- `--no-images` don't show cover images in the terminal
- `--mail` print a complete HTML email (covers embedded, plain-text fallback) instead of text; needs `MAIL_TO` and `MAIL_FROM`, prints nothing if there are no sales
- `--only-changed` print nothing if the sales are unchanged since the previous `--only-changed` run (state in `~/.cache/itch_last_mail.json`); meant for daily cron jobs

In an terminal the game covers are shown above each discount, pipes and redirects stay plain text.

For WezTerm I use the built-in `wezterm imgcat`, nothing extra to install. This works on Windows, too. See: https://github.com/wezterm/wezterm
For all other terminals I use [`chafa`](https://hpjansson.dk/chafa/) if available (`sudo apt install chafa`). Chafa picks the best format the terminal supports (e.g., kitty, iTerm2, Sixel, or character art).

Example output:

```
    ▖  ▃▄▄▂
    ▋▗█████▚▁
   ▃█▞█▄▊██╸▌
  ▕▍█▚▟███▅╹
   ▜▊▟███▆▂
    ▅▀██▟▘▀▘
    ▕▆█▀█▊▁
     ▔▀ ▝▀▀
-50%  Some Game: $4.99 (was $9.99) until 2026-12-31 07:01:00
      [My Collection] https://someone.itch.io/some-game
```

## Email on a Raspberry Pi

`setup_pi.sh` sets up a daily check (08:00) on a Raspberry Pi or other Debian-based machine. An email is only sent when the sales changed since the previous run.

```
bash setup_pi.sh
```

Run it as a normal user (it uses `sudo` for `apt`). It asks for the recipient address, SMTP details and your itch.io API key.

Notes:

- For Gmail use an app password, not your normal password. Port 587 (STARTTLS) is the default; 465 is also supported.
- The SMTP password is stored in plain text in `~/.msmtprc` (permissions `600`).
- The email is HTML with the cover images embedded, plus a plain-text part. No email is sent when nothing is on sale or the sales are unchanged.
- Errors from `discount.py` go to `error.log`, `msmtp` logs to `~/.msmtp.log`.
- To change the schedule, edit the cron entry with `crontab -e`.
- To test, run `./run.sh` once. The first run takes a while because of the delay between requests.
- The installer builds `.venv` with the first Python 3.12+ it finds. To pick one explicitly: `PYTHON=/path/to/python bash setup_pi.sh`. Re-running rebuilds `.venv`.

## Notes

- Results are cached for an hour in `~/.cache/itch_sales.json`, so repeated runs are fast and don't hammer itch.io.
- Sales with a 0% rate are ignored.
- The first run with a big collection takes a while because of the delay between requests.
