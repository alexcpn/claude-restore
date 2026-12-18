# claude-restore

Bring your [Claude Code](https://claude.com/claude-code) terminal sessions back on Linux, after a reboot, a crash, or an accidental quit.

- **Pick from a list:** press Super, type `restore`, tick the sessions you want, and they reopen as tabs in one new terminal window.
- **Automatic after a reboot:** sessions that were open when the machine went down reopen at login.

It is a single Python file. The only dependency beyond Python is the GTK 3 bindings that GNOME desktops already ship.

## Requirements

- Linux with a GNOME-style desktop and `gnome-terminal`
- PyGObject with GTK 3 for the picker dialog; most GNOME desktops include it
- systemd user services
- Python 3.8 or newer
- Claude Code, with `claude` on your `PATH` or at `~/.local/bin/claude`

Developed and tested on Pop!_OS (GNOME, X11). On Debian or Ubuntu, the desktop packages can be installed with:

```bash
sudo apt install gnome-terminal python3-gi gir1.2-gtk-3.0
```

## Install

With [uv](https://docs.astral.sh/uv/):

```bash
uv tool install git+https://github.com/alexcpn/claude-restore
claude-restore install
```

With [pipx](https://pipx.pypa.io/):

```bash
pipx install git+https://github.com/alexcpn/claude-restore
claude-restore install
```

Plain `pip install git+https://github.com/alexcpn/claude-restore` works inside a virtual environment that you keep. Recent Debian and Ubuntu releases block `pip` outside one, so use uv or pipx there.

Or run it from a clone, with nothing to install. Use `python3 claude_restore.py` wherever this page says `claude-restore`:

```bash
git clone https://github.com/alexcpn/claude-restore.git
cd claude-restore
python3 claude_restore.py install
```

The GTK bindings come from your system packages, not from pip. uv and pipx environments cannot see those, so the picker runs under `/usr/bin/python3` when needed.

`claude-restore install` records the absolute path of the program. Run it again if you move the clone, or if the tool is reinstalled under a different Python version.

It creates three things, all in your home directory:

| File | Purpose |
| --- | --- |
| `~/.config/systemd/user/claude-restore-snapshot.{service,timer}` | Records running sessions every minute |
| `~/.config/autostart/claude-restore.desktop` | Reopens the previous boot's sessions at login |
| `~/.local/share/applications/claude-restore.desktop` | Adds "Claude Restore" to the app launcher |

If the app does not appear when you search for it, log out and back in.

## Usage

Press **Super**, type **restore**, and press Enter. The list shows the 15 most recent sessions that are not running, with their last-active time, title and folder.

| Key | Action |
| --- | --- |
| ↑ ↓ | Move between sessions |
| Space | Tick or untick the highlighted session |
| Enter | Reopen the ticked sessions, or the highlighted one if none are ticked |
| Esc | Close without reopening anything |

You can also tick boxes with the mouse and click **Restore**.

From a terminal:

| Command | What it does |
| --- | --- |
| `claude-restore restore` | Opens the checkbox picker |
| `claude-restore list` | Shows running sessions and the previous boot's sessions |
| `claude-restore auto-restore --dry-run` | Shows what the login step would reopen |
| `claude-restore auto-restore --force` | Reopens the previous boot's sessions again |
| `claude-restore export [PATH]` | Zips all conversations, into your home folder by default |
| `claude-restore export --upload gdrive:claude` | Also uploads the zip to Google Drive with rclone |

The picker leaves out headless (`sdk-cli`) runs, sessions that are already running, and sessions whose folder no longer exists.

After a reboot, auto-restore reopens each boot's sessions only once. A session has to be open for a timer run, about a minute, and have at least one message to be included. Sessions you quit more than about 150 seconds before the shutdown are not reopened automatically, but you can still get them from the picker.

### Exporting conversations

In the picker, click **Export…**. It zips all your conversations into your home folder, then opens that folder and Google Drive in your browser, so you can drag the zip in. Nothing is uploaded until you do.

From a terminal, `claude-restore export` makes the same zip. Both include everything in `~/.claude/projects/`. To restore it on another machine, unzip it inside `~/.claude`; sessions reopen only if their project folders exist at the same paths.

To upload from the terminal with `--upload`, install [rclone](https://rclone.org/drive/) and run `rclone config` once to connect your account. To email the zip, attach it yourself; many providers, including Gmail, limit attachments to about 25 MB.

**The zip is not encrypted.** It holds full conversations, including any passwords, keys or private code that appeared in them.

## Uninstall

```bash
claude-restore uninstall
uv tool uninstall claude-restore    # or: pipx uninstall claude-restore
rm -rf ~/.local/state/claude-restore
```

Run `claude-restore uninstall` first: it removes the timer and both launcher entries, which uv and pipx do not know about. The last line removes the saved snapshots and log.

## Limitations

This tool reads `~/.claude/sessions/<pid>.json` and the transcripts in `~/.claude/projects/`. Neither is a documented interface, so a Claude Code update can stop sessions from being listed.

Only `gnome-terminal` is supported.

## Privacy and security

- The tool makes no network connections, except that `export --upload` runs `rclone` to send the zip where you ask. **Export…** opens Google Drive in your browser, but uploads nothing itself.
- It reads session metadata and transcript files locally, and shows only each session's title, folder and last-active time.
- Snapshots in `~/.local/state/claude-restore/` contain session IDs, names and folder paths, but no conversation content. The `snapshots` folder is created with mode `0700`.
- Terminal commands are built with `shlex` quoting, and no value from a transcript is run unquoted.

CI runs on every push and pull request, and weekly:

| Scan | Covers |
| --- | --- |
| [Bandit](https://bandit.readthedocs.io/) | Python security issues; fails on Medium severity or higher |
| [Gitleaks](https://github.com/gitleaks/gitleaks) | Secrets anywhere in git history |
| [CodeQL](https://codeql.github.com/) | Static analysis; runs only while the repository is public, because GitHub requires a paid plan for private repositories |

Dependabot keeps the pinned GitHub Actions up to date.

## Development

```bash
python3 -m unittest -v
```

The tests use temporary directories and mock the terminal and dialog, so they do not touch your real sessions.

## License

[Apache License 2.0](LICENSE)
