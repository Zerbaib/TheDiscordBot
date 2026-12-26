# TheDiscordBot

A multipurpose Discord bot written in Python with [disnake](https://github.com/DisnakeDev/disnake) and MariaDB: moderation, tickets, logs, levels, economy, casino and community tools. Every server can use it in French or English (`/set language`, by default the language of the Discord server).

## The project in numbers

| | |
| --- | --- |
| Tests | 415 |
| Test coverage | 99.8% |
| Lines of code of the bot | 10,465 lines of Python in 71 files |
| Lines of code of the tests | 5,704 lines of Python |

Measured on 2026-12-26. Lines include comments and blank lines.

## Features

| Theme | Commands |
| --- | --- |
| Moderation | `/warn` `/warnings` `/delwarn` `/clearwarns` `/timeout` `/untimeout` `/kick` `/softban` `/ban` (temporary or permanent) `/unban` `/purge` |
| Auto-sanctions | `/autosanction add\|remove\|list`: timeout, kick, temporary ban or ban once a member reaches a number of warnings |
| Automod | `/automod filter\|word\|exempt role\|exempt channel\|show`: spam, links, Discord invites and banned words, all off by default. The message is deleted and the member gets a warning, which counts for the auto-sanctions |
| Tickets | `/ticket setup`, `/ticket panel`, `/ticket type add\|remove\|list`: a panel with one button per ticket type, numbered tickets, closing with a reason and a transcript sent to the author and the logs |
| Role buttons | `/rolepanel create\|add\|remove\|delete`: a click gives or takes a role. Roles above the bot or with moderation permissions are refused |
| Configuration | `/set welcome\|leave\|logs\|voice\|support\|suggestions\|language\|reset`, `/show` (administrators) |
| Logs | Message edits and deletions, members joining and leaving (with a welcome banner), bans, roles, channels... in the logs channel |
| Levels | XP from messages and voice, `/rank` card, `/leaderboard` |
| Economy | `/balance` `/baltop` `/daily` `/weekly` `/earn` `/pay` |
| Casino | `/caster` (roulette), `/dice`, `/slot` |
| Community | `/giveaway start\|end\|reroll`, `/poll` |
| Temporary voice channels | Join the creation channel (`/set voice`) to get your own channel, then `/voice rename\|limit\|lock\|unlock\|kick\|transfer` |
| Suggestions | `/suggest` or a plain message in the suggestion channel (`/set suggestions`): an embed with 👍/👎 vote buttons and a discussion thread. Staff answer with `/suggestion accept\|deny\|consider\|reopen`, the author gets a DM |
| Reminders | `/remind add\|list\|remove`: sent by DM, or in the channel if the DMs are closed |
| Information | `/help` `/botinfo` `/serverinfo` `/userinfo` `/profile nickname` `/ping` `/joke` |
| Owner | `/stats` `/serverlist` `/inviteget` `/query` `/restart` `/stop` |

## Requirements

- Python 3.13
- A Discord application with a bot token. In the developer portal, enable the three privileged intents (Presence, Server Members, Message Content).
- MariaDB: installed automatically on Windows by `db_server.py`. On Linux (Debian, Ubuntu), installed automatically by `start.sh` with apt.

## Start the bot

```bash
# Windows
start.bat
# Linux, macOS or Git Bash
./start.sh
```

The script:

1. creates and activates the virtual environment `.venv`;
2. installs or updates `requirements.txt` and `requirements-dev.txt`;
3. checks the code with ruff and pyright (strict mode). Any error stops the start; `--no-check` skips this step. pyright is skipped when less than 700 MB of RAM is free;
4. starts the database and then the bot. Ctrl+C stops both.

On Windows, `db_server.py` downloads a portable MariaDB into `.mariadb/` (no admin rights needed). It then creates the database and its user, and writes their settings into `config/config.json`.

On Linux, `start.sh` runs `db_setup.py`. On first launch (while the `db*` keys of `config/config.json` are not filled), it installs `mariadb-server` with apt if needed, creates the `thediscordbot` database and the `bot` user with a generated password, and writes their settings into `config/config.json`. It needs root, or sudo. On every launch it starts the `mariadb` service if it is stopped. The tables are created by the bot when it starts. To use a remote server instead, fill in the `db*` keys yourself.

## Run with Docker

`docker-compose.yml` runs the bot and MariaDB 11.8 in two containers. The bot waits until the database is ready, then creates its tables. Nothing else to install besides Docker.

1. Create `.env` next to `docker-compose.yml` with the database password (it is in `.gitignore`):

   ```env
   DB_PASS=a-long-random-password
   # Optional, these are the defaults
   DB_USER=bot
   DB_NAME=thediscordbot
   ```

2. Create `config/config.json` (see [Configuration](#configuration)). The `db*` keys must match `.env`, and `dbHost` is the name of the database service:

   ```json
   {
       "token": "Bot token",
       "prefix": "!",
       "ownerId": "Your Discord ID",
       "dbUser": "bot",
       "dbPass": "a-long-random-password",
       "dbHost": "db",
       "dbPort": "3306",
       "dbName": "thediscordbot",
       "logLevel": "info"
   }
   ```

3. Build and start:

   ```bash
   docker compose up -d --build
   ```

Useful commands:

```bash
docker compose logs -f bot          # follow the console of the bot
docker compose stop bot             # stop the bot (the database keeps running)
docker compose up -d --build bot    # apply a code update (after git pull)
docker compose down                 # stop everything, the data is kept
```

Notes:

- The data lives in the `db-data` volume and the log files in `bot-logs`. `docker compose down -v` deletes both.
- `config/` is mounted in the container: edit `config.json` on the host, then `docker compose restart bot`. The container runs as the user with UID 1000. If your UID is different (`id -u`), run `sudo chown -R 1000 config` so the bot can write `emojis.json`.
- The bot exits with code 1 on an error and 0 on `/stop`. Docker restarts it after an error or a reboot, but not after `/stop`. `docker compose stop bot` also stops it.
- The live log server is published on port 9999 of the host (`LOG_PORT` in `.env` to change it). See [Live logs](#live-logs). `docker compose logs -f bot` shows the same lines.
- MariaDB is not published on the host. To open a SQL shell: `docker compose exec db mariadb -u bot -p thediscordbot`.

## Configuration

`config/config.json` is created at the first launch. The bot stops and lists the keys that are still missing.

```json
{
    "token": "Bot token",
    "prefix": "Text command prefix (the bot only uses slash commands)",
    "ownerId": "Discord ID of the bot owner (owner commands)",
    "dbUser": "MariaDB user",
    "dbPass": "Password of that user",
    "dbHost": "Address of the MariaDB server",
    "dbPort": "Port of the MariaDB server (3306)",
    "dbName": "Database name",
    "logLevel": "all, info, warn, error, sql or - (no console logs)",
    "logHost": "Address of the live log server (optional, 0.0.0.0, 127.0.0.1 for this machine only)",
    "logPort": "Port of the live log server (optional, 9999)"
}
```

On Windows, `db_server.py` fills in the `db*` keys.

Each server is then set up from Discord with `/set`: welcome and leave channels, logs channel, temporary voice channel, support role and language.

## Live logs

While the bot runs, it listens on `logHost:logPort` (`0.0.0.0:9999` by default, every interface). A TCP client that connects receives every line already written by this run, then the new lines. The log viewer uses it to follow the bot from another machine.

There is no password and the logs contain SQL queries and errors: keep the port on a local network or a VPN, never open it on the internet. Set `"logHost": "127.0.0.1"` to keep the logs on this machine only.

A minimal client:

```python
import socket

with socket.create_connection(("192.168.1.20", 9999)) as client:
    while data := client.recv(4096):
        print(data.decode("utf-8"), end="")
```

Each line is also written to `logs/`, one file per run. `logLevel` filters the categories sent.

## Project structure

```
main.py              Bot entry point
db_server.py         Local MariaDB server (Windows)
db_setup.py          Installs and sets up MariaDB (Linux)
Dockerfile           Image of the bot
docker-compose.yml   Bot + MariaDB with Docker
start.bat, start.sh  Checks then starts the database and the bot
config/              config.json, emojis.json, rank.json (ranks and XP)
assets/              Font and images (rank card, welcome banner, rank icons)
logs/                One log file per run
src/modules/         Cogs, one folder per theme, loaded automatically
src/utils/           Shared code (database, logs, sanctions, tickets...)
src/lang/            FR and EN texts
src/data/            Constants, version
src/data/migrations/ Numbered database schema scripts
tests/               Test suite (pytest)
```

## Development

The code follows ruff (`ruff.toml`, self-contained so it gives the same result everywhere) and pyright in strict mode (`pyrightconfig.json`, the same checks as Pylance in VS Code). GitHub Actions runs the same checks on every push and pull request (`.github/workflows/checks.yml`):

```bash
ruff check .
ruff format --check .
pyright
```

To add a command, create a cog in a folder of `src/modules/`: the loader picks it up at the next start. Use the type aliases of `src/utils/hints.py` (`GuildInter`, `Lang`, `option()`...) to stay compatible with strict mode.

### Tests

```bash
pytest          # run the tests
pytest --cov    # same, fails under 95% of coverage
```

The tests need neither a token nor the network: Discord is simulated (`tests/helpers.py`). The queries run on a real MariaDB, started in a temporary folder and deleted at the end, so your `config/config.json` and your database are never touched. This needs the MariaDB programs (`mariadb-server` on Debian and Ubuntu), but neither root nor a running service.

To use another server, set `TEST_DB_HOST`, and if needed `TEST_DB_PORT`, `TEST_DB_USER` and `TEST_DB_PASS`. The `thediscordbot_test` database of that server is deleted and created again at each run.

GitHub Actions runs them on every push and pull request.

### Database access

The methods of `Saver` (`src/utils/saver.py`) are async: always `await` them. Each query runs in a small thread pool with its own pool of connections, so a slow query never freezes the bot.

- **Read then write the same row** (balance, XP...): hold the lock of the member for the whole sequence, for example `async with economy_lock.hold((guild_id, user_id)):`. Two commands of the same member could otherwise interleave and lose an update.
- **Cache**: the guild config (`get_config`) and the ticket types (`get_types`) are kept in memory. Any query that writes to their table empties the cache, so always write through `Saver`. A change made by hand in the database is seen within 10 minutes.

### Database changes

The schema is built by numbered scripts in `src/data/migrations/`. The database keeps the number of the last script it ran in the `schema_version` table, and at each start the bot runs only the newer scripts, in order. To change the schema (new column, new table...):

1. Add a file with the next free number, for example `002_add_lang.sql`. Never edit a script that is already merged.
2. Write the SQL statements, separated by `;` (no `;` inside a string or a comment).
3. Restart the bot: every database, new or existing, gets the change.

If the database has a higher version than the scripts of the bot (an older bot on a newer database), the bot stops instead of running on a schema it does not know.

## License

See [LICENSE](LICENSE).
