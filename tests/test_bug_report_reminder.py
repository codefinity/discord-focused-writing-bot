"""The reminder to report bugs, posted in each new channel before the naming prompt."""

import asyncio
from types import SimpleNamespace

import discord

from bot.adapters.driving.discord.client import TempVoiceClient

SERVER_ID = 1
REPORT_CHANNEL_ID = 900


class ReportChannel(discord.abc.GuildChannel):
    """Just enough of a text channel for the client to look up."""

    def __init__(self, server_id: int) -> None:
        self.id = REPORT_CHANNEL_ID
        self.name = "🐞report-bugs"
        self.guild = SimpleNamespace(id=server_id, name="Dialectica")


class NewChannel:
    """Records what the bot posts in the new channel's text chat."""

    def __init__(self, *, fails: bool = False) -> None:
        self.id = 601
        self.guild = SimpleNamespace(id=SERVER_ID)
        self.posted: list[tuple[discord.Embed, discord.AllowedMentions]] = []
        self._fails = fails

    async def send(self, *, embed, allowed_mentions):
        if self._fails:
            raise discord.HTTPException(SimpleNamespace(status=403, reason="Forbidden"), "Missing Access")
        self.posted.append((embed, allowed_mentions))


def post_reminder(new_channel: NewChannel, *, report_channel=None, configured=True) -> None:
    async def scenario():
        client = TempVoiceClient(
            trigger_channel_ids=frozenset({10}),
            bug_report_channel_id=REPORT_CHANNEL_ID if configured else None,
        )
        client.get_channel = lambda channel_id: (
            report_channel if channel_id == REPORT_CHANNEL_ID else None
        )
        await client._post_bug_report_reminder(new_channel)

    asyncio.run(scenario())


def test_links_to_the_bug_report_channel_in_the_same_server_in_a_card():
    new_channel = NewChannel()
    post_reminder(new_channel, report_channel=ReportChannel(SERVER_ID))

    [(card, allowed_mentions)] = new_channel.posted
    assert card.description == (
        "In case you find any bugs in the bots, please report it in the "
        f"<#{REPORT_CHANNEL_ID}> channel."
    )
    assert allowed_mentions.to_dict()["parse"] == []  # pings nobody


def test_leaves_the_reminder_out_in_another_server():
    # A link to a channel in another server would not work there.
    new_channel = NewChannel()
    post_reminder(new_channel, report_channel=ReportChannel(server_id=2))
    assert new_channel.posted == []


def test_leaves_the_reminder_out_when_no_channel_is_set():
    new_channel = NewChannel()
    post_reminder(new_channel, report_channel=ReportChannel(SERVER_ID), configured=False)
    assert new_channel.posted == []


def test_leaves_the_reminder_out_when_the_bot_cannot_see_the_channel():
    new_channel = NewChannel()
    post_reminder(new_channel, report_channel=None)
    assert new_channel.posted == []


def test_a_failure_to_post_it_does_not_stop_the_naming_prompt():
    post_reminder(NewChannel(fails=True), report_channel=ReportChannel(SERVER_ID))  # does not raise
