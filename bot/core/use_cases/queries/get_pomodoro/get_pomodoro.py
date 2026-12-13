"""Feature 10: a member's own pomodoro timer, as the UI shows it."""

from bot.core.ports.driven.pomodoro_timers import PomodoroTimers
from bot.core.ports.driving.queries.coworking import (
    GetPomodoroRequest,
    GetPomodoroUseCase,
    PomodoroPhase,
    PomodoroPlan,
)


class GetPomodoro(GetPomodoroUseCase):
    def __init__(self, *, pomodoro_timers: PomodoroTimers) -> None:
        self._pomodoro_timers = pomodoro_timers

    async def execute(self, request: GetPomodoroRequest) -> PomodoroPlan | None:
        timer = await self._pomodoro_timers.get(request.member_id)
        if timer is None:
            return None
        return PomodoroPlan(
            channel_id=timer.channel_id,
            started_at=timer.started_at,
            committed_minutes=timer.committed_minutes,
            work_minutes=timer.work_minutes,
            break_minutes=timer.break_minutes,
            phases=tuple(
                PomodoroPhase(
                    is_work=phase.is_work,
                    number=phase.number,
                    starts_at=phase.starts_at,
                    ends_at=phase.ends_at,
                )
                for phase in timer.phases()
            ),
            most_minutes_to_add=timer.most_minutes_to_add,
        )
