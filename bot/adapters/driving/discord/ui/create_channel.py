"""Discord UI for feature 1: the message that asks a new channel's host to name it, and the popup.

The bot creates the channel as soon as a member joins a trigger channel, called
"<member>'s Writing Space". Discord only lets a bot open a popup in reply to a click, so
the bot then posts a message in the new channel with a button that opens it,
and a countdown to when the channel is deleted unless the host names it. The
popup asks for the name and the user limit (2 to 5). Once the host has
submitted it, the message is replaced by the control panel, followed by the
co-working message everyone who joins gets (see coworking.py).
"""

import asyncio
import logging
import math
from datetime import datetime, timedelta
from typing import Any, cast

import discord

from bot.adapters.driving.discord.ui.countdown import countdown_bar
from bot.adapters.driving.discord.ui.coworking import post_coworking_offer
from bot.adapters.driving.discord.ui.host_controls import (
    chosen_number,
    end_channel,
    hosted_channel,
    post_control_panel,
    user_limit_select,
)
from bot.adapters.driving.discord.ui.messages import client_of, refuse, reply, report_failure
from bot.core.domain.errors import DomainError, InvalidUserLimit
from bot.core.domain.temp_channel import (
    NAME_MAX_LENGTH,
    NAMING_TIME_LIMIT,
    ROOM_ICON,
    STARTING_USER_LIMIT,
)
from bot.core.ports.driving.commands.create_channel import SetNameAndLimitRequest
from bot.core.ports.driving.queries.coworking import ShouldOfferCoworkingRequest

log = logging.getLogger(__name__)

# How often the countdown is redrawn. Discord limits how often a bot can edit
# messages, so it cannot be redrawn every second.
COUNTDOWN_STEP = 5  # seconds


async def post_bug_report_reminder(channel: discord.VoiceChannel, bug_report_channel_id: int) -> None:
    """Point the members of a new channel to the channel for bug reports, in a card of its own.

    The mention shows as the channel's name, as a link to it.
    """
    embed = discord.Embed(
        description="In case you find any bugs in the bots, please report it in the "
        f"<#{bug_report_channel_id}> channel.",
        colour=discord.Colour.blurple(),
    )
    await channel.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())


async def post_naming_prompt(
    channel: discord.VoiceChannel, host: discord.abc.User, deadline: datetime
) -> discord.Message:
    """Ask the host, in the new channel's text chat, to choose its name and user limit before the deadline.

    Return the message, so count_down can redraw its countdown.
    """
    view = NamingPromptView()
    message = await channel.send(
        content=host.mention,
        embed=naming_prompt_embed(deadline, discord.utils.utcnow()),
        view=view,
        allowed_mentions=discord.AllowedMentions(users=[host]),
    )
    # The NamingPromptView registered in setup_hook handles clicks on every
    # prompt, including prompts posted before a restart (see post_control_panel).
    view.stop()
    return message


async def count_down(prompt: discord.Message, deadline: datetime) -> None:
    """Redraw the prompt's countdown every COUNTDOWN_STEP seconds until the deadline.

    Stops early once the prompt is deleted, because the host named the
    channel or the channel was deleted. The redraws fall on whole steps before
    the deadline (1:55, 1:50, ...), so the clock shows round numbers.
    """
    while True:
        left = (deadline - discord.utils.utcnow()).total_seconds()
        next_redraw = (math.ceil(left / COUNTDOWN_STEP) - 1) * COUNTDOWN_STEP  # seconds left then
        if next_redraw <= 0:
            return
        await asyncio.sleep(left - next_redraw)
        try:
            # Only the embed changes: the button stays, and the host is not mentioned again.
            await prompt.edit(embed=naming_prompt_embed(deadline, discord.utils.utcnow()))
        except discord.NotFound:
            return
        except (discord.HTTPException, discord.RateLimited):
            log.warning("Could not redraw the countdown in message %s", prompt.id, exc_info=True)


def naming_prompt_embed(deadline: datetime, now: datetime) -> discord.Embed:
    """The prompt as it looks at a given moment: a bar and a clock showing the time left."""
    left = max(deadline - now, timedelta(0))
    bar, colour = countdown_bar(left / NAMING_TIME_LIMIT)
    minutes, seconds = divmod(math.ceil(left.total_seconds()), 60)

    embed = discord.Embed(
        title="Name your channel",
        description="Click **Change name and limit** to choose your channel's name and user limit. "
        f"If you don't, it will be deleted at {discord.utils.format_dt(deadline, 'T')}.",
        colour=colour,
    )
    embed.add_field(name="Time left", value=f"{bar}  **{minutes}:{seconds:02}**", inline=False)
    return embed


