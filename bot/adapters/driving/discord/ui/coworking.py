"""Discord UI for feature 10: the co-working message, its popups, and each member's own pomodoro timer.

Joining a voice channel is not a click, so the bot cannot answer a member
privately then. It posts a message that mentions them instead, with a
Pomodoro button (the user's choice) and a Long Sprint button (the user's
request), that only they can use. Pomodoro opens a popup for a pomodoro
timer's settings, and Long Sprint one for the length of a sprint without
pomodoros: one work period, no breaks. The timer is a reply only that member
sees (the user's choice). A member has one timer at a time (the user's
choice): once they have started it, both buttons on their message are
disabled, and a Show my timer button shows them their timer again, until the
timer ends, or they delete it, and the bot turns them back on. The
timer's Add time button adds work to it, and its Delete timer button deletes
it. The bot tells the member in the channel's text chat, with a ping, when each
work period and break ends (the user's request), and deletes their timer when
they have been out of the channel for 5 minutes (the user's request).

Discord lets a bot edit such a reply for only 15 minutes after the click that
caused it. The bot redraws the timer every minute until shortly before then,
and then says it has stopped. The timer's Refresh and Add time buttons are new
clicks, which give another 15 minutes. They act on the timer of the member who
clicks, which the core remembers until the bot restarts. The times in the
timer are Discord timestamps, which stay right and count down by themselves
even when the bar has stopped.
"""

import asyncio
import logging
import math
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any, cast

import discord

from bot.adapters.driving.discord.ui.countdown import (
    break_bar,
    countdown_bar,
    hours_and_minutes,
    minutes_label,
    progress_bar,
)
from bot.adapters.driving.discord.ui.host_controls import chosen_number, number_select
from bot.adapters.driving.discord.ui.messages import client_of, refuse, reply, report_failure
from bot.core.domain.errors import (
    DomainError,
    InvalidAddedTime,
    InvalidPomodoro,
    NoPomodoroRunning,
    PomodoroAlreadyRunning,
)
from bot.core.domain.pomodoro import AWAY_TIME_LIMIT
from bot.core.ports.driving.commands.coworking import (
    AddPomodoroTimeRequest,
    DeletePomodoroRequest,
    StartPomodoroRequest,
)
from bot.core.ports.driving.queries.coworking import GetPomodoroRequest, PomodoroPhase, PomodoroPlan

log = logging.getLogger(__name__)

# How long after a click the bot keeps redrawing the timer it showed. Discord
# allows 15 minutes; the last one is kept for the redraw that says it stopped.
REDRAW_WINDOW = timedelta(minutes=14)
# How often the timer is redrawn. Its clock shows minutes, and Discord limits
# how often a bot can edit messages.
REDRAW_STEP = 60  # seconds

# The popup's choices, in minutes. A select can list at most 25 options.
COMMITTED_CHOICES = range(30, 12 * 60 + 1, 30)  # 30 min to 12 h
WORK_CHOICES = (15, 20, 25, 30, 35, 40, 45, 50, 55, 60, 75, 90)
BREAK_CHOICES = (5, 10, 15, 20, 25, 30)
DEFAULT_COMMITTED_MINUTES = 120
DEFAULT_WORK_MINUTES = 25
DEFAULT_BREAK_MINUTES = 5
# The Long Sprint popup offers COMMITTED_CHOICES too.
DEFAULT_SPRINT_MINUTES = 120
# The Add time popup's choices: hours (as many as the timer can still take),
# and minutes in steps of ADDED_MINUTES_STEP. Both are added together.
ADDED_MINUTES_STEP = 5
DEFAULT_ADDED_HOURS = 0
DEFAULT_ADDED_MINUTES = 30

ALREADY_RUNNING = (
    "You already have a timer, and you can have only one at a time. Here it is. "
    "Use **Add time** to work longer."
)

TOMATO = "\N{TOMATO}"
RUNNER = "\N{RUNNER}"
HOT_BEVERAGE = "\N{HOT BEVERAGE}"
PARTY_POPPER = "\N{PARTY POPPER}"
WASTEBASKET = "\N{WASTEBASKET}"
AWAY_MINUTES = int(AWAY_TIME_LIMIT / timedelta(minutes=1))

