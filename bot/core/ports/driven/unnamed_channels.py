"""Port for remembering which new channels are still waiting for their host to name them.

A channel whose host has not chosen its name and topic within NAMING_TIME_LIMIT
is deleted. Like muted guests, these are not stored in the database, so
implementations may forget them when the bot restarts; a channel forgotten
that way is simply kept (see docs/Architecture.md).
"""

from abc import ABC, abstractmethod


class UnnamedChannels(ABC):
    @abstractmethod
    async def add(self, channel_id: int) -> None:
        """Remember that the channel's host has not named it yet."""

    @abstractmethod
    async def remove(self, channel_id: int) -> bool:
        """Forget the channel, and return whether it was still waiting for a name."""

    @abstractmethod
    async def contains(self, channel_id: int) -> bool:
        """Whether the channel is still waiting for its host to name it."""
