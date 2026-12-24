# SteamX

[简体中文](README.md)

Records what a Steam user and their friends play, when, for how long, and who they probably played with. Self-hosted, single user, viewed in the browser. The interface is available in English and Chinese.

![Stats](docs/images/stats-en.png)

- **Activity and timeline**: online status, games, CS2 stats, library and wishlist changes, profile look, achievements, badges, friends, groups, comments, screenshots, artwork, guides, reviews, profile and ban changes.
- **CS2 matches and teammates (optional)**: with your own Leetify key, shows score, rank, K/D/A and ADR for about the last 100 matches, and who was often on the same team. Data comes from Leetify and is only cached briefly, never stored.
- **Hidden play**: when someone appears offline but their playtime grows, SteamX estimates when and how long they played, and marks it as an estimate.
- **Played with**: based on shared lobby, server, and start/stop times, rated “Very likely”, “Likely” or “Weak”.
- **Friend graph**: see which friends know each other, and add notes and tags to people.
- **Full friend profiles**: level, achievements, CS2, wishlist, screenshots and groups are loaded when you open a friend, and reused for half an hour.
- **Stats**: daily playtime over 7, 30 or 90 days, most played games, comparison with friends.
- **Other sites**: one-click links to CSRep, CSStats, Leetify, FACEIT Finder and more.

Screenshots use made-up data.

## Install

### Linux

Install [Docker](https://docs.docker.com/engine/install/), then run:

```bash
git clone https://github.com/wuyan1337/SteamX.git steamx
cd steamx
./install.sh
```

The script prints the address and a random password.

### Windows

Install [Git](https://git-scm.com/download/win) and [Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/). Open Docker Desktop, wait until it is running, then run these lines in PowerShell:

```powershell
git clone https://github.com/wuyan1337/SteamX.git steamx
cd steamx
docker compose up -d --build --wait
docker compose exec steamx cat /data/initial_password.txt
```

The last line prints the initial password. The address is http://127.0.0.1:8890.

Nothing is recorded while the PC is off, asleep, or Docker Desktop is closed. To record all the time, turn off automatic sleep and let Docker Desktop start when you sign in.

### After installing

After logging in, the page walks you through choosing a password, adding a [Steam API key](https://steamcommunity.com/dev/apikey) and adding someone to track.

The page is only reachable from the machine itself. For a remote server, run `ssh -L 8890:127.0.0.1:8890 user@server` on your computer and open http://127.0.0.1:8890.

| Task | Command |
|---|---|
| Update on Linux (keeps data) | `git pull && ./install.sh` |
| Update on Windows (keeps data) | `git pull`, then `docker compose up -d --build --wait` |
| Reset the password | `docker compose exec steamx steamx reset-password` |
| Logs | `docker compose logs --tail 50` |

## Before you use it

- Only public data is read. Private profiles stay private, and nothing from before installation can be recovered.
- Follow the [Steam Web API terms](https://steamcommunity.com/dev/apiterms) and your local law. The terms restrict collecting other people's data, and Steam may revoke your key. Do not use this to harass or stalk anyone.
- Not affiliated with Valve. Code is under the [MIT license](LICENSE); see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
