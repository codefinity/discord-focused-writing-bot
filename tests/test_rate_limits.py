"""Rate limits: discord.py's early refusals (issue #10559), and Discord's real long
rate limits reaching the member as a time to try again."""

import asyncio
import re
from contextlib import asynccontextmanager
from types import SimpleNamespace

import discord
import pytest
from discord.http import HTTPClient, Ratelimit, Route

from bot.adapters.driven.discord.voice_platform import DiscordVoicePlatform
from bot.adapters.driving.discord import rate_limits
from bot.adapters.driving.discord.client import MAX_RATE_LIMIT_WAIT
from bot.adapters.driving.discord.ui.messages import creation_refusal, explain
from bot.core.domain.errors import AlreadyHostsChannel, TryAgainLater

TRIGGER_ID = 10

# --- discord.py's early refusals (issue #10559) ---------------------------------

# What Discord answers to creating a channel: plenty left, but counted over about
# half a day (the headers reported in discord.py issue #10559).
CHANNEL_CREATED_HEADERS = {
    "content-type": "application/json",
    "X-Ratelimit-Bucket": "create-channel",
    "X-Ratelimit-Limit": "2000",
    "X-Ratelimit-Remaining": "1995",
    "X-Ratelimit-Reset-After": "41103.373",
}


class DiscordThatCreatesChannels:
    """Stands in for Discord's API, answering every request as a created channel."""

    def __init__(self) -> None:
        self.requests = 0

    @asynccontextmanager
    async def request(self, method, url, **kwargs):
        self.requests += 1
        yield SimpleNamespace(
            status=201, reason="Created", headers=CHANNEL_CREATED_HEADERS, text=self._body
        )

    async def _body(self, encoding=None):
        return '{"id": "%d"}' % (600 + self.requests)


def create_channels(count: int) -> DiscordThatCreatesChannels:
    """Create channels through discord.py's own request code, set up as the bot sets it up."""
    discord_api = DiscordThatCreatesChannels()

    async def scenario():
        http = HTTPClient(asyncio.get_running_loop(), max_ratelimit_timeout=MAX_RATE_LIMIT_WAIT)
        # What HTTPClient.static_login sets up when the bot logs in.
        http._HTTPClient__session = discord_api  # type: ignore[attr-defined]
        http._global_over = asyncio.Event()
        http._global_over.set()
        for _ in range(count):
            await http.request(Route("POST", "/guilds/{guild_id}/channels", guild_id=1))

    asyncio.run(scenario())
    return discord_api


@pytest.fixture
def without_workaround(monkeypatch):
    monkeypatch.setattr(Ratelimit, "acquire", rate_limits._discord_acquire)


@pytest.fixture
def with_workaround(monkeypatch):
    monkeypatch.setattr(Ratelimit, "acquire", Ratelimit.acquire)  # restored after the test
    rate_limits.refuse_early_only_when_exhausted()


def test_discord_py_still_refuses_the_second_channel_by_itself(without_workaround):
    # If this fails, a discord.py release has fixed issue #10559: remove
    # bot/adapters/driving/discord/rate_limits.py and this section.
    with pytest.raises(discord.RateLimited):
        create_channels(2)


def test_with_the_workaround_channels_are_created_while_discord_allows_them(with_workaround):
    assert create_channels(5).requests == 5


def run_with_bucket(*, remaining: int, reset_after: float):
    """Acquire a request from a bucket in the given state; return the bucket and any refusal."""

    async def scenario():
        bucket = Ratelimit(MAX_RATE_LIMIT_WAIT)
        bucket.limit, bucket.remaining = 2000, remaining
        bucket.expires = asyncio.get_running_loop().time() + reset_after
        expires = bucket.expires
        try:
            await bucket.acquire()
        except discord.RateLimited as refusal:
            return bucket, expires, refusal
        return bucket, expires, None

    return asyncio.run(scenario())


def test_the_workaround_takes_a_request_and_keeps_the_reset(with_workaround):
    bucket, expires, refusal = run_with_bucket(remaining=1995, reset_after=41103.373)
    assert refusal is None
    assert (bucket.remaining, bucket.outgoing) == (1994, 1)
    assert bucket.expires == expires


def test_an_exhausted_bucket_is_still_refused_at_once(with_workaround):
    # The bot must not wait half a day: it tells the member when to try again.
    _, _, refusal = run_with_bucket(remaining=0, reset_after=41103.373)
    assert refusal is not None and refusal.retry_after > 41000


def test_a_short_wait_is_not_refused(with_workaround):
    _, _, refusal = run_with_bucket(remaining=3, reset_after=5)
    assert refusal is None


# --- Discord's real long rate limits ------------------------------------------


def platform_whose_server_refuses_new_channels(retry_after: float) -> DiscordVoicePlatform:
    """A DiscordVoicePlatform whose server answers channel creation as discord.py does
    once Discord's limit on creating channels is used up."""

    async def create_voice_channel(*args, **kwargs):
        raise discord.RateLimited(retry_after)

    trigger = SimpleNamespace(category=None)
    guild = SimpleNamespace(
        get_channel=lambda channel_id: trigger if channel_id == TRIGGER_ID else None,
        create_voice_channel=create_voice_channel,
        # The new channel's overwrites name @everyone and the bot.
        default_role=discord.Object(id=1, type=discord.Role),
        me=discord.Object(id=99, type=discord.Member),
    )
    return DiscordVoicePlatform(SimpleNamespace(get_guild=lambda guild_id: guild))


def test_creating_a_channel_past_discords_limit_raises_try_again_later():
    platform = platform_whose_server_refuses_new_channels(59669.0)

    with pytest.raises(TryAgainLater) as refusal:
        asyncio.run(
            platform.create_voice_channel(
                guild_id=1, name="Nick's Room", user_limit=5, in_category_of=TRIGGER_ID
            )
        )
    assert refusal.value.retry_after == 59669.0


def unix_time_in(message: str) -> int:
    [timestamp] = re.findall(r"<t:(\d+):R>", message)
    return int(timestamp)


def test_a_member_is_told_when_they_can_get_a_channel_again():
    message = creation_refusal(TryAgainLater(59669.0))

    assert message.startswith("Discord isn't letting me create any more channels in this server")
    expected = discord.utils.utcnow().timestamp() + 59669.0
    assert abs(unix_time_in(message) - expected) <= 2


def test_other_refusals_keep_their_usual_wording():
    refusal = AlreadyHostsChannel(700)
    assert creation_refusal(refusal) == explain(refusal)


def test_a_rate_limited_rename_says_when_to_try_again():
    message = explain(TryAgainLater(600.0))

    assert message.startswith("Discord limits how often this can change. Try again <t:")
    assert abs(unix_time_in(message) - (discord.utils.utcnow().timestamp() + 600)) <= 2
