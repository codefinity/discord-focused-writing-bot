"""Feature 10: delete the pomodoro timers of a voice channel that has been deleted."""

from bot.core.ports.driven.pomodoro_timers import PomodoroTimers
from bot.core.ports.driving.commands.coworking import DeleteChannelPomodorosUseCase


class DeleteChannelPomodoros(DeleteChannelPomodorosUseCase):
    def __init__(self, *, pomodoro_timers: PomodoroTimers) -> None:
        self._pomodoro_timers = pomodoro_timers

    async def execute(self, channel_id: int) -> list[int]:
        timers = await self._pomodoro_timers.list_in_channel(channel_id)
        for timer in timers:
            await self._pomodoro_timers.remove(timer.member_id)
        return [timer.member_id for timer in timers]
