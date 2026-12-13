"""Feature 10: a member deletes their running pomodoro timer, so they can start a new one."""

from bot.core.domain.errors import NoPomodoroRunning
from bot.core.ports.driven.pomodoro_timers import PomodoroTimers
from bot.core.ports.driving.commands.coworking import DeletePomodoroRequest, DeletePomodoroUseCase


class DeletePomodoro(DeletePomodoroUseCase):
    def __init__(self, *, pomodoro_timers: PomodoroTimers) -> None:
        self._pomodoro_timers = pomodoro_timers

    async def execute(self, request: DeletePomodoroRequest) -> None:
        timer = await self._pomodoro_timers.get(request.member_id)
        if timer is None or not timer.is_running(request.now):
            raise NoPomodoroRunning
        await self._pomodoro_timers.remove(request.member_id)
