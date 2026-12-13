# Deploy on Ubuntu 20.04.6 LTS

This guide runs the bot on an Ubuntu 20.04.6 LTS server as a systemd service. The service starts the bot when the server boots, and restarts it if it crashes.

## Before you start

You need:

- The bot set up in Discord, with its token and the trigger channels' IDs. See [Configure](Configure.md), steps 1 to 3.
- An Ubuntu 20.04.6 LTS server that you can reach over SSH with a user that can run `sudo`.
- Outgoing internet access on the server. The bot connects out to Discord, so you don't need to open any incoming ports.

Ubuntu 20.04 comes with Python 3.8, but the bot needs Python 3.14. You will install Python 3.14 with uv, only for the bot's user. Don't install Python with `apt`, and don't change the system's Python.

Run only one copy of the bot with the same token. If the bot is running on your computer, stop it before you start it on the server.

This bot can run on the same server as the co-working bot it was copied from, and the temporary room bot that one was copied from. They use different users, folders and service names (`focusedwriting` here, `coworking` and `tempvoice` there), and each needs its own token.

## 1. Install the tools

Install curl and git:

```sh
sudo apt update
sudo apt install -y curl git
```

Install uv into `/usr/local/bin`, so that every user can run it:

```sh
curl -LsSf https://astral.sh/uv/install.sh | sudo env UV_INSTALL_DIR=/usr/local/bin UV_NO_MODIFY_PATH=1 sh
uv --version
```

## 2. Create a user for the bot

```sh
sudo adduser --system --group --home /opt/focusedwriting focusedwriting
```

The bot runs as the `focusedwriting` user, which can't log in. The user's home folder, `/opt/focusedwriting`, will hold the code, Python and the database.

## 3. Get the code

Open a shell as the bot's user. Run the rest of the commands in steps 3 to 6 in this shell:

```sh
sudo -u focusedwriting -H bash
cd ~
```

If the code is in a git repository that the server can reach, clone it:

```sh
git clone <repository-url> app
```

Otherwise, copy it from your computer:

1. On your computer, in the project folder, pack the code into an archive. Leave out your `.venv`, `.env` and database:

   ```sh
   tar --exclude=.git --exclude=.venv --exclude=.env --exclude="*.db" --exclude=__pycache__ --exclude=.pytest_cache -czf ../focusedwriting.tar.gz .
   scp ../focusedwriting.tar.gz <you>@<server>:/tmp/
   ```

   These commands work in PowerShell on Windows 10 and later, as well as on macOS and Linux.

2. On the server, in the bot user's shell, unpack the archive:

   ```sh
   mkdir app
   tar -xzf /tmp/focusedwriting.tar.gz -C app
   ```

## 4. Install Python and the libraries

```sh
cd ~/app
uv python install
uv sync --frozen --no-dev
```

- `uv python install` reads `.python-version` and installs Python 3.14 under `/opt/focusedwriting`. It warns that `/opt/focusedwriting/.local/bin` is not on your PATH. You can ignore the warning, because the bot runs the Python in `.venv` directly.
- `uv sync` creates `.venv` and installs the exact library versions from `uv.lock`, without the test tools.

## 5. Create the .env file

```sh
cp .env.example .env
chmod 600 .env
nano .env
```

