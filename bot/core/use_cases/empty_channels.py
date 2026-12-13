"""Closing a channel nobody is in, shared by the commands that clean up."""

from bot.core.ports.driven.channel_repository import ChannelRepository
from bot.core.ports.driven.voice_platform import VoicePlatform


async def close_if_empty(
    platform: VoicePlatform, repository: ChannelRepository, channel_id: int
) -> bool:
    """Delete the channel and record its end if nobody is in it. Return whether it was closed.

    A channel that no longer exists in Discord only has its end recorded.
    """
    members = await platform.count_members(channel_id)
    if members:
        return False
    if members == 0:
        await platform.delete_channel(channel_id)
    # members is None when the channel no longer exists: only record the end.
    await repository.end(channel_id)
    return True
