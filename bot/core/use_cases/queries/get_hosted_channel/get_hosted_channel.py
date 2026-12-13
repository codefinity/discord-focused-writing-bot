"""Features 3 and 4: the channel's current name and user limit, to fill in the host's popups."""

from bot.core.domain.errors import NotATempChannel
from bot.core.domain.temp_channel import without_icon
from bot.core.ports.driven.channel_repository import ChannelRepository
from bot.core.ports.driven.voice_platform import VoicePlatform
from bot.core.ports.driving.queries.host_controls import (
    GetHostedChannelRequest,
    GetHostedChannelUseCase,
    HostedChannel,
)
from bot.core.use_cases.host_access import require_host


class GetHostedChannel(GetHostedChannelUseCase):
    def __init__(self, *, platform: VoicePlatform, repository: ChannelRepository) -> None:
        self._platform = platform
        self._repository = repository

    async def execute(self, request: GetHostedChannelRequest) -> HostedChannel:
        channel = await require_host(self._repository, request.channel_id, request.actor_id)
        # Discord owns the current name and limit; the database only has the
        # name the channel was created with.
        state = await self._platform.get_channel_state(channel.channel_id)
        if state is None:
            raise NotATempChannel  # Deleted, and its end not recorded yet.
        return HostedChannel(
            channel_id=channel.channel_id,
            name=without_icon(state.name),
            user_limit=state.user_limit,
        )
