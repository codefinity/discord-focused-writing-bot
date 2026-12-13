"""Port for the changes the bot makes in Discord, and what it reads from there.

Any method that changes a channel may raise TryAgainLater when Discord is
limiting how often that change can be made.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class VoiceMember:
    """A member connected to a voice channel."""

    member_id: int
    display_name: str
    server_muted: bool
    is_bot: bool = False


@dataclass(frozen=True)
class VoiceChannelState:
    """A voice channel's current settings, and who is in it."""

    name: str
    user_limit: int
    members: tuple[VoiceMember, ...]


class VoicePlatform(ABC):
    @abstractmethod
    async def create_voice_channel(
        self,
        *,
        guild_id: int,
        name: str,
        user_limit: int,
        in_category_of: int,
    ) -> int:
        """Create a voice channel in the same category as another channel, and return its ID.

        The channel gets the category's permissions, except that nobody but
        the bot can set its status, and its members, the host included, must
        use push-to-talk to be heard.

        Either the channel is created with all its settings, or nothing is left
        behind and an exception is raised. Raises TryAgainLater while Discord
        refuses to create more channels in the server, which can last hours.
        """

    @abstractmethod
    async def delete_channel(self, channel_id: int) -> None:
        """Delete a channel. Does nothing if it no longer exists."""

    @abstractmethod
    async def count_members(self, channel_id: int) -> int | None:
        """Return how many members are in the voice channel, or None if it no longer exists."""

    @abstractmethod
    async def is_member_in_channel(self, *, member_id: int, channel_id: int) -> bool:
        """Return whether the member is connected to the voice channel right now."""

    @abstractmethod
    async def get_channel_state(self, channel_id: int) -> VoiceChannelState | None:
        """Return the voice channel's current settings and members, or None if it no longer exists."""

    @abstractmethod
    async def move_member(self, *, guild_id: int, member_id: int, channel_id: int) -> bool:
        """Move a member into a voice channel.

        Return False if the member is no longer connected to voice, because
        Discord can only move members who are.
        """

    @abstractmethod
    async def rename_channel(self, channel_id: int, name: str) -> None:
        """Rename a channel."""

    @abstractmethod
    async def set_user_limit(self, channel_id: int, user_limit: int) -> None:
        """Set how many members can be in the channel (0 means no limit)."""

    @abstractmethod
    async def set_locked(self, *, channel_id: int, host_id: int, locked: bool) -> None:
        """Lock or unlock a channel.

        While a channel is locked, only the host can join it; members already
        in it stay. Unlocking restores who can join to what it was before.
        """

    @abstractmethod
    async def hand_over_lock(self, *, channel_id: int, old_host_id: int, new_host_id: int) -> None:
        """Let the new host, and no longer the old one, join the channel while it is locked.

        Does nothing if the channel is not locked.
        """

    @abstractmethod
    async def disconnect_member(self, *, guild_id: int, member_id: int) -> None:
        """Disconnect a member from voice. Does nothing if they are not connected."""

    @abstractmethod
    async def set_server_mute(self, *, guild_id: int, member_id: int, muted: bool) -> bool:
        """Server-mute or unmute a member.

        Return False if the member is not connected to voice, because Discord
        only allows this for members who are.
        """
