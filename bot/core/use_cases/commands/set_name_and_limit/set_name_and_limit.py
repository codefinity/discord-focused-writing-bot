"""Feature 1, once the channel exists: its host chooses its name and user limit."""

from bot.core.domain.errors import NotATempChannel
from bot.core.domain.temp_channel import clean_user_limit, room_name
from bot.core.ports.driven.channel_repository import ChannelRepository
from bot.core.ports.driven.unnamed_channels import UnnamedChannels
from bot.core.ports.driven.voice_platform import VoicePlatform
from bot.core.ports.driving.commands.create_channel import (
    SetNameAndLimitRequest,
    SetNameAndLimitUseCase,
)
from bot.core.use_cases.host_access import require_host


class SetNameAndLimit(SetNameAndLimitUseCase):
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

    async def execute(self, request: SetNameAndLimitRequest) -> str:
        channel = await require_host(self._repository, request.channel_id, request.actor_id)
        name = room_name(request.name)
        user_limit = clean_user_limit(request.user_limit)
        state = await self._platform.get_channel_state(channel.channel_id)
        if state is None:
            raise NotATempChannel  # Deleted in Discord, and its end not recorded yet.

        # The host has answered in time, so the channel stays, even if Discord
        # refuses the changes below. Stopping the countdown before them means
        # it cannot run out while they are being made.
        await self._unnamed_channels.remove(channel.channel_id)

        # Only Discord is updated: the database keeps the name the channel was
        # created with (see Data Ownership in Architecture.md).
        # Discord allows two renames every 10 minutes, so keeping the name does
        # not spend one. Renaming first means that if Discord refuses, the user
        # limit has not changed either. The channel was created with the
        # popup's default limit, so keeping it costs no request.
        if name != state.name:
            await self._platform.rename_channel(channel.channel_id, name)
        if user_limit != state.user_limit:
            await self._platform.set_user_limit(channel.channel_id, user_limit)
        return name
