"""Query ports for features 3 to 11: what the host's control panel reads.

Every query here checks that the member asking (the actor) hosts the channel,
and raises NotATempChannel or NotTheHost if not, so the UI can refuse a member
before asking them for input. The commands check again when they run.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum, auto


class GuestAction(Enum):
    """What the host is about to do to the guest they pick from a list."""

    KICK = auto()
    MUTE = auto()
    UNMUTE = auto()
    TRANSFER = auto()


@dataclass(frozen=True)
class GetHostedChannelRequest:
    channel_id: int
    actor_id: int


@dataclass(frozen=True)
class ListGuestsRequest:
    channel_id: int
    actor_id: int
    action: GuestAction


@dataclass(frozen=True)
class HostedChannel:
    """The channel's current settings, to fill in the host's popups."""

    channel_id: int
    name: str  # without the room icon, which the bot adds to every name
    user_limit: int


@dataclass(frozen=True)
class Guest:
    """A guest the host can pick from a list."""

    member_id: int
    display_name: str


class GetHostedChannelUseCase(ABC):
    @abstractmethod
    async def execute(self, request: GetHostedChannelRequest) -> HostedChannel:
        """Return the channel's current name and user limit, if the actor hosts it."""


class ListGuestsUseCase(ABC):
    @abstractmethod
    async def execute(self, request: ListGuestsRequest) -> list[Guest]:
        """Return the guests the host can pick for the action, sorted by name.

        - KICK: every guest in the channel.
        - MUTE: the guests who are not server-muted.
        - UNMUTE: the guests the host muted in this channel, and who are still
          muted. A guest a moderator muted is not listed, because the host
          cannot unmute them.
        - TRANSFER: every guest who is not a bot, because a bot cannot use
          the controls.
        """
