"""Feature 10: whether to post a co-working message for a member who joined a voice channel."""

from bot.core.ports.driven.channel_repository import ChannelRepository
from bot.core.ports.driven.pomodoro_timers import PomodoroTimers
from bot.core.ports.driven.unnamed_channels import UnnamedChannels
from bot.core.ports.driving.queries.coworking import (
    ShouldOfferCoworkingRequest,
    ShouldOfferCoworkingUseCase,
)


class ShouldOfferCoworking(ShouldOfferCoworkingUseCase):
    def __init__(
        self,
        *,
        repository: ChannelRepository,
        unnamed_channels: UnnamedChannels,
        pomodoro_timers: PomodoroTimers,
    ) -> None:
        self._repository = repository
        self._unnamed_channels = unnamed_channels
        self._pomodoro_timers = pomodoro_timers

    async def execute(self, request: ShouldOfferCoworkingRequest) -> bool:
        if request.member_is_bot:
            return False
        channel = await self._repository.get_open(request.channel_id)
        if channel is None:
            return False  # not a channel the bot created, or one that has ended
        timer = await self._pomodoro_timers.get(request.member_id)
        if timer is not None and timer.is_running(request.now):
            return False  # they have one already (the user's choice)
        if request.member_id == channel.host_id:
            # The host gets it once they have named the channel (the user's
            # choice), including when the bot moves them into it at creation.
            return not await self._unnamed_channels.contains(channel.channel_id)
        return True
