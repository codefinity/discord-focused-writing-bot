"""The push-to-talk card posted in each new channel, and the private setup help behind its button."""

import asyncio
from types import SimpleNamespace

import discord

from bot.adapters.driving.discord.client import TempVoiceClient
from bot.adapters.driving.discord.ui.push_to_talk import HELP_TEXT, PushToTalkHelpView


class NewChannel:
    """Records what the bot posts in the new channel's text chat."""

    def __init__(self, *, fails: bool = False) -> None:
        self.id = 601
        self.posted: list[dict] = []
        self._fails = fails

    async def send(self, **message):
        if self._fails:
            raise discord.HTTPException(SimpleNamespace(status=403, reason="Forbidden"), "Missing Access")
        self.posted.append(message)


class Response:
    """Records the reply to a click."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, bool]] = []

    def is_done(self) -> bool:
        return bool(self.sent)

    async def send_message(self, content: str, *, ephemeral: bool = False) -> None:
        self.sent.append((content, ephemeral))


def post_card(channel: NewChannel) -> None:
    async def scenario():
        client = TempVoiceClient(trigger_channel_ids=frozenset({10}))
        await client._post_push_to_talk_card(channel)

    asyncio.run(scenario())


def test_the_card_says_the_channel_uses_push_to_talk_and_has_the_help_button():
    channel = NewChannel()
    post_card(channel)

    [message] = channel.posted
    assert "push-to-talk" in message["embed"].description
    [button] = message["view"].children
    assert button.label == "How do I set up push-to-talk?"
    assert button.custom_id == "tempvoice:pushtotalk"
    assert button.style is discord.ButtonStyle.danger  # red
    assert message["allowed_mentions"].to_dict()["parse"] == []  # pings nobody


def test_a_failure_to_post_the_card_does_not_stop_the_naming_prompt():
    post_card(NewChannel(fails=True))  # does not raise


def test_the_help_goes_only_to_the_member_who_clicked():
    response = Response()

    async def click():
        [button] = PushToTalkHelpView().children
        await button.callback(SimpleNamespace(response=response))

    asyncio.run(click())

    assert response.sent == [(HELP_TEXT, True)]


def test_the_help_fits_in_one_message():
    assert len(HELP_TEXT) <= 2000  # Discord's limit for a message's text


def test_the_help_recommends_keys_and_combinations_that_type_nothing():
    for advice in (
        "Record Keybind",
        "side button on your mouse",
        "Right Ctrl",
        "Right Option",
        "Pause",
        "Ctrl + Alt",
        "Control + Option",
        "Ctrl + Shift",
    ):
        assert advice in HELP_TEXT
