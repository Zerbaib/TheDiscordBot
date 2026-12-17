# TheDiscordBot

A multipurpose Discord bot written in Python with [disnake](https://github.com/DisnakeDev/disnake) and MariaDB: moderation, tickets, logs, levels, economy, casino and community tools. Every server can use it in French or English.

## Features

| Theme | Commands |
| --- | --- |
| Moderation | `/warn` `/warnings` `/delwarn` `/clearwarns` `/timeout` `/untimeout` `/kick` `/softban` `/ban` (temporary or permanent) `/unban` `/purge` |
| Auto-sanctions | `/autosanction add\|remove\|list`: timeout, kick, temporary ban or ban once a member reaches a number of warnings |
| Tickets | `/ticket setup`, `/ticket panel`, `/ticket type add\|remove\|list`: a panel with one button per ticket type, numbered tickets, closing with a reason and a transcript sent to the author and the logs |
| Configuration | `/set welcome\|leave\|logs\|voice\|support\|reset`, `/show` (administrators) |
| Logs | Message edits and deletions, members joining and leaving (with a welcome banner), bans, roles, channels... in the logs channel |
| Levels | XP from messages and voice, `/rank` card, `/leaderboard` |
| Economy | `/balance` `/baltop` `/daily` `/weekly` `/earn` `/pay` |
| Casino | `/caster` (roulette), `/dice`, `/slot` |
| Community | `/giveaway start\|end\|reroll`, `/poll`, temporary voice channels |
| Information | `/help` `/botinfo` `/serverinfo` `/userinfo` `/profile nickname` `/ping` `/joke` |
| Owner | `/stats` `/serverlist` `/inviteget` `/query` `/restart` `/stop` |

## Requirements

- Python 3.13
- A Discord application with a bot token. In the developer portal, enable the three privileged intents (Presence, Server Members, Message Content).
- MariaDB: installed automatically on Windows by `db_server.py`. On Linux, install `mariadb-server`.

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
3. checks the code with ruff and pyright (strict mode). Any error stops the start; `--no-check` skips this step;
4. starts the database and then the bot. Ctrl+C stops both.

On Windows, `db_server.py` downloads a portable MariaDB into `.mariadb/` (no admin rights needed). It then creates the database and its user, and writes their settings into `config/config.json`.

On Linux, `start.sh` starts the `mariadb` service. Create the database and its user yourself, then fill in the `db*` keys described below. The tables are created by the bot when it starts.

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
    "logLevel": "all, info, warn, error, sql or - (no console logs)"
}
```

On Windows, `db_server.py` fills in the `db*` keys.

Each server is then set up from Discord with `/set`: welcome and leave channels, logs channel, temporary voice channel, support role and language.

## Live logs

While the bot runs, it sends every log line to the TCP clients connected on `127.0.0.1:9999` (this machine only, since the logs contain SQL queries). A minimal client:

```python
import socket

with socket.create_connection(("127.0.0.1", 9999)) as client:
    while data := client.recv(4096):
        print(data.decode("utf-8"), end="")
```

Each line is also written to `logs/`, one file per run. `logLevel` filters the categories sent.

## Project structure

```
main.py              Bot entry point
db_server.py         Local MariaDB server (Windows)
start.bat, start.sh  Checks then starts the database and the bot
config/              config.json, emojis.json, rank.json (ranks and XP)
assets/              Font and images (rank card, welcome banner, rank icons)
logs/                One log file per run
src/modules/         Cogs, one folder per theme, loaded automatically
src/utils/           Shared code (database, logs, sanctions, tickets...)
src/lang/            FR and EN texts
src/data/            Constants, version
src/data/migrations/ Numbered database schema scripts
```

## Development

The code follows ruff (`ruff.toml`, self-contained so it gives the same result everywhere) and pyright in strict mode (`pyrightconfig.json`, the same checks as Pylance in VS Code). GitHub Actions runs the same checks on every push and pull request (`.github/workflows/checks.yml`):

```bash
ruff check .
ruff format --check .
pyright
```

To add a command, create a cog in a folder of `src/modules/`: the loader picks it up at the next start. Use the type aliases of `src/utils/hints.py` (`GuildInter`, `Lang`, `option()`...) to stay compatible with strict mode.

### Database changes

The schema is built by numbered scripts in `src/data/migrations/`. The database keeps the number of the last script it ran in the `schema_version` table, and at each start the bot runs only the newer scripts, in order. To change the schema (new column, new table...):

1. Add a file with the next free number, for example `002_add_lang.sql`. Never edit a script that is already merged.
2. Write the SQL statements, separated by `;` (no `;` inside a string or a comment).
3. Restart the bot: every database, new or existing, gets the change.

If the database has a higher version than the scripts of the bot (an older bot on a newer database), the bot stops instead of running on a schema it does not know.

## License

See [LICENSE](LICENSE).