Fill in `DISCORD_TOKEN` and `TRIGGER_CHANNEL_IDS`, and `BUG_REPORT_CHANNEL_ID` if you want one, as described in [Configure](Configure.md#4-fill-in-the-env-file).

Also set `DATABASE_PATH=/opt/focusedwriting/bot.db`. This keeps the database outside the `app` folder, so it is safe when you replace the code.

## 6. Try the bot

```sh
.venv/bin/python main.py
```

When the bot logs `Watching trigger channel '<name>' in '<server>'` for each trigger channel, join one of them in Discord. The bot should create a voice channel called "📝<your name>'s Writing Space", move you into it, and post a countdown in its text chat.

Press **Ctrl+C** to stop the bot, then type `exit` to leave the bot user's shell.

## 7. Run the bot as a service

Run this step as your own user, not in the bot user's shell: the bot's user can't use `sudo`. If you haven't left that shell yet, type `exit`. `whoami` should print your own username, not `focusedwriting`.

Create the service file:

```sh
sudo tee /etc/systemd/system/focusedwriting.service > /dev/null <<'EOF'
[Unit]
Description=Focused writing Discord bot
Wants=network-online.target
After=network-online.target

[Service]
User=focusedwriting
Group=focusedwriting
WorkingDirectory=/opt/focusedwriting/app
ExecStart=/opt/focusedwriting/app/.venv/bin/python main.py
Restart=on-failure
RestartSec=10
NoNewPrivileges=yes
PrivateTmp=yes
ProtectSystem=full
ProtectHome=yes

[Install]
WantedBy=multi-user.target
EOF
```

Start the service, and set it to start at boot:

```sh
sudo systemctl daemon-reload
sudo systemctl enable --now focusedwriting
systemctl status focusedwriting
```

The status should say `active (running)`.

## Everyday tasks

### Read the logs

```sh
journalctl -u focusedwriting -f          # follow new lines; Ctrl+C to stop
journalctl -u focusedwriting -b          # everything since the server booted
```

### Restart or stop the bot

Restart the bot after you change `.env`:

```sh
sudo systemctl restart focusedwriting
sudo systemctl stop focusedwriting
```

While the bot is stopped, nobody can create a channel, and empty channels are not deleted. When it starts again, the bot deletes the channels that emptied in the meantime. It also forgets any mutes: see the [README](../README.md#limitations).

### Update the bot

Open a shell as the bot's user, and get the new code:

```sh
sudo -u focusedwriting -H bash
cd ~/app
git pull
```

If you copied the code instead, unpack the new archive over the old files with `tar -xzf /tmp/focusedwriting.tar.gz -C ~/app`.

Then, still in the bot user's shell, install any new libraries, leave the shell and restart the service:

```sh
uv sync --frozen --no-dev
exit
sudo systemctl restart focusedwriting
```

### Back up the database

`sqlite3` can copy the database safely while the bot is running:

```sh
sudo apt install -y sqlite3
sudo -u focusedwriting sqlite3 /opt/focusedwriting/bot.db ".backup '/opt/focusedwriting/bot-backup.db'"
```

Copy `bot-backup.db` somewhere off the server.

## Troubleshooting

| Problem | Cause and fix |
|---|---|
| `systemctl status` shows the service restarting again and again | The bot stops at start-up when a setting is wrong. Find the reason with `journalctl -u focusedwriting -n 50`, then see [Check the settings](Configure.md#5-check-the-settings). |
| `systemctl status` shows `status=200/CHDIR` | The service can't enter its `WorkingDirectory`, so the bot never starts. The code must be in `/opt/focusedwriting/app`, as in step 3: the service file's `ProtectHome=yes` hides `/home` from the service, so code under `/home` can't run. Move the code there, repeat step 4 as the bot's user, and use the service file from step 7 unchanged. |
| `systemctl status` shows `status=203/EXEC` | The service can't run `.venv/bin/python`. Usually `uv python install` and `uv sync` were run as another user, so `.venv` points to a Python that the bot's user can't reach. Delete `.venv` and repeat step 4 in the bot user's shell. |
| The log says `is not a voice channel the bot can see` | One of the IDs in `TRIGGER_CHANNEL_IDS` is wrong, or the bot can't view that channel. |
| No channel is created when you join a trigger channel | The log shows `Could not create a channel` and the reason. The bot also tells the member in the trigger channel's text chat, if it can post there; if the log shows `Could not post a notice`, give it Send Messages in that channel. |
| The new channel has no naming prompt, and is deleted after 2 minutes | The bot can't post in the new channel's text chat. Give it Send Messages and Embed Links in the category. The log shows `Could not post the naming prompt`. |
| No control panel appears after naming the channel | The same cause. The log shows `Could not post the control panel`. |
| Members are told `I'm missing a permission I need for that` | The bot lacks a permission in the category, or the category grants a permission the bot doesn't hold. See [Choose a category](Configure.md#choose-a-category). |
| Members are told `Discord isn't letting me create any more channels in this server` | Discord limits how many channels a bot can create in a server in about a day, to a few thousand. Wait until the time the message gives. If it happens after only a few channels, the bot is missing its workaround for a discord.py bug (`bot/adapters/driving/discord/rate_limits.py`); restarting the bot lets it create one more channel. The log shows `Discord refuses to create more channels`. |
| Two channels are created for one member | Another copy of the bot is running with the same token, perhaps on your computer. Stop it. |
| `sudo` asks for the password for `focusedwriting` | You are still in the bot user's shell, and that user has no password and can't use `sudo`. Press Ctrl+C, type `exit`, and run the command again as your own user. |
| `uv: command not found` | uv isn't in `/usr/local/bin`. Repeat step 1. |
