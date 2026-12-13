"""Feature 10: add work to a member's running pomodoro timer."""

from bot.core.domain.errors import NoPomodoroRunning
from bot.core.ports.driven.pomodoro_timers import PomodoroTimers
from bot.core.ports.driving.commands.coworking import AddPomodoroTimeRequest, AddPomodoroTimeUseCase


class AddPomodoroTime(AddPomodoroTimeUseCase):
    def __init__(self, *, pomodoro_timers: PomodoroTimers) -> None:
        self._pomodoro_timers = pomodoro_timers

    async def execute(self, request: AddPomodoroTimeRequest) -> None:
        timer = await self._pomodoro_timers.get(request.member_id)
        if timer is None or not timer.is_running(request.now):
            raise NoPomodoroRunning
        await self._pomodoro_timers.save(timer.with_added_time(request.minutes))
