# Architecture to be followed

## Hexagonal Architecture

The core holds the business logic and defines ports (interfaces) for everything it needs from outside. Adapters connect the core to the outside world:

```
Discord -> Driving adapters -> Core -> Driven adapters -> Discord, database
```

The core never imports `discord` or a database driver.

## Driving Adapters

All input comes from Discord, through discord.py. There is no REST API, because nothing outside Discord calls the bot. If something outside Discord ever needs to, add a new driving adapter for it; the core does not change.

Discord adapter (`adapters/driving/discord/`), which calls the core only through driving ports:
- Event handlers:
  - A member joins or leaves a voice channel (`on_voice_state_update`).
  - An admin deletes a channel by hand (`on_guild_channel_delete`).
  - The bot connects (`on_ready`), which runs the reconcile use case.
- UI: Discord embeds, buttons and popups (modals). The UI has its own folder, `adapters/driving/discord/ui/`, with one module per feature, kept apart from the event handlers. It is still part of this adapter: like the event handlers, it calls the core only through driving ports.

Discord only lets a bot open a popup in reply to an interaction, such as a button click. Joining a voice channel is not an interaction. So the bot creates the channel with a temporary name ("📝<host>'s Writing Space"), and posts a button in it that opens the popup for its name and user limit (see Features.md). For the same reason, when the bot creates no channel for a member, it tells them in the trigger channel's text chat, and deletes that message when they leave.

## Core

