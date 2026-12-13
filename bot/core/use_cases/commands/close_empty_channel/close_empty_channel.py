"""Feature 2: delete a temporary channel once everyone has left, and record its end."""

from bot.core.ports.driven.channel_repository import ChannelRepository
from bot.core.ports.driven.voice_platform import VoicePlatform
from bot.core.ports.driving.commands.housekeeping import CloseEmptyChannelUseCase
from bot.core.use_cases.empty_channels import close_if_empty


class CloseEmptyChannel(CloseEmptyChannelUseCase):
    def __init__(self, *, platform: VoicePlatform, repository: ChannelRepository) -> None:
        self._platform = platform
        self._repository = repository

    async def execute(self, channel_id: int) -> None:
        if await self._repository.get_open(channel_id) is None:
            return  # Not a channel the bot created, or already ended.
        await close_if_empty(self._platform, self._repository, channel_id)
