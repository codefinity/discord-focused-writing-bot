# Focused writing bot for Discord

This Discord bot lets members create their own small voice channels for focused writing when they need them. A member joins the "Create Your Writing Space" voice channel, and the bot creates a channel for them, moves them into it and makes them its host. The member then picks the channel's name and user limit (2 to 5 people) in a popup. Everyone who joins can click **Pomodoro** to set up their own pomodoro timer, or **Long Sprint** to work in one stretch without breaks, with a timer only they see. The host controls the channel with a panel of buttons, and the bot deletes the channel when the last person leaves.

It is a copy of the co-working bot (the one behind "Create Your Workspace"), with exactly the same features. Only the names differ: new channels are called "📝<name>'s Writing Space" instead of "💼<name>'s Co-Working Space", and the button that ends a channel before it is named is called **End Writing** instead of **End Co-Working**.

Like the co-working bot, it differs from the temporary room bot (the one behind "Create Your Room") in these ways: the button that ends a channel is only on the naming message, not on the control panel, the popup asks for the user limit instead of a topic, the user limit is always 2 to 5 (Set limit included), everyone who joins gets a **Pomodoro** button for their own pomodoro timer and a **Long Sprint** button for a timer without breaks, the host can hand the channel to a guest with **Transfer Ownership**, and everyone in a channel must use push-to-talk.

## How it works

1. A member joins a **trigger channel**, such as "Create Your Writing Space", one of the voice channels you choose. The bot creates a voice channel called "📝<their name>'s Writing Space" in that trigger channel's category, with the category's permissions and a user limit of 2. It moves the member into the channel and makes them its host.
   Everyone in the channel, the host included, starts out silent: they are heard only while they hold their push-to-talk key. Discord switches them to push-to-talk in that channel.
2. In the new channel's text chat, the bot posts a reminder to report bugs, with a link to your bug report channel if you set one. Next it posts a card saying the channel uses push-to-talk, with a red **How do I set up push-to-talk?** button. Whoever clicks it gets the setup steps in a reply only they can see, with keys, key combinations and mouse buttons that work well for it. Then it posts a message that asks the host to name the channel, with a countdown: the host has **2 minutes**. A bar of coloured squares shrinks and turns from green to yellow to red, next to the time left, redrawn every 5 seconds.
3. The host clicks **Change name and limit**. A popup asks for the channel's name, which is required, and its user limit: 2, 3, 4 or 5 people, the host included, with 2 already chosen. The bot applies them when the host clicks **Submit**. The bot puts 📝 in front of every room's name, including the one the host chooses. The bot then replaces the message with a control panel (see Host controls), and offers the host a pomodoro timer or a long sprint (see Writing timer).
4. Instead, the host can click **End Writing** on that message to delete the channel straight away.
5. If the host hasn't submitted the popup when the 2 minutes are up, the bot deletes the channel, and everyone in it is disconnected.
6. When everyone has left, the bot deletes the channel.

You can have several trigger channels, for example one per category, or one in each server the bot is in. Each one creates channels in its own category.

## Host controls

Everyone in the channel can see the control panel, but only the host can use it. Anyone else who clicks a button gets a refusal that only they can see.

| Button | What it does |
|---|---|
| Rename | Opens a popup with the current name filled in, without the 📝, which the bot adds back. Discord allows only two renames every 10 minutes. After that, the bot tells the host how long to wait. |
| Set limit | Sets how many people can be in the channel: 2, 3, 4 or 5, the host included. The popup starts with the current limit chosen. |
| Lock | Stops anyone new from joining, except the host. People already in the channel can stay. |
| Unlock | Lets anyone who could join before the lock join again. |
| Kick | Disconnects a guest the host chooses. They can rejoin unless the channel is locked. |
| Mute | Server-mutes a guest the host chooses. The mute is lifted when the guest moves to a different voice channel, or the next time they join voice after disconnecting. |
| Unmute | Lifts a mute that the host applied with the panel. Only those guests are listed, so the host can't undo a mute applied by a moderator. |
| Transfer Ownership | Makes a guest the host. The host picks them from a list of the other members in the channel, bots left out. From then on only the new host can use the panel, and the bot says so in the text chat. The old host stays in the channel as a guest, and can create a channel of their own. A locked channel stays locked, but it now lets the new host in instead of the old one. The bot refuses a guest who already hosts another channel that people are in. |

## Writing timer

Each time someone joins a writing channel, the bot posts a message in its text chat that mentions them, with two green buttons, **Pomodoro** and **Long Sprint**. The host doesn't get one until they've named the channel with **Change name and limit**, not even if they leave and rejoin before then; the bot then posts theirs, without a ping, after the control panel. Each message's buttons work only for the person it mentions, and each person gets a timer of their own.

**Pomodoro** opens a popup with three choices:

- **Time committed for work**: how long they'll work in all, breaks not included, from 30 minutes to 12 hours. 2 hours is chosen to start with.
- **Work duration**: how long each work period lasts, from 15 to 90 minutes. 25 minutes is chosen to start with.
- **Break duration**: how long each break between two work periods lasts, from 5 to 30 minutes. 5 minutes is chosen to start with.

