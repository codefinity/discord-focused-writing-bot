"""Feature 1: delete a channel whose host did not name it within NAMING_TIME_LIMIT."""

from bot.core.ports.driven.channel_repository import ChannelRepository
from bot.core.ports.driven.unnamed_channels import UnnamedChannels
from bot.core.ports.driven.voice_platform import VoicePlatform
from bot.core.ports.driving.commands.housekeeping import CloseUnnamedChannelUseCase


class CloseUnnamedChannel(CloseUnnamedChannelUseCase):
    def __init__(
        self,
        *,
        platform: VoicePlatform,
        repository: ChannelRepository,
        unnamed_channels: UnnamedChannels,
    ) -> None:
        self._platform = platform
        self._repository = repository
        self._unnamed_channels = unnamed_channels

    async def execute(self, channel_id: int) -> None:
        if not await self._unnamed_channels.remove(channel_id):
            return  # The host named it in time.
        if await self._repository.get_open(channel_id) is None:
            return  # It ended already, for example because everyone left.
        # Deleting the channel disconnects everyone in it.
        await self._platform.delete_channel(channel_id)
        await self._repository.end(channel_id)
