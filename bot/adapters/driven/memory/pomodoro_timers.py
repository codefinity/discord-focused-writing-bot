"""Remembers each member's pomodoro timer in memory only (driven adapter for the PomodoroTimers port).

The cost: if the bot restarts, it forgets every timer. The times in a timer
already shown stay right, but its buttons no longer work, and the member can
start a new one.
"""

from bot.core.domain.pomodoro import PomodoroTimer
from bot.core.ports.driven.pomodoro_timers import PomodoroTimers


class InMemoryPomodoroTimers(PomodoroTimers):
    def __init__(self) -> None:
        self._timers: dict[int, PomodoroTimer] = {}

    async def get(self, member_id: int) -> PomodoroTimer | None:
        return self._timers.get(member_id)

    async def save(self, timer: PomodoroTimer) -> None:
        self._timers[timer.member_id] = timer

    async def remove(self, member_id: int) -> None:
        self._timers.pop(member_id, None)

    async def list_in_channel(self, channel_id: int) -> list[PomodoroTimer]:
        return [timer for timer in self._timers.values() if timer.channel_id == channel_id]