When they click **Submit**, the bot replies with a pomodoro timer that only they can see. It shows whether they're working (🍅 Work 2 of 5) or on a break (☕ Break 1 of 4), when that ends, a bar of coloured squares with the time left in hours and minutes, what comes next, and when the whole session ends. The bar is green, then yellow, then red during work, and blue during breaks. A second, purple bar shows the total progress: how much of the committed work is done (2 h 5 min of 4 h, 52%). Breaks don't count toward it. The times are shown in each member's own time zone. The last work period is shorter if the committed time doesn't divide evenly.

**Long Sprint** is for working in one stretch, without pomodoros. Its popup asks only for the **Sprint length**, from 30 minutes to 12 hours (2 hours is chosen to start with). The timer then shows 🏃 Long sprint and the time left with the same green, yellow and red bar. It has no second, purple bar for the total progress, which would only mirror the time left. There are no breaks, so the bot pings the member only when the sprint ends. Everything else works as for a pomodoro timer: **Show my timer**, **Add time** (which makes the sprint longer), **Delete timer**, and the 5-minute rule below.

Each member has one timer at a time, a pomodoro timer or a long sprint. Once they've started it, the **Pomodoro** and **Long Sprint** buttons on their message are disabled, and a grey **Show my timer** button appears next to them, which shows them their timer again. When the timer ends, the bot turns both back on, so they can start a new one. If they leave and rejoin while their timer is running, the bot posts no new message for them. To work longer, they click **Add time** on the timer and choose the hours and minutes to add (30 minutes is chosen to start with). The extra work goes on the end of the session, and a timer holds at most 12 hours of work. To stop, they click the red **Delete timer** button; **Pomodoro** and **Long Sprint** then work again, and they can start a new timer.

The bot also posts a message in the channel's text chat that pings the member when each work period ends and their break starts, when each break ends and work starts again, and when all the work they committed to is done.

A timer belongs to the voice channel it was started in, so a member must be in that channel to start one. If they leave it (disconnect or move to another channel) and don't come back within 5 minutes, the bot deletes their timer. When the channel itself is deleted, for example once everyone has left, the bot deletes all its timers at once. Either way, they can then start a new one.

Discord lets a bot update such a private reply for only 15 minutes, so the bot redraws the timer every minute for 14 minutes and then says the bar has stopped. The member clicks **Refresh** on the timer to bring it up to date and keep it moving for another 14 minutes; **Add time** does the same. The times on it stay right and keep counting down even when the bar has stopped.

## Limitations

- The bot keeps mutes in memory only, so a restart forgets them. A guest who is muted when the bot restarts stays server-muted until a moderator unmutes them.
- Discord limits how many channels a bot can create in each server in about a day, to a few thousand. If a server ever reaches it, members who join a trigger channel are told when they can try again.
- The bot also keeps the 2-minute countdowns in memory. If it restarts during a countdown, it keeps that channel, even if the host never names it.
- A member can host only one channel at a time. If they leave their channel while others stay in it, they can't create a new one until it ends, unless they first hand it to a guest with **Transfer Ownership**. If they join a trigger channel meanwhile, the bot tells them so in its text chat.
- Members with the **Administrator** permission can still edit a channel's status, and talk without push-to-talk, because Discord doesn't let a bot stop them.
- The writing timer is a private reply, so its bar stops after 14 minutes until they click **Refresh**. The notifications about breaks are posted in the channel's text chat, where everyone can see them. Private replies also disappear when Discord is reloaded or restarted; the member then clicks **Show my timer** to see their timer again.
- The bot keeps the timers in memory too. After a restart, the buttons on a timer say it's lost, and **Pomodoro** and **Long Sprint** stay disabled until the member clicks **Show my timer**, which turns them back on.
- The **Pomodoro** and **Long Sprint** buttons work only for the member they mention. Someone who moves to another writing channel while their timer runs gets no message there, and someone who joined while the bot was offline gets none at all; they leave and rejoin the channel to get one.
- Each time someone joins, the bot posts a new writing message in the channel's text chat, even if they've joined before, unless their timer is running.
- The host stays the host even after leaving, unless they handed the channel to a guest first. Nobody else can use the controls or claim them.
- If the bot is offline when a channel empties, it deletes the channel when it starts again.

## What the bot stores

The bot keeps a small SQLite database with one row for each channel it created. Each row holds the channel's ID, the server's ID, the host's user ID (the current host, after a transfer), the name the channel was created with (such as "📝Nikhil's Writing Space"), and when the channel started and ended. Rows are kept after their channel ends. The bot does not store messages, mutes, which guests were in a channel, or who hosted it before a transfer.

## Getting started

1. [Configure](docs/Configure.md): create the bot in Discord, invite it to your server, set up the trigger channels and fill in the `.env` file.
2. [Install](docs/Install.md): install the bot on your own computer and run it there.
3. [Deploy](docs/Deploy.md): run the bot as a service on an Ubuntu 20.04.6 LTS server.

## Development

The project uses [uv](https://docs.astral.sh/uv/) and Python 3.14.

```sh
uv sync          # install Python 3.14 if needed, and the dependencies
uv run pytest    # run the tests (they don't connect to Discord)
uv run main.py   # run the bot (needs a .env file)
```

These documents describe the design:

- [Features](docs/Features.md): what the bot does, and the questions still open.
- [Architecture](docs/Architecture.md): the hexagonal design that the code follows.
- [Technology](docs/Technology.md): the libraries and tools used.
