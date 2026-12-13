"""Port for storing the temporary channels the bot creates."""

from abc import ABC, abstractmethod

from bot.core.domain.temp_channel import TempChannel


class ChannelRepository(ABC):
    @abstractmethod
    async def add(self, channel: TempChannel) -> None:
        """Save a newly created channel and record that it started now."""

    @abstractmethod
    async def end(self, channel_id: int) -> None:
        """Record that the channel ended now. Does nothing if it has already ended or is unknown."""

    @abstractmethod
    async def set_host(self, channel_id: int, host_id: int) -> None:
        """Make the member the host of the open channel. Does nothing if it has ended or is unknown.

        The member must not host another open channel.
        """

    @abstractmethod
    async def get_open(self, channel_id: int) -> TempChannel | None:
        """Return the channel if the bot created it and it has not ended, otherwise None."""

    @abstractmethod
    async def get_open_hosted_by(self, host_id: int) -> TempChannel | None:
        """Return the channel the member hosts that has not ended, or None.

        A member hosts at most one open channel at a time.
        """

    @abstractmethod
    async def list_open(self) -> list[TempChannel]:
        """Return every channel that has not ended."""
