"""Feature 1: the host ends their channel with the naming prompt's End Writing button."""

from bot.core.ports.driven.channel_repository import ChannelRepository
from bot.core.ports.driven.voice_platform import VoicePlatform
from bot.core.ports.driving.commands.create_channel import CloseChannelUseCase
from bot.core.ports.driving.commands.host_controls import HostActionRequest
from bot.core.use_cases.host_access import require_host


class CloseChannel(CloseChannelUseCase):
    def __init__(self, *, platform: VoicePlatform, repository: ChannelRepository) -> None:
        self._platform = platform
        self._repository = repository

    async def execute(self, request: HostActionRequest) -> None:
        channel = await require_host(self._repository, request.channel_id, request.actor_id)
        # Deleting the channel disconnects everyone in it. If the host had not
        # named it yet, its countdown finds it ended and does nothing.
        await self._platform.delete_channel(channel.channel_id)
        await self._repository.end(channel.channel_id)
