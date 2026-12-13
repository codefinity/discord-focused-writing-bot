"""A workaround for a discord.py bug that blocked every channel after the first (discord.py issue #10559).

The client sets max_ratelimit_timeout, so that a long rate limit, such as a
third rename within 10 minutes, raises RateLimited instead of making the bot
wait. With it set, discord.py 2.7.1 also refuses, before sending it, any
request whose rate limit bucket resets later than that timeout, even when the
bucket has requests left. Discord counts channel creation over about a day
(2000 channels), so after creating one channel, the bot refused every other one
until it restarted, telling members to try again many hours later.

The fix proposed in the issue: refuse ahead of time only when the bucket has no
requests left. A real refusal from Discord (a 429) still raises RateLimited.
Remove this module once a discord.py release fixes the issue;
tests/test_rate_limits.py says when.
"""

from discord.http import Ratelimit

_discord_acquire = Ratelimit.acquire


async def _acquire(self: Ratelimit) -> None:
    if self.remaining > 0 and self.expires is not None and not self.is_expired():
        # Hide the far-off reset from discord.py's early check while the bucket
        # has requests left. With requests left, acquire awaits nothing, so no
        # other request can see the bucket before its reset is put back.
        expires, self.expires = self.expires, None
        try:
            await _discord_acquire(self)
        finally:
            self.expires = expires
    else:
        await _discord_acquire(self)


def refuse_early_only_when_exhausted() -> None:
    """Apply the workaround to every rate limit bucket. Calling it again does nothing more."""
    Ratelimit.acquire = _acquire  # type: ignore[method-assign]