# Why a member's timer was deleted, as the timer then says.
DELETED_BY_MEMBER = "You deleted it."
DELETED_WHILE_AWAY = f"You were out of its voice channel for {minutes_label(AWAY_MINUTES)}, so I deleted it."
DELETED_WITH_CHANNEL = "Its voice channel was deleted, so I deleted it too."


# --- The message each member gets when they join ------------------------------


def coworking_offer_embed() -> discord.Embed:
    """The card of a member's co-working message (the user's choice).

    A mention in an embed never pings, so the message's content mentions the member.
    """
    return discord.Embed(
        description="Click **Pomodoro** to set up your own pomodoro timer, or **Long Sprint** "
        "to work in one stretch without breaks. Only you will see your timer.",
        colour=discord.Colour.blurple(),
    )


def not_yours(member_id: int) -> str:
    return (
        f"This button is for <@{member_id}>. Use the message that mentions you, "
        "or leave the channel and join it again to get one."
    )


async def post_coworking_offer(channel: discord.VoiceChannel, member: discord.abc.User, *, ping: bool) -> None:
    """Offer a member who joined the channel their own pomodoro timer, in its text chat."""
    await channel.send(
        member.mention,
        embed=coworking_offer_embed(),
        view=offer_view(member.id, running=False),
        allowed_mentions=discord.AllowedMentions(users=[member]) if ping else discord.AllowedMentions.none(),
    )


def offer_view(member_id: int, *, running: bool) -> discord.ui.View:
    """The buttons of a member's co-working message.

    While their timer runs, Pomodoro and Long Sprint are disabled
    (the user's choice), and Show my timer shows it to them again: Discord
    removes a private reply when the member reloads it.
    """
    view = discord.ui.View(timeout=None)
    view.add_item(PomodoroButton(member_id, disabled=running))
    view.add_item(LongSprintButton(member_id, disabled=running))
    if running:
        view.add_item(ShowTimerButton(member_id))
    # The buttons registered in setup_hook handle the clicks, on messages
    # posted before a restart too, so discord.py need not keep this copy.
    view.stop()
    return view


async def mark_offer_running(interaction: discord.Interaction) -> None:
    """Disable the start buttons on the message clicked, for the bot to turn back on when the timer ends or is deleted."""
    message = interaction.message
    if message is None:
        return
    try:
        await message.edit(view=offer_view(interaction.user.id, running=True))
    except discord.HTTPException:
        log.warning("Could not disable the start buttons for member %s", interaction.user.id, exc_info=True)
        return
    client_of(interaction).track_offer(interaction.user.id, message)


class PomodoroButton(
    discord.ui.DynamicItem[discord.ui.Button], template=r"tempvoice:pomodoro:start:(?P<member>[0-9]+)"
):
    """A member's Pomodoro button. Its custom ID holds the member, the only one who can use it.

    It was called Start Co-Working before long sprints, hence its custom ID.
    """

    def __init__(self, member_id: int, *, disabled: bool = False) -> None:
        super().__init__(
            discord.ui.Button(
                label="Pomodoro",
                emoji="\N{MEMO}",
                style=discord.ButtonStyle.success,
                custom_id=f"tempvoice:pomodoro:start:{member_id}",
                disabled=disabled,
            )
        )
        self.member_id = member_id

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction, item: discord.ui.Button, match: Any, /
    ) -> "PomodoroButton":
        return cls(int(match["member"]))

    async def callback(self, interaction: discord.Interaction) -> None:  # type: ignore[override]
        await open_timer_popup(interaction, self.member_id, PomodoroModal)


class LongSprintButton(
    discord.ui.DynamicItem[discord.ui.Button], template=r"tempvoice:pomodoro:sprint:(?P<member>[0-9]+)"
):
    """A member's Long Sprint button (the user's request): a timer without pomodoros. Only they can use it."""

    def __init__(self, member_id: int, *, disabled: bool = False) -> None:
        super().__init__(
            discord.ui.Button(
                label="Long Sprint",
                emoji=RUNNER,
                style=discord.ButtonStyle.success,
                custom_id=f"tempvoice:pomodoro:sprint:{member_id}",
                disabled=disabled,
            )
        )
        self.member_id = member_id

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction, item: discord.ui.Button, match: Any, /
    ) -> "LongSprintButton":
        return cls(int(match["member"]))

    async def callback(self, interaction: discord.Interaction) -> None:  # type: ignore[override]
        await open_timer_popup(interaction, self.member_id, SprintModal)


