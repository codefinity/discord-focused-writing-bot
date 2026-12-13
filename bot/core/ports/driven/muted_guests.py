"""Port for remembering which guests the bot has server-muted, and in which channel.

A server mute stays on a member wherever they go, so the bot has to lift it
once they leave the channel they were muted in. The user chose not to store
muted guests in the database, so implementations may forget them when the bot
restarts (see docs/Architecture.md).
"""

from abc import ABC, abstractmethod


class MutedGuests(ABC):
    @abstractmethod
    async def add(self, member_id: int, channel_id: int) -> None:
        """Remember that the member was muted in the channel."""

    @abstractmethod
    async def channel_of(self, member_id: int) -> int | None:
        """Return the channel the member was muted in, or None if they are not muted by the bot."""

    @abstractmethod
    async def remove(self, member_id: int) -> None:
        """Forget the member's mute. Does nothing if they are not muted by the bot."""
