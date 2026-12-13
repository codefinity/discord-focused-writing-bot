"""Command ports for the work the bot does by itself in response to Discord events or a timer.

Feature 2 (deleting empty channels and recording their end), deleting channels
their host did not name in time, keeping Discord and the database in step, and
lifting mutes once a guest has left.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class ReleaseMuteRequest:
    guild_id: int
    member_id: int
    channel_id: int | None
    """The voice channel the member is in now, or None if they are not in voice."""


class CloseEmptyChannelUseCase(ABC):
    @abstractmethod
    async def execute(self, channel_id: int) -> None:
        """Delete the channel and record its end if it is a temporary channel with nobody in it.

        Call it whenever a member leaves a channel. If the channel no longer
        exists, only its end is recorded.
        """


class CloseUnnamedChannelUseCase(ABC):
    @abstractmethod
    async def execute(self, channel_id: int) -> None:
        """Delete the channel and record its end if its host has not named it yet.

        Call it once NAMING_TIME_LIMIT has passed since CreateChannel created
        the channel. Does nothing if the host has named it, or if it has ended.
        """


class EndDeletedChannelUseCase(ABC):
    @abstractmethod
    async def execute(self, channel_id: int) -> None:
        """Record the end of a temporary channel that has been deleted, for example by an admin."""


class ReconcileUseCase(ABC):
    @abstractmethod
    async def execute(self) -> None:
        """Bring the database in line with Discord after the bot (re)connects.

        Records the end of channels deleted while the bot was offline, and
        deletes channels that emptied in that time.
        """


class ReleaseMuteUseCase(ABC):
    @abstractmethod
    async def execute(self, request: ReleaseMuteRequest) -> None:
        """Lift the bot's server mute on a member who is now outside the channel they were muted in.

        Call it whenever a member's voice channel changes. Discord only lets
        the bot unmute members who are connected to voice, so a member who
        disconnected is unmuted the next time they join a channel.
        """
