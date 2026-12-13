"""Feature 7: the host unlocks the channel so members can join again."""

from bot.core.ports.driven.channel_repository import ChannelRepository
from bot.core.ports.driven.voice_platform import VoicePlatform
from bot.core.ports.driving.commands.host_controls import HostActionRequest, UnlockChannelUseCase
from bot.core.use_cases.host_access import require_host


class UnlockChannel(UnlockChannelUseCase):
    def __init__(self, *, platform: VoicePlatform, repository: ChannelRepository) -> None:
        self._platform = platform
        self._repository = repository

    async def execute(self, request: HostActionRequest) -> None:
        channel = await require_host(self._repository, request.channel_id, request.actor_id)
        await self._platform.set_locked(
            channel_id=channel.channel_id, host_id=channel.host_id, locked=False
        )
