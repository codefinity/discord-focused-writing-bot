"""Feature 5: the host kicks a guest out of the channel."""

from bot.core.ports.driven.channel_repository import ChannelRepository
from bot.core.ports.driven.voice_platform import VoicePlatform
from bot.core.ports.driving.commands.host_controls import GuestActionRequest, KickGuestUseCase
from bot.core.use_cases.host_access import require_guest, require_host


class KickGuest(KickGuestUseCase):
    def __init__(self, *, platform: VoicePlatform, repository: ChannelRepository) -> None:
        self._platform = platform
        self._repository = repository

    async def execute(self, request: GuestActionRequest) -> None:
        channel = await require_host(self._repository, request.channel_id, request.actor_id)
        await require_guest(self._platform, channel, request.guest_id)
        await self._platform.disconnect_member(guild_id=channel.guild_id, member_id=request.guest_id)