class NamingPromptView(discord.ui.View):
    """The buttons under the prompt. Their fixed custom IDs act on the channel the prompt is in."""

    def __init__(self) -> None:
        super().__init__(timeout=None)

    @discord.ui.button(
        label="Change name and limit",
        emoji="\N{MEMO}",
        style=discord.ButtonStyle.primary,
        custom_id="tempvoice:name",
    )
    async def change(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        # Refuse anyone but the host before the popup opens.
        if await hosted_channel(interaction) is not None:
            await interaction.response.send_modal(NameAndLimitModal())

    @discord.ui.button(
        label="End Writing",
        emoji="\N{OCTAGONAL SIGN}",
        style=discord.ButtonStyle.danger,
        custom_id="tempvoice:end",
    )
    async def end(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await end_channel(interaction)

    async def on_error(
        self, interaction: discord.Interaction, error: Exception, item: discord.ui.Item[Any], /
    ) -> None:
        await report_failure(interaction, error)


class NameAndLimitModal(discord.ui.Modal, title="Name your channel"):
    """The popup that asks for the channel's name and user limit.

    The name starts empty and is required. The user limit is a choice from 2
    to 5, with 2 already chosen.
    """

    def __init__(self) -> None:
        super().__init__()
        self.channel_name: discord.ui.TextInput = discord.ui.TextInput(
            min_length=1,
            max_length=NAME_MAX_LENGTH,
        )
        self.user_limit = user_limit_select(chosen=STARTING_USER_LIMIT)
        self.add_item(
            discord.ui.Label(
                text="Channel name",
                description=f"The bot puts {ROOM_ICON} in front of it.",
                component=self.channel_name,
            )
        )
        self.add_item(
            discord.ui.Label(
                text="User limit",
                description="How many people can be in the channel, you included.",
                component=self.user_limit,
            )
        )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        user_limit = chosen_number(self.user_limit)
        if user_limit is None:
            await refuse(interaction, InvalidUserLimit())
            return

        # Renaming and setting the user limit are two requests to Discord, which
        # can take longer than the 3 seconds Discord allows for a reply.
        await interaction.response.defer(ephemeral=True, thinking=True)
        request = SetNameAndLimitRequest(
            channel_id=cast(int, interaction.channel_id),
            actor_id=interaction.user.id,
            name=self.channel_name.value,
            user_limit=user_limit,
        )
        try:
            name = await client_of(interaction).use_cases.set_name_and_limit.execute(request)
        except DomainError as error:
            await refuse(interaction, error)
            return

        # The prompt has done its job: the control panel takes its place.
        if interaction.message is not None:
            try:
                await interaction.message.delete()
            except discord.NotFound:
                pass  # Already deleted, for example from a second popup.
            except discord.HTTPException:
                log.warning("Could not delete the naming prompt %s", interaction.message.id, exc_info=True)

        message = (
            f"Your channel is now called **{discord.utils.escape_markdown(name)}**, "
            f"with room for {request.user_limit} people."
        )
        channel = interaction.client.get_channel(request.channel_id)
        try:
            if not isinstance(channel, discord.VoiceChannel):
                raise LookupError(f"Voice channel {request.channel_id} not found")
            await post_control_panel(channel, interaction.user)
        except (discord.HTTPException, LookupError):
            log.exception("Could not post the control panel in channel %s", request.channel_id)
            message += " I couldn't post your channel's controls, though."
        if isinstance(channel, discord.VoiceChannel):
            # The host gets the co-working message everyone who joins
            # gets, now that they have named the channel, unless they have a
            # pomodoro timer running. They just clicked, so they are not pinged.
            offer = ShouldOfferCoworkingRequest(
                channel_id=channel.id, member_id=interaction.user.id, member_is_bot=False, now=discord.utils.utcnow()
            )
            try:
                if await client_of(interaction).use_cases.should_offer_coworking.execute(offer):
                    await post_coworking_offer(channel, interaction.user, ping=False)
            except discord.HTTPException:
                log.warning("Could not offer co-working to the host of %s", request.channel_id, exc_info=True)
        await reply(interaction, message)

    async def on_error(self, interaction: discord.Interaction, error: Exception, /) -> None:
        await report_failure(interaction, error)
