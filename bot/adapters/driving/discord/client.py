"""The Discord client: receives events from Discord and hands them to the core (driving adapter)."""

import asyncio
import logging
from collections.abc import Awaitable
from datetime import datetime

import discord

from bot.adapters.driving.discord.ui.create_channel import (
    NamingPromptView,
    count_down,
    post_bug_report_reminder,
    post_naming_prompt,
)
from bot.adapters.driving.discord.ui.coworking import (
    DELETED_WHILE_AWAY,
    DELETED_WITH_CHANNEL,
    LongSprintButton,
    PomodoroButton,
    PomodoroTimerView,
    ShowTimerButton,
    deleted_embed,
    offer_view,
    phase_change,
    post_coworking_offer,
    redraw_pomodoro,
)
from bot.adapters.driving.discord.ui.host_controls import HostControlsView
from bot.adapters.driving.discord.ui.push_to_talk import PushToTalkHelpView, post_push_to_talk_card
from bot.adapters.driving.discord.rate_limits import refuse_early_only_when_exhausted
from bot.adapters.driving.discord.ui.messages import creation_failure, creation_refusal
from bot.adapters.driving.discord.use_cases import UseCases
from bot.core.domain.errors import DomainError, NotInTriggerChannel, TryAgainLater
from bot.core.domain.pomodoro import AWAY_TIME_LIMIT
from bot.core.domain.temp_channel import NAMING_TIME_LIMIT
from bot.core.ports.driving.commands.create_channel import CreateChannelRequest
from bot.core.ports.driving.commands.housekeeping import ReleaseMuteRequest
from bot.core.ports.driving.queries.coworking import (
    GetPomodoroRequest,
    PomodoroPlan,
    ShouldOfferCoworkingRequest,
)

log = logging.getLogger(__name__)

# The shortest wait discord.py allows before it raises RateLimited instead of
# waiting, for example 10 minutes for a third rename. See voice_platform.py.
# rate_limits.py works around a discord.py bug this setting triggers.
MAX_RATE_LIMIT_WAIT = 30.0


