"""Feature 10: delete the pomodoro timer of a member who has not come back to its voice channel."""

from bot.core.ports.driven.pomodoro_timers import PomodoroTimers
from bot.core.ports.driven.voice_platform import VoicePlatform
from bot.core.ports.driving.commands.coworking import DeleteAbandonedPomodoroUseCase


class DeleteAbandonedPomodoro(DeleteAbandonedPomodoroUseCase):
    def __init__(self, *, pomodoro_timers: PomodoroTimers, platform: VoicePlatform) -> None:
        self._pomodoro_timers = pomodoro_timers
        self._platform = platform

    async def execute(self, member_id: int) -> bool:
        timer = await self._pomodoro_timers.get(member_id)
        if timer is None:
            return False
        # A channel that no longer exists counts as left: nobody can come back to it.
        if await self._platform.is_member_in_channel(member_id=member_id, channel_id=timer.channel_id):
            return False
        await self._pomodoro_timers.remove(member_id)
        return True
