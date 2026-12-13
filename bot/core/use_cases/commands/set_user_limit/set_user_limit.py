"""Feature 4: the host sets how many members can be in the channel."""

from bot.core.domain.temp_channel import clean_user_limit
from bot.core.ports.driven.channel_repository import ChannelRepository
from bot.core.ports.driven.voice_platform import VoicePlatform
from bot.core.ports.driving.commands.host_controls import SetUserLimitRequest, SetUserLimitUseCase
from bot.core.use_cases.host_access import require_host


class SetUserLimit(SetUserLimitUseCase):
    def __init__(self, *, platform: VoicePlatform, repository: ChannelRepository) -> None:
        self._platform = platform
        self._repository = repository

    async def execute(self, request: SetUserLimitRequest) -> None:
        channel = await require_host(self._repository, request.channel_id, request.actor_id)
        user_limit = clean_user_limit(request.user_limit)
        await self._platform.set_user_limit(channel.channel_id, user_limit)