async def open_timer_popup(
    interaction: discord.Interaction, member_id: int, popup: Callable[[], discord.ui.Modal]
) -> None:
    """Open a start button's popup for the member the button is for, unless their timer is running."""
    try:
        if interaction.user.id != member_id:
            await reply(interaction, not_yours(member_id))
            return
        plan = await pomodoro_of(interaction)
        if plan is not None and plan.is_running(discord.utils.utcnow()):
            # The button should have been disabled: an older message of
            # theirs, or one the bot could not update. Show them their
            # timer, and disable this one too.
            await show_pomodoro(interaction, plan, note=ALREADY_RUNNING)
            await mark_offer_running(interaction)
            return
        await interaction.response.send_modal(popup())
    except Exception as error:
        await report_failure(interaction, error)


class ShowTimerButton(
    discord.ui.DynamicItem[discord.ui.Button], template=r"tempvoice:pomodoro:show:(?P<member>[0-9]+)"
):
    """A member's Show my timer button, on their message while their timer runs. Only they can use it."""

    def __init__(self, member_id: int) -> None:
        super().__init__(
            discord.ui.Button(
                label="Show my timer",
                emoji=TOMATO,
                style=discord.ButtonStyle.secondary,
                custom_id=f"tempvoice:pomodoro:show:{member_id}",
            )
        )
        self.member_id = member_id

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction, item: discord.ui.Button, match: Any, /
    ) -> "ShowTimerButton":
        return cls(int(match["member"]))

    async def callback(self, interaction: discord.Interaction) -> None:  # type: ignore[override]
        try:
            if interaction.user.id != self.member_id:
                await reply(interaction, not_yours(self.member_id))
                return
            plan = await pomodoro_of(interaction)
            if plan is None or not plan.is_running(discord.utils.utcnow()):
                # It has ended, or the bot lost it in a restart and so did not
                # turn the start buttons back on. Do it now.
                await interaction.response.edit_message(view=offer_view(self.member_id, running=False))
                await refuse(interaction, NoPomodoroRunning())
                return
            await show_pomodoro(interaction, plan)
        except Exception as error:
            await report_failure(interaction, error)


# --- The popups ---------------------------------------------------------------


class PomodoroModal(discord.ui.Modal, title="Start a pomodoro timer"):
    """The popup that asks a member for their pomodoro timer's settings."""

    def __init__(self) -> None:
        super().__init__()
        self.committed = number_select(COMMITTED_CHOICES, DEFAULT_COMMITTED_MINUTES, minutes_label)
        self.work = number_select(WORK_CHOICES, DEFAULT_WORK_MINUTES, minutes_label)
        self.rest = number_select(BREAK_CHOICES, DEFAULT_BREAK_MINUTES, minutes_label)
        self.add_item(
            discord.ui.Label(
                text="Time committed for work",
                description="How long you'll work in all, breaks not included.",
                component=self.committed,
            )
        )
        self.add_item(
            discord.ui.Label(
                text="Work duration", description="How long each work period lasts.", component=self.work
            )
        )
        self.add_item(
            discord.ui.Label(
                text="Break duration",
                description="How long each break between two work periods lasts.",
                component=self.rest,
            )
        )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        committed, work, rest = (chosen_number(select) for select in (self.committed, self.work, self.rest))
        if committed is None or work is None or rest is None:
            await refuse(interaction, InvalidPomodoro())
            return
        await start_timer(interaction, committed, work, rest)

    async def on_error(self, interaction: discord.Interaction, error: Exception, /) -> None:
        await report_failure(interaction, error)


class SprintModal(discord.ui.Modal, title="Start a long sprint"):
    """The popup that asks a member how long their long sprint lasts: all of it work, with no breaks."""

    def __init__(self) -> None:
        super().__init__()
        self.committed = number_select(COMMITTED_CHOICES, DEFAULT_SPRINT_MINUTES, minutes_label)
        self.add_item(
            discord.ui.Label(
                text="Sprint length",
                description="How long you'll work, in one stretch without breaks.",
                component=self.committed,
            )
        )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        committed = chosen_number(self.committed)
        if committed is None:
            await refuse(interaction, InvalidPomodoro())
            return
        await start_timer(interaction, committed, None, None)

    async def on_error(self, interaction: discord.Interaction, error: Exception, /) -> None:
        await report_failure(interaction, error)


