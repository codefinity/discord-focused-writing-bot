"""Port for remembering each member's pomodoro timer (feature 10).

A member has one timer at a time, so the bot has to remember it. Like muted
guests, timers are not stored in the database, so implementations may forget
them when the bot restarts; a member whose timer was forgotten can start a new
one (see docs/Architecture.md).
"""

from abc import ABC, abstractmethod

from bot.core.domain.pomodoro import PomodoroTimer


class PomodoroTimers(ABC):
    @abstractmethod
    async def get(self, member_id: int) -> PomodoroTimer | None:
        """Return the member's timer, running or finished, or None if they have none."""

    @abstractmethod
    async def save(self, timer: PomodoroTimer) -> None:
        """Remember the timer, in place of any the member had before."""

    @abstractmethod
    async def remove(self, member_id: int) -> None:
        """Forget the member's timer, if they have one."""

    @abstractmethod
    async def list_in_channel(self, channel_id: int) -> list[PomodoroTimer]:
        """Return the timers that belong to the voice channel, running or finished."""
