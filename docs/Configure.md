# Configure

This guide covers everything the bot needs before it can run. You create the bot in Discord, invite it to your server, set up one or more trigger channels, and fill in the `.env` file. Then follow [Install](Install.md) to run the bot on your computer, or [Deploy](Deploy.md) to run it on a server.

## 1. Create the bot in Discord

1. Open the [Discord Developer Portal](https://discord.com/developers/applications) and sign in.
2. Click **New Application** and give it a name. Members will see this name on the bot. Click **Create**.
3. On the **General Information** page, copy the **Application ID**. You need it for the invite link in step 2.
4. On the **Bot** page, click **Reset Token** and copy the token. This is your `DISCORD_TOKEN`.
   - Discord shows the token only once. If you lose it, reset it again. The old token then stops working.
   - Anyone who has the token can control the bot, so keep it private. Never commit it to git; the project's `.gitignore` already excludes `.env`.
5. On the same page, leave the three **Privileged Gateway Intents** turned off. The bot doesn't need them.

## 2. Invite the bot to your server

You need the **Manage Server** permission on the server.

Open this link, with your Application ID in place of `APPLICATION_ID`:

```
https://discord.com/oauth2/authorize?client_id=APPLICATION_ID&scope=bot&permissions=281475300740112
```

Choose your server, leave every permission ticked, and click **Authorize**. If you will have trigger channels in several servers, open the link once for each server.

The number at the end of the link grants exactly the permissions below. If you build the link yourself under **OAuth2 > URL Generator**, tick the `bot` scope and these permissions:

| Permission | What the bot uses it for |
|---|---|
| View Channels | Seeing the trigger channels, their categories and the channels it creates |
| Send Messages | Posting the naming prompt, the control panel and each member's writing message in new channels, and telling members in a trigger channel why they got no channel |
| Embed Links | Formatting the naming prompt and the control panel as embeds |
| Connect | Moving members into channels, and allowing or denying Connect when the host locks a channel |
| Manage Channels | Creating, renaming, limiting and deleting channels |
| Manage Roles | Changing who can join when the host locks or unlocks a channel, or hands a locked channel to a guest, and stopping members from changing a new channel's status. Channel settings call this **Manage Permissions**. |
| Move Members | Moving the host into the new channel, and kicking guests |
| Mute Members | Muting and unmuting guests |
| Use Voice Activity | Making everyone use push-to-talk in the channels it creates. Discord only lets the bot deny a permission it holds, so the bot keeps it itself. |
| Set Voice Channel Status | Denying it to everyone else in the channels it creates, so that nobody can change the status under the channel's name. Discord only lets the bot deny a permission it holds. |

Discord creates a role named after the bot that holds these permissions. Don't remove the permissions from that role. The bot doesn't need **Administrator**, so don't give it that.

## 3. Prepare the server

Members join a **trigger channel** to create their own voice channel. You can have one trigger channel or several: for example one per category, or one in each server the bot is in.

### Choose the categories

The bot creates each new channel in the category of the trigger channel its host joined, and gives it the same permissions as that category. Anyone who can see the category can therefore see the new channels. To offer channels with different permissions, such as a public area and a members-only area, put a trigger channel in each of those categories.

If a trigger channel is not in a category, the bot creates its new channels outside any category, with no permission settings of their own.

If a category has its own permission settings, make sure they don't deny the bot any permission in the table above.

Discord also lets the bot copy a permission only if the bot holds that permission itself. Suppose the category gives a role a permission the bot doesn't have, such as Priority Speaker. Creating a channel then fails, and the member is told the bot is missing a permission. To fix it, give the bot's role that permission too, or remove it from the category.

### Create the trigger channels

In each of those categories, create a voice channel called "Create Your Writing Space". Members join it to get their own channel. The bot finds trigger channels by their IDs, not their names, so you can call them something else.

If the co-working bot (with its "Create Your Workspace" channel) or the temporary room bot (with its "Create Your Room" channel) is in the same server, set each bot up with its own trigger channels: don't put a channel's ID in two bots' `TRIGGER_CHANNEL_IDS`, or a member who joins it gets two channels.

- Members need **View Channel** and **Connect** on each trigger channel.
- Leave the user limit off, because several members may join at once. Each member stays only until the bot moves them into their new channel.

### Copy the trigger channels' IDs

1. In Discord, open **User Settings > Advanced** and turn on **Developer Mode**.
2. Right-click each trigger channel and choose **Copy Channel ID**. Together, these IDs make up your `TRIGGER_CHANNEL_IDS`.
3. If you have a channel where members should report bugs in the bot, copy its ID too, for `BUG_REPORT_CHANNEL_ID`.

## 4. Fill in the .env file

The bot reads its settings from a file named `.env` in the folder it is started from. In the bot's folder, copy `.env.example` to `.env` and fill in the values:

| Setting | Required | What it is |
|---|---|---|
| `DISCORD_TOKEN` | Yes | The token from step 1. |
| `TRIGGER_CHANNEL_IDS` | Yes | The trigger channels' IDs from step 3, separated by commas. One ID is fine. |
| `BUG_REPORT_CHANNEL_ID` | No | The ID of the channel for bug reports. Each new channel's text chat then starts with a card saying "In case you find any bugs in the bots, please report it in the #channel channel.", with a link to it. If you have trigger channels in several servers, only the server with this channel gets the message. |
| `DATABASE_PATH` | No | Where the bot keeps its SQLite database file. The default is `bot.db` in the folder the bot is started from. The bot creates the file, but the folder must already exist. |

For example:

```sh
DISCORD_TOKEN=your-bot-token
TRIGGER_CHANNEL_IDS=123456789012345678,234567890123456789
BUG_REPORT_CHANNEL_ID=345678901234567890
DATABASE_PATH=/opt/focusedwriting/bot.db
```

- Keep `.env` private, because it holds the token. On Linux, run `chmod 600 .env`.
- If a setting is also set as an environment variable, the environment variable wins over `.env`.
- Restart the bot after you change `.env`.

## 5. Check the settings

When the bot starts, it checks the settings and stops if one is wrong:

| Message | What to do |
|---|---|
| `DISCORD_TOKEN is not set. Add the bot's token to the .env file.` | Add the token. Check that the file is named `.env` and is in the folder you start the bot from. |
| `TRIGGER_CHANNEL_IDS must list the numeric IDs of the trigger voice channels, separated by commas.` | Paste the channel IDs only: digits, separated by commas, with no quotes. Check also that the setting is named `TRIGGER_CHANNEL_IDS`, with an S. |
| `BUG_REPORT_CHANNEL_ID must be the numeric ID of the channel for bug reports, or empty.` | Paste one channel ID only: digits, with no quotes. Or leave the setting out. |
| `Improper token has been passed.` | The token is wrong, or it was reset. Copy a new one from the **Bot** page. |

Once the bot is connected, it logs one of these for each trigger channel:

- `Watching trigger channel '<name>' in '<server>'`: that trigger channel is set up.
- `Trigger channel <ID> in TRIGGER_CHANNEL_IDS is not a voice channel the bot can see`: the ID is for a channel that is not a voice channel, or that is in a server the bot isn't in, or that the bot can't view. The other trigger channels still work.

If `BUG_REPORT_CHANNEL_ID` is set, it also logs one of these:

- `Pointing members to '<name>' in '<server>' for bug reports`: the bug report channel is set up.
- `Channel <ID> in BUG_REPORT_CHANNEL_ID is not a channel the bot can see`: the ID is wrong, or the bot can't view that channel. New channels get no bug report message until you fix it.

## Fixed settings

These are set in code, in `bot/core/domain/temp_channel.py`, and aren't settings in `.env`:

- The user limits the host can choose, in the naming popup and with Set limit, 2 to 5: `USER_LIMIT_MIN` and `USER_LIMIT_MAX`.
- The starting user limit of 2, which is also the popup's default: `STARTING_USER_LIMIT`.
- The limits of a pomodoro timer, in `bot/core/domain/pomodoro.py`: 1 minute to 12 hours of committed work, work periods of 5 to 120 minutes and breaks of 1 to 60 minutes. A long sprint has the same limits on its length. The popups' choices and defaults (2 hours, 25 minutes and 5 minutes for a pomodoro timer, `DEFAULT_SPRINT_MINUTES` of 2 hours for a long sprint) are in `bot/adapters/driving/discord/ui/coworking.py`.
