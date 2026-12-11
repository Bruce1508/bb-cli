<div align="center">

# bb-cli

### Blackboard in your terminal, with an AI assistant that answers from your real course data.

**Sync deadlines, grades, announcements and course files to your own computer, then ask about them in plain English.**

[![PyPI](https://img.shields.io/pypi/v/blackboard-cli?style=for-the-badge&logo=pypi&logoColor=white&color=3775A9)](https://pypi.org/project/blackboard-cli/)
[![Python](https://img.shields.io/pypi/pyversions/blackboard-cli?style=for-the-badge&logo=python&logoColor=white&color=3776AB)](https://pypi.org/project/blackboard-cli/)
[![CI](https://img.shields.io/github/actions/workflow/status/Bruce1508/bb-cli/ci.yml?branch=main&style=for-the-badge&logo=githubactions&logoColor=white&label=CI)](https://github.com/Bruce1508/bb-cli/actions/workflows/ci.yml)
[![Downloads](https://img.shields.io/pypi/dm/blackboard-cli?style=for-the-badge&logo=icloud&logoColor=white&color=8A2BE2)](https://pypi.org/project/blackboard-cli/)
[![License](https://img.shields.io/github/license/Bruce1508/bb-cli?style=for-the-badge&color=2EA44F)](https://github.com/Bruce1508/bb-cli/blob/main/LICENSE)
[![Stars](https://img.shields.io/github/stars/Bruce1508/bb-cli?style=for-the-badge&logo=github&color=181717)](https://github.com/Bruce1508/bb-cli/stargazers)

[Features](#features) · [Quick start](#quick-start) · [AI chat](#ai-chat) · [Commands](#commands) · [MCP](#mcp) · [Development](#development)

</div>

<p align="center">
  <img src="https://raw.githubusercontent.com/Bruce1508/bb-cli/main/.github/assets/README-hero.png" alt="Blackboard data flowing through bb-cli into a private local database" width="100%" />
</p>

> [!IMPORTANT]
> `bb-cli` is in alpha and works with **Blackboard Ultra** only. Schools set up Blackboard differently, so a selector may occasionally need an update.

<a id="features"></a>

## What it does

Finding one due date in Blackboard usually means opening a browser and clicking through several course pages. `bb-cli` logs in once, copies your deadlines, grades, announcements and course files into a database on your own computer, and keeps that copy up to date.

After that you can look things up with short commands like `bb due` and `bb grades`, or just ask: `bb chat "what should I work on first?"`. The chat runs on a local model through Ollama. It gets every answer by calling tools against your local database, so it doesn't make up dates or grades.

## What's under the hood

- **A tool-calling AI agent.** `bb chat` gives a local model 19 tools for deadlines, grades, announcements, file search, syncing and downloads. Answers come from tool results, and the arguments the model sends are validated with Pydantic before a tool runs.
- **One tool layer, two front ends.** The chat and the MCP server call the same tool registry, so Claude Desktop, Cursor or Codex can query the same data the CLI shows.
- **Scraping that is easy to repair.** Playwright drives a real Chromium login, including your school's MFA. CSS selectors live in a TOML file instead of the code, so when Blackboard changes its UI the fix is usually a one-file edit.
- **Change detection.** Each sync compares the old data with the new, so a moved deadline or a new grade shows up as a change, and the same alert is never sent twice within six hours.
- **Security.** The saved browser session is encrypted with Fernet and readable only by you. The key lives in your OS keyring.
- **Tested on real data.** CI runs 900+ tests, lint and a package build on every pull request. Before a release, the built package is also run against a real Blackboard database and a real local model. That step has caught bugs the unit tests missed, such as the chat skipping a quiz announcement because the model only asked for unread ones.

Built with Python 3.11+, Typer, Rich, Playwright, SQLite, Ollama, MCP and uv.

<table>
  <tr>
    <td width="33%" valign="top"><h3>One-command sync</h3>Pulls the iCal feed, Activity Stream, grades, announcements and recent course content into one local view.</td>
    <td width="33%" valign="top"><h3>Grounded AI chat</h3>Ask questions in plain English. The model calls real tools against your data instead of guessing.</td>
    <td width="33%" valign="top"><h3>Local by default</h3>The database lives at <code>~/.bb/bb.db</code>, Ollama runs on your machine, and the browser session is encrypted.</td>
  </tr>
  <tr>
    <td width="33%" valign="top"><h3>Change alerts</h3>Shows moved deadlines, newly posted grades and changed grades, without duplicate notifications.</td>
    <td width="33%" valign="top"><h3>Course toolbox</h3>Browse course content, search it, download files, read PDFs and open items in the browser.</td>
    <td width="33%" valign="top"><h3>MCP-ready</h3>Gives the same 19 tools to Codex Desktop, Claude Desktop, Cursor or any other MCP client.</td>
  </tr>
</table>

<p align="center">
  <img src="https://raw.githubusercontent.com/Bruce1508/bb-cli/main/.github/assets/terminal-preview.svg" alt="Illustrative bb-cli sync, deadlines, and AI chat output" width="100%" />
</p>

## How it works

```mermaid
flowchart LR
    ICAL["📅 Blackboard iCal"] --> SYNC["🔄 bb sync"]
    STREAM["🌐 Activity Stream"] --> SYNC
    PAGES["🏫 Grades, announcements<br/>and course content"] --> SYNC

    SYNC --> DB[("🔐 Local SQLite")]
    DB --> CLI["💻 Rich CLI"]
    DB --> CHAT["🤖 bb chat"]
    DB --> MCP["🧩 MCP server"]
    DB --> ALERTS["🔔 Notifications"]
    CHAT <--> OLLAMA["🦙 Local Ollama"]
```

1. `bb auth` opens Chromium so you can log in the way you normally do, MFA included.
2. The browser session is encrypted with Fernet. The key goes in the OS keyring when one is available.
3. `bb sync` collects data from the iCal feed, logged-in Blackboard pages and the API endpoints Blackboard exposes.
4. Records are saved to SQLite. Changes are recorded before the new values replace the old ones.
5. The CLI, the AI chat, notifications and the MCP server all read from that one database.

<a id="quick-start"></a>

## Quick start

### 1. Install and set up

```bash
uv tool install blackboard-cli   # or: pipx install blackboard-cli
bb setup                         # one-time: settings, login, first sync, auto-sync
bb                               # what's due today
```

You need **Python 3.11+**. `bb setup` walks you through `bb init` (school URL, optional iCal feed, notifications), `bb setup-browsers` (installs the Chromium used to log in and scrape), `bb auth` (login and MFA), your first `bb sync`, and optional auto-sync. Each step also works on its own.

### 2. Use it

```bash
bb today
bb due --days 7
bb grades
bb changes
bb course BTP200 --tree
bb chat "what should I work on first?"
```

> [!TIP]
> In Blackboard Ultra, the iCal URL is under **Calendar → Calendar Settings → Share Calendar**. With it, deadlines keep syncing even when your login session has expired.

<a id="ai-chat"></a>

## Ask your courses anything

`bb chat` is an assistant that streams its answers and runs on a local [Ollama](https://ollama.com/) model. It can look up deadlines, grades, announcements, recent changes and course content. It can also read and search the PDF, DOCX, PPTX, TXT and Markdown files you've downloaded.

It can act for you too: sync Blackboard, refresh a course's content, or download up to five files per request. Course names don't have to be exact ("oop" or "btp" works), and if a name matches more than one course, it asks which one you meant.

```console
$ bb chat
🎓 bb chat  (ollama • qwen3:8b)
Type '/exit' to quit, '/help' for commands

You: what do I have due this week?
  Looking up upcoming deadlines...

bb: You have two items due this week. BTP200 Lab 4 is first,
    due tomorrow at 11:59 PM.
```

Install Ollama and pull a model that handles tool calling well:

```bash
ollama pull qwen3:8b
ollama serve
bb chat
```

| Chat command | Action |
|---|---|
| `/sync` | Refresh Blackboard data without leaving chat |
| `/quiz <course> <file>` | Quiz yourself on a course file, one question at a time, using only what the file says |
| `/resume` | Bring back the previous conversation (or start with `bb chat --resume`) |
| `/courses` | List your courses |
| `/think` | Turn deeper reasoning on or off |
| `/clear` | Clear saved conversation history |
| `/help` | Show all chat commands |
| `/exit` or `/quit` | Leave the chat |

To ask a single question and exit, run `bb chat "summarize the latest announcements"`. Each `bb chat` starts a new conversation.

## Know what changed

On every sync, `bb-cli` compares the old data with the new, records what changed, and sums it up in one line:

```console
$ bb changes
BTP200: Lab 4 due date moved to Fri Sep 18; OPS445: Quiz 3 now graded
```

It tracks three kinds of change. A moved deadline keeps both the old and new due dates. A posted grade is recorded when an item gets its first score. A changed grade is recorded when Blackboard updates an existing score.

Running `bb changes` marks what you've seen; `bb changes --all` shows the history without marking anything. The same change alert is never sent twice within six hours.

<a id="mcp"></a>

## Use it from your AI client

`bb mcp-server` exposes every tool in the shared registry over **stdio MCP**. Your AI client can then look up deadlines and grades, search course content, read downloaded PDFs, check recent changes or gather study material, all without touching Blackboard itself.

Example configuration for clients that use the standard `mcpServers` format:

```json
{
  "mcpServers": {
    "bb-cli": {
      "command": "bb",
      "args": ["mcp-server"]
    }
  }
}
```

<details>
<summary><strong>View all 19 MCP / AI tools</strong></summary>

| Data tools | Study tools | Action tools |
|---|---|---|
| `get_briefing` | `summarize_content` | `sync_now` |
| `get_upcoming_deadlines` | `generate_study_plan` | `refresh_course_content` |
| `get_grades` | `extract_key_concepts` | `download_course_file` |
| `get_announcements` | `estimate_study_time` |  |
| `get_course_list` |  |  |
| `get_sync_status` |  |  |
| `get_recent_changes` |  |  |
| `get_course_content` |  |  |
| `search_content` |  |  |
| `search_file_text` |  |  |
| `list_downloaded_files` |  |  |
| `read_file_content` |  |  |

</details>

> [!NOTE]
> Chat through Ollama stays on your computer. If you connect `bb-cli` to an MCP client that uses a hosted model, the tool results go to that model, and that client's privacy policy applies.

<a id="commands"></a>

## Command reference

| Command | What it does |
|---|---|
| `bb` / `bb today` | What matters today: urgent deadlines, changes, unread announcements |
| `bb setup` | One-time guided setup: settings, browser, login, first sync, auto-sync |
| `bb init` | Create `~/.bb/config.toml` and the database |
| `bb auth` | Log in through Chromium and save an encrypted session |
| `bb sync` | Sync everything from Blackboard |
| `bb import-ical <URL>` | Import an iCal deadline feed and remember it |
| `bb due` | Show upcoming deadlines, most urgent first |
| `bb grades` | Show scores and submission status |
| `bb ann` | Show recent or unread announcements; `--search "quiz 5"` finds them by topic |
| `bb changes` | Show moved deadlines and new or changed grades |
| `bb status` | Check the login session, database counts and recent syncs |
| `bb course <COURSE>` | Browse a course's content |
| `bb download <COURSE>` | Download one file, many files, or every file of a type |
| `bb open <COURSE> <ITEM>` | Open a course item in the browser |
| `bb chat [QUERY]` | Start the AI chat or ask one question |
| `bb mcp-server` | Start the local stdio MCP server |
| `bb auto-setup` | Schedule background syncs with launchd or cron |
| `bb cache-clear [COURSE]` | Clear cached course content for one course or all |
| `bb setup-browsers` | Install Playwright Chromium |
| `bb version` | Print the installed version |

Useful flags:

```bash
bb sync --ical-only          # skip authenticated browser work
bb sync --dry-run            # inspect the iCal phase without writes
bb sync --refresh-only       # verify the saved session
bb due --course BTP200 --json
bb changes --all --days 30
bb download BTP200 --type pdf --dry-run
bb auto-setup --interval 2
```

Run `bb <command> --help` to see every option.

## Privacy and security

| Area | How it's handled |
|---|---|
| Course data | Stored on your computer in SQLite at `~/.bb/bb.db` (WAL mode) |
| Browser session | Encrypted with Fernet and readable only by you (`0600`) |
| Encryption key | Kept in the OS keyring, or derived from a password with PBKDF2 when there is no keyring |
| AI chat | Ollama runs on your computer, so no hosted AI service is needed |
| Selectors | Kept in a TOML file, so a Blackboard UI change doesn't need a code change |
| Sync safety | If the login has expired, the sync stops before it writes anything to the database |

## Configuration

`bb init` creates `~/.bb/config.toml`:

```toml
lms_type = "blackboard_ultra"
lms_url = "https://your-school.blackboard.com"
ical_url = "https://your-school.blackboard.com/.../calendar.ics"
sync_interval_hours = 4

[notification]
provider = "terminal" # terminal | ntfy | telegram | discord
ntfy_topic = ""
telegram_token = ""
telegram_chat_id = ""
discord_webhook = ""
daily_digest = true    # one morning summary per day
digest_hour = 7        # local hour; the first sync after it sends the digest

[ai]
provider = "ollama"
model = ""             # empty = auto-detect an installed model
think = false
```

Desktop notifications work on macOS and Linux. For alerts on your phone or other devices, use [ntfy](https://ntfy.sh/), Telegram or Discord. You get a reminder 24 hours before a deadline and another 6 hours before, once each. Set `daily_digest = false` to turn off the morning summary.

## Architecture

```text
bb/
├── adapters/      # LMS interface, registry, and Blackboard Ultra adapter
├── ai/            # chat orchestration, prompts, and Ollama provider
├── mcp/           # FastMCP stdio server
├── models/        # course content tree models
├── notify/        # terminal, ntfy, Telegram, and Discord notifications
├── parsers/       # iCal parser and HTML extraction
├── security/      # encrypted Playwright session lifecycle
├── tools/         # shared query + study tools for chat and MCP
├── changes.py     # pure diff and human-readable change digest logic
├── cli.py         # Typer command surface
├── db.py          # SQLite schema, migrations, and queries
└── sync.py        # multi-phase sync orchestration
```

The main design decision is `bb/tools/`. Both `bb chat` and `bb mcp-server` call the same tool registry, so every AI answer comes from the same local data the CLI shows.

<a id="development"></a>

## Development

The project uses [uv](https://docs.astral.sh/uv/) for dependencies and environments.

```bash
git clone https://github.com/Bruce1508/bb-cli.git
cd bb-cli

uv sync --all-groups
uv run playwright install chromium
uv run pytest tests/ -v
uv run ruff check bb/
uv build
```

The tests use in-memory or temporary SQLite databases, saved Blackboard HTML pages, and mocked Playwright and Ollama. You don't need a Blackboard account to run them.

## Roadmap and limitations

Planned:

- Canvas, Moodle and Brightspace adapters, built on the existing LMS interface
- Optional hosted AI providers next to local Ollama
- Test fixtures from more Blackboard Ultra schools

Current limitations:

- Blackboard Ultra is the only supported LMS so far.
- Blackboard pages and APIs can behave differently from school to school.
- Some course "Document" pages don't expose a direct file link. Use `bb open` for those.
- You usually need to log in again after about 24 hours.
- Windows has no desktop notifications yet. Use ntfy instead.

## Contributing

Issues and pull requests are welcome. Before opening a PR, run:

```bash
uv run pytest tests/
uv run ruff check bb/
```

If you fix a selector that broke at your school, please include a sanitized HTML fixture. Never commit cookies, session files, course materials or real student data.

## License

Distributed under the [MIT License](https://github.com/Bruce1508/bb-cli/blob/main/LICENSE).

---

<div align="center">

Built for students who would rather type one command than open twelve tabs.

**[PyPI](https://pypi.org/project/blackboard-cli/) · [Report a bug](https://github.com/Bruce1508/bb-cli/issues) · [Request a feature](https://github.com/Bruce1508/bb-cli/issues/new)**

</div>