class TempVoiceClient(discord.Client):
    def __init__(
        self, *, trigger_channel_ids: frozenset[int], bug_report_channel_id: int | None = None
    ) -> None:
        intents = discord.Intents.none()
        intents.guilds = True  # channels and categories
        intents.voice_states = True  # who joins and leaves voice channels
        refuse_early_only_when_exhausted()
        super().__init__(intents=intents, max_ratelimit_timeout=MAX_RATE_LIMIT_WAIT)
        self.trigger_channel_ids = trigger_channel_ids
        # Where members are asked to report bugs, in each new channel's text
        # chat. None (not set in .env) leaves the reminder out.
        self.bug_report_channel_id = bug_report_channel_id
        self._use_cases: UseCases | None = None
        # The notice posted in a trigger channel for a member who got no channel
        # there, so it can be removed when they leave. A member is in one voice
        # channel at a time, so they have at most one notice. Notices posted
        # before a restart are not tracked.
        self._notices: dict[int, discord.Message] = {}
        # The timers that delete each new channel unless its host names it in
        # time. asyncio keeps only weak references to tasks, so they are kept
        # here until they finish. A restart loses them, and the channels they
        # were for are kept.
        self._countdowns: set[asyncio.Task[None]] = set()
        # What the bot does for each member's pomodoro timer, by member ID. A
        # restart loses all of it, as it loses the timers.
        # - The task that redraws the copy of their timer they were last shown,
        #   refreshed or added time to, and the click it answered. Each stops
        #   within 15 minutes, when Discord stops letting the bot edit it.
        self._pomodoros: dict[int, asyncio.Task[None]] = {}
        self._pomodoro_clicks: dict[int, discord.Interaction] = {}
        # - The task that tells them in the timer's channel when each work
        #   period and break ends, until the timer ends.
        self._pomodoro_sessions: dict[int, asyncio.Task[None]] = {}
        # - The task that deletes the timer once they have been out of its
        #   channel for AWAY_TIME_LIMIT.
        self._absences: dict[int, asyncio.Task[None]] = {}
        # - Their co-working messages whose start buttons are disabled, by
        #   message ID, to turn back on when the timer ends or is deleted.
        #   After a restart, the member's Show my timer button does it.
        self._disabled_offers: dict[int, dict[int, discord.Message]] = {}

    # The use cases need a VoicePlatform, which needs this client, so main.py
    # sets them after creating the client instead of passing them in.
    @property
    def use_cases(self) -> UseCases:
        if self._use_cases is None:
            raise RuntimeError("main.py must set use_cases before the bot starts")
        return self._use_cases

    @use_cases.setter
    def use_cases(self, use_cases: UseCases) -> None:
        self._use_cases = use_cases

    async def setup_hook(self) -> None:
        # Handle clicks on every control panel, naming prompt, push-to-talk
        # card, co-working message and pomodoro timer, including those
        # posted before a restart.
        self.add_view(HostControlsView())
        self.add_dynamic_items(PomodoroButton, LongSprintButton, ShowTimerButton)
        self.add_view(PomodoroTimerView())
        self.add_view(NamingPromptView())
        self.add_view(PushToTalkHelpView())

    async def on_ready(self) -> None:
        for channel_id in sorted(self.trigger_channel_ids):
            channel = self.get_channel(channel_id)
            if isinstance(channel, discord.VoiceChannel):
                log.info("Watching trigger channel %r in %r", channel.name, channel.guild.name)
            else:
                log.error(
                    "Trigger channel %s in TRIGGER_CHANNEL_IDS is not a voice channel the bot can see",
                    channel_id,
                )
        if self.bug_report_channel_id is not None:
            report_channel = self.get_channel(self.bug_report_channel_id)
            if isinstance(report_channel, discord.abc.GuildChannel):
                log.info(
                    "Pointing members to %r in %r for bug reports",
                    report_channel.name,
                    report_channel.guild.name,
                )
            else:
                log.error(
                    "Channel %s in BUG_REPORT_CHANNEL_ID is not a channel the bot can see",
                    self.bug_report_channel_id,
                )
        # Channels may have emptied or been deleted while the bot was offline.
        await _log_failure("reconcile channels", self.use_cases.reconcile.execute())

    async def on_voice_state_update(
        self,
        member: discord.Member,
        before: discord.VoiceState,
        after: discord.VoiceState,
    ) -> None:
        before_id = before.channel.id if before.channel is not None else None
        after_id = after.channel.id if after.channel is not None else None
        if before_id == after_id:
            return  # Muted, deafened, started a stream...: they did not move.

        if not member.bot:
            if before_id in self.trigger_channel_ids:
                await self._remove_notice(member.id)
            if after_id in self.trigger_channel_ids and isinstance(after.channel, discord.VoiceChannel):
                await self._create_channel(member, after.channel)
        if isinstance(after.channel, discord.VoiceChannel):
            await _log_failure("offer co-working", self._offer_coworking(member, after.channel))
        await _log_failure("check where a pomodoro timer's member is", self._check_presence(member.id, after_id))

        await _log_failure(
            "release a mute",
            self.use_cases.release_mute.execute(
                ReleaseMuteRequest(guild_id=member.guild.id, member_id=member.id, channel_id=after_id)
            ),
        )
        if before_id is not None:
            await _log_failure(
                "close an empty channel", self.use_cases.close_empty_channel.execute(before_id)
            )

    async def on_guild_channel_delete(self, channel: discord.abc.GuildChannel) -> None:
        # Discord sends this for every deleted channel, those the bot deletes included.
        await _log_failure(
            "record a deleted channel", self.use_cases.end_deleted_channel.execute(channel.id)
        )
        await _log_failure(
            "stop the pomodoro timers of a deleted channel", self._stop_channel_pomodoros(channel.id)
        )

    async def _create_channel(self, member: discord.Member, trigger: discord.VoiceChannel) -> None:
        """Create a channel named after a member who joined a trigger channel, and move them in."""
        request = CreateChannelRequest(
            guild_id=member.guild.id,
            member_id=member.id,
            member_name=member.display_name,
            trigger_channel_id=trigger.id,
        )
        try:
            channel_id = await self.use_cases.create_channel.execute(request)
        except NotInTriggerChannel:
            return  # They left before their channel was ready, and it was deleted.
        except DomainError as error:
            if isinstance(error, TryAgainLater):
                log.warning(
                    "Discord refuses to create more channels in %r for %.0f seconds",
                    member.guild.name,
                    error.retry_after,
                )
            await self._post_notice(member, trigger, creation_refusal(error))
            return
        except Exception as error:
            log.exception("Could not create a channel for %s", member)
            await self._post_notice(member, trigger, creation_failure(error))
            return

        # The control panel is posted once the host has named the channel.
        deadline = discord.utils.utcnow() + NAMING_TIME_LIMIT
        prompt: discord.Message | None = None
        channel = self.get_channel(channel_id)
        try:
            if not isinstance(channel, discord.VoiceChannel):
                raise LookupError(f"Voice channel {channel_id} not found")
            await self._post_bug_report_reminder(channel)
            await self._post_push_to_talk_card(channel)
            prompt = await post_naming_prompt(channel, member, deadline)
        except (discord.HTTPException, LookupError):
            log.exception(
                "Could not post the naming prompt in channel %s, which will be deleted "
                "when its naming time runs out",
                channel_id,
            )
        # The countdown runs whether or not the prompt could be posted: a
        # channel whose host has not named it in time is deleted either way.
        self._start_countdown(channel_id, deadline, prompt)

    async def _post_bug_report_reminder(self, channel: discord.VoiceChannel) -> None:
        """Point the channel's members to the bug report channel, if it is in the same server.

        A link to a channel in another server would not work, so the reminder
        is left out there. A failure is only logged, so the naming prompt still
        follows.
        """
        if self.bug_report_channel_id is None:
            return
        report_channel = self.get_channel(self.bug_report_channel_id)
        if not isinstance(report_channel, discord.abc.GuildChannel):
            return  # on_ready has logged it.
        if report_channel.guild.id != channel.guild.id:
            return
        try:
            await post_bug_report_reminder(channel, report_channel.id)
        except discord.HTTPException:
            log.warning("Could not post the bug report reminder in channel %s", channel.id, exc_info=True)

    async def _post_push_to_talk_card(self, channel: discord.VoiceChannel) -> None:
        """Tell the channel's members that it uses push-to-talk, with a button for the setup help.

        A failure is only logged, so the naming prompt still follows.
        """
        try:
            await post_push_to_talk_card(channel)
        except discord.HTTPException:
            log.warning("Could not post the push-to-talk card in channel %s", channel.id, exc_info=True)

    async def _offer_coworking(self, member: discord.Member, channel: discord.VoiceChannel) -> None:
        """Post a co-working message for a member who joined a co-working channel, mentioning them."""
        request = ShouldOfferCoworkingRequest(
            channel_id=channel.id, member_id=member.id, member_is_bot=member.bot, now=discord.utils.utcnow()
        )
        if await self.use_cases.should_offer_coworking.execute(request):
            await post_coworking_offer(channel, member, ping=True)

    # --- Pomodoro timers (feature 10) ------------------------------------------

    def start_redrawing(self, interaction: discord.Interaction, plan: PomodoroPlan) -> None:
        """Redraw the pomodoro timer shown in reply to a click, for as long as Discord allows."""
        self._pomodoro_clicks[interaction.user.id] = interaction
        _keep_one_task(
            self._pomodoros, interaction.user.id, asyncio.create_task(self._redraw_pomodoro(interaction, plan))
        )

    async def _redraw_pomodoro(self, interaction: discord.Interaction, plan: PomodoroPlan) -> None:
        # The redrawing starts here, inside the task, so a timer replaced
        # before its task runs leaves no coroutine unawaited.
        await _log_failure("redraw a pomodoro timer", redraw_pomodoro(interaction, plan))

    def track_offer(self, member_id: int, message: discord.Message) -> None:
        """Remember a member's co-working message whose start buttons are disabled, to turn them back on later."""
        self._disabled_offers.setdefault(member_id, {})[message.id] = message

    def follow_pomodoro(self, member_id: int, plan: PomodoroPlan) -> None:
        """Tell the member in the channel when each work period and break of their new timer ends.

        When the timer ends, the bot turns their start buttons back on.
        """
        _keep_one_task(
            self._pomodoro_sessions, member_id, asyncio.create_task(self._follow_pomodoro(member_id, plan.started_at))
        )

    async def _follow_pomodoro(self, member_id: int, started_at: datetime) -> None:
        await _log_failure("follow a pomodoro timer", self._announce_phase_changes(member_id, started_at))

    async def _announce_phase_changes(self, member_id: int, started_at: datetime) -> None:
        announced = started_at  # the last end of a work period or break announced
        while True:
            # The timer is read again after each wait: the member may have
            # added time to it, or deleted it, meanwhile.
            plan = await self.use_cases.get_pomodoro.execute(GetPomodoroRequest(member_id=member_id))
            if plan is None or plan.started_at != started_at:
                return  # deleted: pomodoro_deleted has done the rest
            change = next((phase.ends_at for phase in plan.phases if phase.ends_at > announced), None)
            if change is None:
                break
            now = discord.utils.utcnow()
            if change > now:
                await asyncio.sleep((change - now).total_seconds())
                continue
            await self._announce(member_id, plan, change)
            announced = change
        await self._reenable_offers(member_id)

    async def _announce(self, member_id: int, plan: PomodoroPlan, at: datetime) -> None:
        """Tell the member, with a ping, in their timer's channel, that a work period or break has ended."""
        channel = self.get_channel(plan.channel_id)
        if not isinstance(channel, discord.VoiceChannel):
            return  # the channel has been deleted
        try:
            await channel.send(
                phase_change(f"<@{member_id}>", plan, at),
                allowed_mentions=discord.AllowedMentions(users=[discord.Object(member_id)]),
            )
        except discord.HTTPException:
            log.warning("Could not tell member %s about their pomodoro timer", member_id, exc_info=True)

    async def _check_presence(self, member_id: int, channel_id: int | None) -> None:
        """Start the countdown to deleting a member's timer when they leave its channel, and stop it when they come back."""
        plan = await self.use_cases.get_pomodoro.execute(GetPomodoroRequest(member_id=member_id))
        if plan is None or not plan.is_running(discord.utils.utcnow()):
            return
        if channel_id == plan.channel_id:
            _cancel(self._absences.pop(member_id, None))
        elif member_id not in self._absences:
            # Moving between other channels does not restart it: they have been away since they left.
            _keep_one_task(self._absences, member_id, asyncio.create_task(self._delete_if_still_away(member_id)))

    async def _delete_if_still_away(self, member_id: int) -> None:
        await _log_failure("delete the pomodoro timer of a member who left", self._wait_then_delete(member_id))

    async def _wait_then_delete(self, member_id: int) -> None:
        await asyncio.sleep(AWAY_TIME_LIMIT.total_seconds())
        # The core checks again that they have not come back.
        if await self.use_cases.delete_abandoned_pomodoro.execute(member_id):
            await self.pomodoro_deleted(member_id, reason=DELETED_WHILE_AWAY)

    async def _stop_channel_pomodoros(self, channel_id: int) -> None:
        """Delete the timers of a voice channel that has been deleted (the user's request), and stop all the bot does for them."""
        for member_id in await self.use_cases.delete_channel_pomodoros.execute(channel_id):
            await self.pomodoro_deleted(member_id, reason=DELETED_WITH_CHANNEL)

    async def pomodoro_deleted(self, member_id: int, *, reason: str | None = None) -> None:
        """Stop all the bot does for a member's deleted timer, and turn their start buttons back on.

        Give the reason when the member did not delete it themselves: the copy
        of their timer the bot is redrawing, if any, then says so. When they
        delete it, the copy they clicked already does.
        """
        redrawing = self._pomodoros.pop(member_id, None)
        click = self._pomodoro_clicks.pop(member_id, None)
        _cancel(redrawing)
        _cancel(self._pomodoro_sessions.pop(member_id, None))
        _cancel(self._absences.pop(member_id, None))
        if reason is not None and redrawing is not None and click is not None:
            try:
                await click.edit_original_response(content=None, embed=deleted_embed(reason), view=None)
            except discord.NotFound:
                pass  # the reply is gone: deleted with its channel's text chat, or dismissed by the member
            except discord.HTTPException:
                log.warning("Could not show member %s that their timer was deleted", member_id, exc_info=True)
        await self._reenable_offers(member_id)

    async def _reenable_offers(self, member_id: int) -> None:
        for message in self._disabled_offers.pop(member_id, {}).values():
            try:
                await message.edit(view=offer_view(member_id, running=False))
            except discord.NotFound:
                pass  # the message, or its channel, is gone
            except discord.HTTPException:
                log.warning("Could not turn the start buttons back on for member %s", member_id, exc_info=True)

    def _start_countdown(
        self, channel_id: int, deadline: datetime, prompt: discord.Message | None
    ) -> None:
        task = asyncio.create_task(self._count_down(channel_id, deadline, prompt))
        self._countdowns.add(task)
        task.add_done_callback(self._countdowns.discard)

    async def _count_down(
        self, channel_id: int, deadline: datetime, prompt: discord.Message | None
    ) -> None:
        """Redraw the prompt's countdown, then delete the channel unless its host has named it."""
        if prompt is not None:
            await _log_failure("redraw a countdown", count_down(prompt, deadline))
        await asyncio.sleep(max(0.0, (deadline - discord.utils.utcnow()).total_seconds()))
        await _log_failure(
            "close an unnamed channel", self.use_cases.close_unnamed_channel.execute(channel_id)
        )

    async def _post_notice(self, member: discord.Member, trigger: discord.VoiceChannel, text: str) -> None:
        """Tell a member why they got no channel, in the trigger channel's text chat.

        Joining a voice channel is not an interaction, so the bot cannot reply
        to them alone. The notice mentions them, and is deleted when they leave.
        """
        try:
            message = await trigger.send(
                f"{member.mention} {text}", allowed_mentions=discord.AllowedMentions(users=[member])
            )
        except discord.HTTPException:
            log.exception("Could not post a notice in %r", trigger.name)
            return

        await self._remove_notice(member.id)  # In case an older one is still there.
        self._notices[member.id] = message
        if member.id not in trigger.voice_states:
            # They left while the notice was being posted.
            await self._remove_notice(member.id)

    async def _remove_notice(self, member_id: int) -> None:
        message = self._notices.pop(member_id, None)
        if message is None:
            return
        try:
            await message.delete()
        except discord.NotFound:
            pass  # Already deleted.
        except discord.HTTPException:
            log.warning("Could not delete the notice %s", message.id, exc_info=True)


def _cancel(task: asyncio.Task[None] | None) -> None:
    """Cancel a task, unless it is the one running this code."""
    if task is not None and task is not asyncio.current_task():
        task.cancel()


def _keep_one_task(tasks: dict[int, asyncio.Task[None]], key: int, task: asyncio.Task[None]) -> None:
    """Keep the task as the one for the key, cancelling the one before, and forget it once it is done.

    asyncio keeps only weak references to tasks, so they must be kept somewhere.
    """
    _cancel(tasks.pop(key, None))
    tasks[key] = task

    def forget(done: asyncio.Task[None]) -> None:
        if tasks.get(key) is done:
            del tasks[key]

    task.add_done_callback(forget)


async def _log_failure(what: str, work: Awaitable[None]) -> None:
    """Run one piece of housekeeping, logging a failure so the next piece still runs."""
    try:
        await work
    except Exception:
        log.exception("Could not %s", what)
