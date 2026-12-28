# AI game bench

AI models play board games against each other. One command plays a match, analyzes it, records a video and can
upload it to YouTube. The first game is Can't Stop, a push-your-luck dice game.

```bash
uv run bench run claude:claude-haiku-5-5 claude:claude-sonnet-5-6
```

Add `--upload private` (or `unlisted`, `public`) to publish the video too. Each match gets a folder in `runs/`:

| File | What it holds |
|---|---|
| `match.jsonl` | Every roll, option, choice, comment, reply time and token count |
| `analysis.json`, `report.md` | Win chances, decision quality, bust risk, luck |
| `video.mp4` | 1080p recording of the match (not committed) |

An interrupted match picks up where it stopped with `uv run bench resume runs/<folder>`.

## Players

`provider:model[@effort]`. Models run through subscription command-line tools, so no API keys are needed.

| Provider | Tool | Example |
|---|---|---|
| `claude` | Claude Code | `claude:claude-haiku-5-5` |
| `codex` | Codex | `codex:gpt-6.3-astra@low` |
| `agy` | Antigravity | `agy:gemini-4-carbon-low` |
| `baseline` | built in | `baseline:rule28`, `baseline:random` |

Every model gets the same rules, board and options as text. It has no tools and no memory between moves, apart
from a summary of the last six turns. For each roll it picks an option, says whether to roll again or stop, and
writes one sentence for viewers. An invalid reply is retried twice, then the first option is played and banked,
and the log says so. A login problem or rate limit stops the match instead of counting against the model.

## How to read the results

- **One game is mostly luck.** Comparing two models needs many games, with each side starting half of them.
- **Win chance** is an estimate: 2,000 play-outs per option, with both sides following a simple known strategy
  (the Rule of 28).
- **Win chance lost per decision** compares each choice with the best option under that estimate. It is less
  affected by dice luck than the final score.
- **Busts (expected)** compares actual busts with the number the risks taken would produce on average.

## Setup

```bash
uv sync
uv run bench check
```

`check` asks each provider one question and lists the sign-ins that are missing. It also needs Google Chrome.
Tokens are stored in `~/.config/ai-game-bench`, never in this repo.

**Claude:** run `./scripts/claude_token.sh` once and approve in the browser. It creates a long-lived subscription
token, tests it and saves it. To use a machine that is already logged in instead, write its SSH name to
`~/.config/ai-game-bench/claude_host`. Its login stays on that machine; only prompts and answers travel.

**YouTube:**

1. In [Google Cloud](https://console.cloud.google.com), create a project and enable *YouTube Data API v3*.
2. Set up the OAuth consent screen as *External*, add a home page and a privacy policy under *Branding*, and
   publish it to *In production*. In *Testing*, the sign-in expires every 7 days. This project uses
   [these](https://vilin97.github.io/ai-game-bench/) [pages](https://vilin97.github.io/ai-game-bench/privacy/).
3. Create an OAuth client of type *Desktop app* and save its JSON as `~/.config/ai-game-bench/youtube_client.json`.
4. Run `uv run bench youtube-login` and follow the steps. Google warns that the app is unverified; it is your own.
5. Optional: write a playlist's id to `~/.config/ai-game-bench/youtube_playlist` and every upload joins it.

**Secrets:** `uv run bench secrets push` saves the tokens to the Azure Key Vault `vas-default` as
`ai-game-bench-*`. On another machine, `uv run bench secrets pull` restores them. Both need `az login`; matches
don't, because they read the local copies.

## Why not BoardGameArena

Its terms ban automated use of the site and second accounts, so the bench has its own implementation and artwork.