- `domain/`: the temporary channel entity and the business rules, such as the starting guest limit of 2 and the user limits of 2 to 5 the host can choose, and how a pomodoro timer splits the committed work into work periods and breaks, or keeps it as one work period for a long sprint (`pomodoro.py`).
- `ports/`: the interfaces that the core defines. Every method is async (`async def`), because discord.py runs on asyncio and a blocking call would stall every other event.
  - `driving/`: what the core offers to driving adapters. There is one port per use case, together with its request type, split into commands and queries (see Commands and Queries). The use cases implement these ports.
    - `commands/`: `create_channel.py` (feature 1: creating a channel, then naming it), `host_controls.py` (features 3 to 9 and 11) and `housekeeping.py` (feature 2 and other work the bot does by itself) and `coworking.py` (feature 10: starting a member's pomodoro timer or long sprint, and adding work to it).
    - `queries/`: `host_controls.py` (what the popups and the control panel's lists show) and `coworking.py` (feature 10: whom to offer a pomodoro timer to, and the member's timer).
  - `driven/`: what the core needs from outside. Driven adapters implement these ports.
    - `ChannelRepository`: saves and loads temporary channels, and records a new host when the host hands a channel over.
    - `VoicePlatform`: makes changes in Discord: create, rename and delete channels; set the guest limit; lock and unlock, and let a new host into a locked channel in place of the old one; move, disconnect, server-mute and unmute members. It also reads a channel's current state: its name, guest limit and members, and which of them are bots or server-muted.
    - `MutedGuests`: remembers which guests the bot has server-muted, and in which channel.
    - `UnnamedChannels`: remembers which new channels are still waiting for their host to name them.
    - `PomodoroTimers`: remembers each member's pomodoro timer and the voice channel it belongs to, so that they have one at a time.
- `use_cases/`: one folder per use case, split like the driving ports. `host_access.py` holds the host and guest checks that commands and queries share.
  - `commands/`: one for each feature in Features.md, plus `set_name_and_limit`, `close_channel` (the naming prompt's End Writing button) and `close_unnamed_channel` (feature 1, naming or ending the channel), `start_pomodoro`, `add_pomodoro_time`, `delete_pomodoro`, `delete_abandoned_pomodoro` and `delete_channel_pomodoros` (feature 10), `reconcile` and `release_mute`.
  - `queries/`: `get_hosted_channel`, `list_guests`, `should_offer_coworking` and `get_pomodoro`.
  - `host_access.py` and `empty_channels.py` hold rules that several use cases share: the host and guest checks, and closing a channel nobody is in.

Host-only use cases take the ID of the member who acted, load the channel from the repository, and refuse if that member is not the host. Every member in the channel can see and click the control buttons, so hiding or disabling buttons does not count as a check.

## Commands and Queries

The core uses a light form of CQRS: use cases that change something (commands) are kept apart from use cases that only read (queries). There is no separate read database, no events and no command bus. Discord owns the current state, so a read model would be one more copy to keep in step, and the `UseCases` container given to the Discord client already plays the part of a bus.

- Commands change Discord, the database, the muted guests or the pomodoro timers. They return at most what the caller needs to reply: `CreateChannel` returns the new channel's ID, `SetNameAndLimit` and `RenameChannel` the name they set. `StartPomodoro` and `AddPomodoroTime` return nothing, and the UI then asks `GetPomodoro` what to show.
- Queries never change anything. They return read models (frozen dataclasses defined with their port, such as `HostedChannel` and `Guest`), not domain entities.
  - `GetHostedChannel` returns the channel's current name and guest limit, to fill in the Rename and Set limit popups. The Change name and limit button runs it only to refuse anyone but the host before the popup opens; the naming popup starts with an empty name and a user limit of 2.
  - `ListGuests` returns the guests the host can pick for Kick, Mute, Unmute or Transfer Ownership. For Unmute it applies the same rule as the `UnmuteGuest` command, so the list never offers a guest that a moderator muted. For Transfer Ownership it leaves out bots, which the `TransferOwnership` command refuses.
  - `ShouldOfferCoworking` tells the client whether to post a writing message for a member who just joined a voice channel: yes in an open channel the bot created, but not for bots, nor for the host while the channel is still waiting for its name (it asks `UnnamedChannels`), nor for a member whose pomodoro timer is running (it asks `PomodoroTimers`). The naming popup asks it too, before it posts the host's message.
  - `GetPomodoro` returns the timer of the member who asks, running or finished, split into work periods and breaks, with how much work they can still add. It answers anyone, about their own timer. The Pomodoro and Long Sprint buttons ask it whether the member's timer is still running, to show it again instead of opening their popup, and the Add time button asks it before opening its popup; `StartPomodoro` and `AddPomodoroTime` check again.
- Every query and every host command checks the host. The UI runs a query first, so it can refuse a member before asking them for input; the command checks again when it runs.
- The UI does not read Discord to decide what to show. It asks a query, so the rules behind the lists live in the core and are tested there.

## Driven Adapters

- Discord adapter (`adapters/driven/discord/`): implements `VoicePlatform` with discord.py. It is kept apart from the event handlers in `adapters/driving/discord/`, even though both use discord.py. A channel it creates gets its category's permission overwrites, except that nobody else may set its status (see Features.md, feature 10) and everyone else must use push-to-talk (feature 1a).
- SQLite adapter (`adapters/driven/sqlite/`): implements `ChannelRepository` with aiosqlite, and owns the schema (`dbscript.sql`). It must be replaceable with a Postgres adapter without any change to the core.
- Memory adapter (`adapters/driven/memory/`): implements `MutedGuests`, `UnnamedChannels` and `PomodoroTimers` in memory, so a restart forgets muted guests, the channels waiting for a name and the pomodoro timers (see Data Ownership).

## Composition Root

`main.py` reads `.env`, builds the adapters, passes them to the use cases and starts the bot. It is the only file that knows whether SQLite or Postgres is in use.

## Data Ownership

Discord owns each channel's current state: its name, status (which the bot does not set), guest limit, whether it is locked, and who is in it. The database stores only what Discord does not know:
- the host of each channel: its creator, or the guest they handed it to;
- when each channel started and ended;
- the name and topic the channel was created with. A channel is created with its host's name and no topic, so the topic is always empty;
- the ID of the message that holds the host's control buttons. The column exists but is not filled in yet: the buttons work without it.

Do not copy Discord's current state into the database. A copy goes out of date as soon as someone changes the channel in Discord.

Muted guests are not stored in the database, by the user's choice. The bot remembers them in memory, through the `MutedGuests` port, so that it can lift each mute later.

Nor are the channels waiting for their host to name them. The bot remembers them in memory, through the `UnnamedChannels` port. A restart forgets them, and those channels are then kept.

Nor are the members' pomodoro timers, which follow the same choice. The bot remembers each member's timer in memory, through the `PomodoroTimers` port, so that a member has one at a time and can add work to it. A restart forgets them: the buttons on a timer then say it is lost, and the member can start a new one. The tasks that redraw the timers, tell each member in the channel when a work period or break ends and then turn their Pomodoro and Long Sprint buttons back on, and delete the timer of a member who has been out of its channel for 5 minutes, live in the Discord client, and a restart stops them too; the member's Show my timer button then turns them back on. Like the naming countdown, the client keeps the time and the core decides: `DeleteAbandonedPomodoro` deletes the timer only if the member is still not in its channel.

## Keeping Discord and the Database in Step

The two can disagree. The bot may be offline when a channel empties, an admin may delete a channel by hand, or the bot may stop between creating a channel and saving its row.

- Reconcile: when the bot connects, record the end of open channels that no longer exist in Discord, and delete open channels that are empty and record their end.
- When an admin deletes a channel by hand, record its end. Discord reports every deleted channel, those the bot deletes too, so the same event also runs `DeleteChannelPomodoros`: the channel's pomodoro timers are deleted at once, and the client stops what it does for them.
- A member hosts one channel at a time. If the open channel they host has nobody in it, or no longer exists, it should already have been closed; creating a new channel closes it first, so a stale row never stops them. Handing a channel to a guest follows the same rule: `TransferOwnership` refuses a guest who hosts another channel with people in it, and closes it first if it is empty or gone. The database also enforces the rule, with a unique index on the host of open channels.
- When creating a channel: create it in Discord, save its row, add it to `UnnamedChannels`, then move the host in. If saving fails, delete the Discord channel. If the host has left the trigger channel by then, delete the new channel and record its end. Otherwise it would stay empty for good, because the clean-up only runs when someone leaves.
- Naming countdown: `CreateChannel` adds the new channel to `UnnamedChannels`, before it moves the host in: Discord can report the host's arrival before the move returns, and `ShouldOfferCoworking` must already know the channel is waiting for a name. If creating the channel fails after that, `CreateChannel` takes it off the list again. The Discord client then posts the naming prompt and starts a timer that redraws the prompt's countdown every 5 seconds and, when `NAMING_TIME_LIMIT` (2 minutes) has passed, runs `CloseUnnamedChannel`, which deletes the channel and records its end if it is still waiting. `SetNameAndLimit` takes the channel off the list as soon as the host's answer is valid, before it changes anything in Discord, so the countdown cannot run out while the name is being changed. The timers live in the client only, so a restart cancels them; the list is forgotten too, so nothing is deleted late.
- Mutes: a server mute applies in every voice channel, so the bot lifts it as soon as the guest is in voice outside the channel they were muted in. Discord only lets the bot unmute members who are in voice, so a guest who disconnects is unmuted the next time they join a channel. If the bot restarts in between, it has forgotten the mute, and a moderator has to lift it.

## Folder Layout

```
bot/
  core/
    domain/         # temporary channel entity, business rules, errors
    ports/
      driving/
        commands/   # create_channel.py, host_controls.py, housekeeping.py, coworking.py
        queries/    # host_controls.py, coworking.py
      driven/       # ChannelRepository, VoicePlatform, MutedGuests, UnnamedChannels, PomodoroTimers
    use_cases/      # host_access.py and empty_channels.py, shared by use cases
      commands/     # one folder per command
      queries/      # one folder per query
  adapters/
    driving/
      discord/      # event handlers, and the UseCases the client is given
        ui/         # create_channel.py, host_controls.py, coworking.py, push_to_talk.py, countdown.py, messages.py
    driven/
      discord/      # VoicePlatform implementation
      sqlite/       # ChannelRepository implementation, dbscript.sql
      memory/       # MutedGuests, UnnamedChannels and PomodoroTimers implementations
main.py             # composition root
```

## Database

SQLite. Postgres later, through a new driven adapter.
