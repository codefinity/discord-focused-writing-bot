"""Feature 3: the host renames the channel."""

from bot.core.domain.temp_channel import room_name
from bot.core.ports.driven.channel_repository import ChannelRepository
from bot.core.ports.driven.voice_platform import VoicePlatform
from bot.core.ports.driving.commands.host_controls import RenameChannelRequest, RenameChannelUseCase
from bot.core.use_cases.host_access import require_host


class RenameChannel(RenameChannelUseCase):
    def __init__(self, *, platform: VoicePlatform, repository: ChannelRepository) -> None:
        self._platform = platform
        self._repository = repository

    async def execute(self, request: RenameChannelRequest) -> str:
        channel = await require_host(self._repository, request.channel_id, request.actor_id)
        name = room_name(request.name)
        # Only Discord is updated: the database keeps the name the channel was
        # created with (see Data Ownership in Architecture.md).
        await self._platform.rename_channel(channel.channel_id, name)
        return name
