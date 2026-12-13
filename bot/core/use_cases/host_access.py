"""Checks shared by the host-control use cases."""

from bot.core.domain.errors import (
    CannotTargetHost,
    GuestNotInChannel,
    NotATempChannel,
    NotTheHost,
)
from bot.core.domain.temp_channel import TempChannel
from bot.core.ports.driven.channel_repository import ChannelRepository
from bot.core.ports.driven.voice_platform import VoicePlatform


async def require_host(repository: ChannelRepository, channel_id: int, actor_id: int) -> TempChannel:
    """Return the channel if the actor hosts it, or raise NotATempChannel or NotTheHost."""
    channel = await repository.get_open(channel_id)
    if channel is None:
        raise NotATempChannel
    if channel.host_id != actor_id:
        raise NotTheHost
    return channel


async def require_guest(platform: VoicePlatform, channel: TempChannel, guest_id: int) -> None:
    """Raise CannotTargetHost or GuestNotInChannel unless the member is a guest in the channel."""
    if guest_id == channel.host_id:
        raise CannotTargetHost
    if not await platform.is_member_in_channel(member_id=guest_id, channel_id=channel.channel_id):
        raise GuestNotInChannel