async def start_timer(
    interaction: discord.Interaction, committed: int, work: int | None, rest: int | None
) -> None:
    """Start the member's timer from a start popup, show it to them, and disable their start buttons.

    The work and break durations are None for a long sprint.
    """
    request = StartPomodoroRequest(
        member_id=interaction.user.id,
        channel_id=cast(int, interaction.channel_id),
        started_at=discord.utils.utcnow(),
        committed_minutes=committed,
        work_minutes=work,
        break_minutes=rest,
    )
    note = None
    try:
        await client_of(interaction).use_cases.start_pomodoro.execute(request)
    except PomodoroAlreadyRunning:
        # They started one from another popup in the meantime.
        note = ALREADY_RUNNING
    except DomainError as error:
        await refuse(interaction, error)
        return
    plan = await existing_pomodoro(interaction)
    await show_pomodoro(interaction, plan, note=note)
    if note is None:
        # Tell them in the channel when each work period and break ends.
        client_of(interaction).follow_pomodoro(interaction.user.id, plan)
    # The popup was opened from a start button on the member's message.
    await mark_offer_running(interaction)


class AddTimeModal(discord.ui.Modal, title="Add time"):
    """The popup that asks a member how much work to add to their running timer, in hours and minutes."""

    def __init__(self, most_minutes: int) -> None:
        super().__init__()
        self.most_minutes = most_minutes
        self.hours = number_select(range(most_minutes // 60 + 1), DEFAULT_ADDED_HOURS, lambda hours: f"{hours} h")
        self.minutes = number_select(
            range(0, 60, ADDED_MINUTES_STEP), DEFAULT_ADDED_MINUTES, lambda minutes: f"{minutes} min"
        )
        self.add_item(
            discord.ui.Label(
                text="Hours to add",
                description=f"You can add up to {minutes_label(most_minutes)} of work.",
                component=self.hours,
            )
        )
        self.add_item(
            discord.ui.Label(
                text="Minutes to add",
                description="Both are added together, such as 1 h and 30 min.",
                component=self.minutes,
            )
        )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        hours, minutes = chosen_number(self.hours), chosen_number(self.minutes)
        if hours is None or minutes is None:
            await refuse(interaction, InvalidAddedTime(self.most_minutes))
            return
        added = hours * 60 + minutes
        request = AddPomodoroTimeRequest(
            member_id=interaction.user.id, minutes=added, now=discord.utils.utcnow()
        )
        try:
            await client_of(interaction).use_cases.add_pomodoro_time.execute(request)
        except DomainError as error:
            await refuse(interaction, error)
            return
        plan = await existing_pomodoro(interaction)
        # The popup was opened from the timer's button, so this edits the timer.
        await interaction.response.edit_message(
            content=f"Added **{minutes_label(added)}** of work.",
            embed=pomodoro_embed(plan, discord.utils.utcnow()),
        )
        client_of(interaction).start_redrawing(interaction, plan)

    async def on_error(self, interaction: discord.Interaction, error: Exception, /) -> None:
        await report_failure(interaction, error)


# --- The timer ----------------------------------------------------------------


async def pomodoro_of(interaction: discord.Interaction) -> PomodoroPlan | None:
    """The timer of the member who clicked, running or finished, or None if they have none."""
    request = GetPomodoroRequest(member_id=interaction.user.id)
    return await client_of(interaction).use_cases.get_pomodoro.execute(request)


async def existing_pomodoro(interaction: discord.Interaction) -> PomodoroPlan:
    """The timer of the member who clicked, which a command has just started or changed."""
    plan = await pomodoro_of(interaction)
    if plan is None:
        raise LookupError(f"Member {interaction.user.id} has no pomodoro timer")
    return plan


async def show_pomodoro(interaction: discord.Interaction, plan: PomodoroPlan, *, note: str | None = None) -> None:
    """Reply with the member's timer, which only they see, and keep redrawing it."""
    view = PomodoroTimerView()
    await interaction.response.send_message(
        note, embed=pomodoro_embed(plan, discord.utils.utcnow()), view=view, ephemeral=True
    )
    # The PomodoroTimerView registered in setup_hook handles the buttons.
    view.stop()
    client_of(interaction).start_redrawing(interaction, plan)


class PomodoroTimerView(discord.ui.View):
    """The timer's buttons. Each acts on the timer of the member who clicks, the only one who sees it."""

    def __init__(self) -> None:
        super().__init__(timeout=None)

    @discord.ui.button(
        label="Refresh",
        emoji="\N{ANTICLOCKWISE DOWNWARDS AND UPWARDS OPEN CIRCLE ARROWS}",
        style=discord.ButtonStyle.secondary,
        custom_id="tempvoice:pomodoro:refresh",
    )
    async def refresh(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        plan = await pomodoro_of(interaction)
        if plan is None:
            await refuse(interaction, NoPomodoroRunning())
            return
        # content=None removes a note, such as the one Add time leaves.
        await interaction.response.edit_message(content=None, embed=pomodoro_embed(plan, discord.utils.utcnow()))
        client_of(interaction).start_redrawing(interaction, plan)

    @discord.ui.button(
        label="Add time",
        emoji="\N{HEAVY PLUS SIGN}",
        style=discord.ButtonStyle.primary,
        custom_id="tempvoice:pomodoro:add",
    )
    async def add_time(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        # Checked here too, so a member is told before they fill in the popup.
        plan = await pomodoro_of(interaction)
        if plan is None or not plan.is_running(discord.utils.utcnow()):
            await refuse(interaction, NoPomodoroRunning())
            return
        if plan.most_minutes_to_add < 1:
            await refuse(interaction, InvalidAddedTime(plan.most_minutes_to_add))
            return
        await interaction.response.send_modal(AddTimeModal(plan.most_minutes_to_add))

    @discord.ui.button(
        label="Delete timer",
        emoji=WASTEBASKET,
        style=discord.ButtonStyle.danger,
        custom_id="tempvoice:pomodoro:delete",
    )
    async def delete(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        request = DeletePomodoroRequest(member_id=interaction.user.id, now=discord.utils.utcnow())
        try:
            await client_of(interaction).use_cases.delete_pomodoro.execute(request)
        except DomainError as error:
            await refuse(interaction, error)
            return
        await interaction.response.edit_message(content=None, embed=deleted_embed(), view=None)
        await client_of(interaction).pomodoro_deleted(interaction.user.id)

    async def on_error(
        self, interaction: discord.Interaction, error: Exception, item: discord.ui.Item[Any], /
    ) -> None:
        await report_failure(interaction, error)


def pomodoro_embed(plan: PomodoroPlan, now: datetime, *, paused: bool = False) -> discord.Embed:
    """A member's timer as it looks at a given moment.

    It shows the work period or break under way, with a bar and the time left
    in hours and minutes, what comes next, the total progress through the
    committed work (not for a long sprint, which shows only the first bar),
    and the session as a whole. The times are Discord
    timestamps, shown in the member's own time zone.
    """
    total = minutes_label(plan.committed_minutes)
    end = _at(plan.ends_at)
    phase = plan.phase_at(now)
    if phase is None:
        done = discord.Embed(
            title="\N{PARTY POPPER} Done!",
            description=f"You did your {total} of work. You finished at {end}.",
            colour=discord.Colour.green(),
        )
        done.add_field(name="Total progress", value=total_progress(plan, now), inline=False)
        return done

    left = max(phase.ends_at - now, timedelta(0))
    share_left = left / (phase.ends_at - phase.starts_at)
    if plan.is_sprint:
        title = f"{RUNNER} Long sprint"
        bar, colour = countdown_bar(share_left)
    elif phase.is_work:
        title = f"{TOMATO} Work {phase.number} of {plan.work_periods}"
        bar, colour = countdown_bar(share_left)
    else:
        title = f"{HOT_BEVERAGE} Break {phase.number} of {plan.work_periods - 1}"
        bar, colour = break_bar(share_left), discord.Colour.blue()

    following = plan.phases[plan.phases.index(phase) + 1 :]
    if not following:
        upcoming = "Next: you're done!"
    elif following[0].is_work:
        upcoming = f"Next: {TOMATO} work {following[0].number} of {plan.work_periods}"
    else:
        upcoming = f"Next: {HOT_BEVERAGE} a {minutes_label(_minutes(following[0]))} break"

    embed = discord.Embed(
        title=title,
        description=f"Until {_at(phase.ends_at)} ({_relative(phase.ends_at)})\n{upcoming}",
        colour=colour,
    )
    embed.add_field(name="Time left", value=f"{bar}  **{hours_and_minutes(left)}**", inline=False)
    if not plan.is_sprint:
        # A sprint's one work period is all its work, so this bar would only
        # mirror the time left: it shows one bar (the user's request).
        embed.add_field(name="Total progress", value=total_progress(plan, now), inline=False)
    if plan.work_minutes is None or plan.break_minutes is None:
        session = f"{total} of work in one long sprint, without breaks."
        pings = "I'll ping you in this channel when it ends."
    else:
        session = (
            f"{total} of work, in work periods of {minutes_label(plan.work_minutes)} with "
            f"{minutes_label(plan.break_minutes)} breaks."
        )
        pings = "I'll ping you in this channel when each work period or break ends."
    embed.add_field(
        name="Your session",
        value=f"{session} You'll be done at {end} ({_relative(plan.ends_at)}).\n"
        f"{pings} If you're out of the voice channel for {minutes_label(AWAY_MINUTES)}, I'll delete the timer.",
        inline=False,
    )
    if paused:
        embed.set_footer(
            text="This bar has stopped moving: Discord lets me update it for only 15 minutes. "
            "Click Refresh to update it again. The times above stay right."
        )
    return embed


def deleted_embed(reason: str = DELETED_BY_MEMBER) -> discord.Embed:
    """What a member's timer shows once it is deleted, and why: one of the DELETED_ texts."""
    return discord.Embed(
        title=f"{WASTEBASKET} Timer deleted",
        description=f"{reason} Click **Pomodoro** or **Long Sprint** to start a new one.",
        colour=discord.Colour.dark_grey(),
    )


def phase_change(member_mention: str, plan: PomodoroPlan, at: datetime) -> str:
    """What the bot tells a member in the channel when a work period or break of their timer ends at a moment.

    The moment is the end of one of the timer's work periods or breaks.
    """
    following = next((phase for phase in plan.phases if phase.starts_at == at), None)
    if following is None:
        return f"{member_mention}, {PARTY_POPPER} you've done your {minutes_label(plan.committed_minutes)} of work. Well done!"
    if following.is_work:
        return (
            f"{member_mention}, {TOMATO} break's over. Work {following.number} of {plan.work_periods} "
            f"starts now, until {_at(following.ends_at)}."
        )
    return (
        f"{member_mention}, {HOT_BEVERAGE} work {following.number} of {plan.work_periods} is done. "
        f"Take a {minutes_label(_minutes(following))} break, until {_at(following.ends_at)}."
    )


def total_progress(plan: PomodoroPlan, now: datetime) -> str:
    """How much of the committed work is done, as a bar that fills up, the time done and a percentage."""
    done = plan.work_done(now)
    share_done = done / plan.committed
    return (
        f"{progress_bar(share_done)}  **{hours_and_minutes(done, round_up=False)} of {minutes_label(plan.committed_minutes)}**"
        f" ({math.floor(share_done * 100)}%)"
    )


def _minutes(phase: PomodoroPhase) -> int:
    """How long a work period or break lasts, in minutes."""
    return round((phase.ends_at - phase.starts_at) / timedelta(minutes=1))


def _at(moment: datetime) -> str:
    return discord.utils.format_dt(moment, "t")


def _relative(moment: datetime) -> str:
    return discord.utils.format_dt(moment, "R")


async def redraw_pomodoro(interaction: discord.Interaction, plan: PomodoroPlan) -> None:
    """Redraw the timer shown in reply to a click every minute, until Discord stops allowing it.

    The redraws fall on whole minutes before the end of each work period or
    break, and on its end. The last one, shortly before the 15 minutes are up,
    says the bar has stopped. Stops early once the work is done, or when the
    reply is gone.
    """
    stop_at = interaction.created_at + REDRAW_WINDOW
    while True:
        now = discord.utils.utcnow()
        phase = plan.phase_at(now)
        if phase is None:
            return
        left = (phase.ends_at - now).total_seconds()
        wait = left - (math.ceil(left / REDRAW_STEP) - 1) * REDRAW_STEP
        paused = now + timedelta(seconds=wait) >= stop_at
        if paused:
            wait = max((stop_at - now).total_seconds(), 0.0)
        await asyncio.sleep(wait)
        try:
            # The view is left out, so the buttons stay as they are.
            await interaction.edit_original_response(
                embed=pomodoro_embed(plan, discord.utils.utcnow(), paused=paused)
            )
        except discord.NotFound:
            return
        except (discord.HTTPException, discord.RateLimited):
            log.warning("Could not redraw the pomodoro timer of member %s", interaction.user.id, exc_info=True)
        if paused:
            return

