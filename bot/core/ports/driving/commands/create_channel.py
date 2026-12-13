"""Command ports for feature 1: creating a channel for a member, then letting them name it or end it."""

from abc import ABC, abstractmethod
from dataclasses import dataclass

from bot.core.ports.driving.commands.host_controls import HostActionRequest


@dataclass(frozen=True)
class CreateChannelRequest:
    guild_id: int
    member_id: int
    member_name: str
    """The member's name in the server. The channel is named after them until they choose a name."""
    trigger_channel_id: int
    """The trigger channel the member joined. The new channel goes into its category."""


@dataclass(frozen=True)
class SetNameAndLimitRequest(HostActionRequest):
    name: str
    user_limit: int
    """How many people can be in the channel, the host included: 2 to 5."""


class CreateChannelUseCase(ABC):
    @abstractmethod
    async def execute(self, request: CreateChannelRequest) -> int:
        """Create a channel named after the member, make them its host, move them in, and return its ID.

        Raises NotInTriggerChannel unless trigger_channel_id is one of the trigger
        channels and the member is in it, and AlreadyHostsChannel if the member
        hosts a channel that still has people in it (a member hosts one channel
        at a time). Raises TryAgainLater, before creating anything, while Discord
        refuses to create more channels in the server. Whatever goes wrong, no
        empty channel is left behind.

        The host then has NAMING_TIME_LIMIT to name the channel with
        SetNameAndLimit; CloseUnnamedChannel deletes it if they have not.
        """


class SetNameAndLimitUseCase(ABC):
    @abstractmethod
    async def execute(self, request: SetNameAndLimitRequest) -> str:
        """Give the channel the name and user limit its host chose, and return the name.

        Once the actor is known to be the host and the name and user limit are
        valid, the channel is no longer deleted when its naming time runs out.
        Raises NotATempChannel or NotTheHost unless the actor hosts the channel,
        InvalidChannelName, and InvalidUserLimit unless the user limit is
        2 to 5. Raises TryAgainLater if Discord refuses the rename (it allows
        two renames every 10 minutes); the user limit is then left as it was.
        """


class CloseChannelUseCase(ABC):
    @abstractmethod
    async def execute(self, request: HostActionRequest) -> None:
        """End the channel: delete it, which disconnects everyone in it, and record its end.

        Raises NotATempChannel or NotTheHost unless the actor hosts the channel.
        """
