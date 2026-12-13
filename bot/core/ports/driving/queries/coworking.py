"""Query ports for feature 10: each member's own pomodoro timer, and whom the bot offers it to.

Unlike the host's controls, these answer anyone in the channel.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timedelta


@dataclass(frozen=True)
class ShouldOfferCoworkingRequest:
    channel_id: int
    """The voice channel the member joined."""
    member_id: int
    member_is_bot: bool
    now: datetime


@dataclass(frozen=True)
class GetPomodoroRequest:
    member_id: int


@dataclass(frozen=True)
class PomodoroPhase:
    """A work period or a break, numbered from 1 among its kind."""

    is_work: bool
    number: int
    starts_at: datetime
    ends_at: datetime


@dataclass(frozen=True)
class PomodoroPlan:
    """A member's pomodoro timer: their settings, and the work periods and breaks they give.

    A long sprint has a single work period, of all the committed work, and no breaks.
    """

    channel_id: int
    """The voice channel it belongs to, where the bot tells the member when each work period and break ends."""
    started_at: datetime
    committed_minutes: int
    work_minutes: int | None
    """None for a long sprint."""
    break_minutes: int | None
    """None for a long sprint."""
    phases: tuple[PomodoroPhase, ...]
    most_minutes_to_add: int
    """How much work the member can still add, so their timer holds at most 12 hours."""

    @property
    def is_sprint(self) -> bool:
        return self.work_minutes is None or self.break_minutes is None

    @property
    def work_periods(self) -> int:
        return sum(phase.is_work for phase in self.phases)

    @property
    def ends_at(self) -> datetime:
        return self.phases[-1].ends_at

    @property
    def committed(self) -> timedelta:
        return timedelta(minutes=self.committed_minutes)

    def is_running(self, now: datetime) -> bool:
        """Whether the work is not done yet at a given moment. Only a running timer takes more work."""
        return now < self.ends_at

    def phase_at(self, now: datetime) -> PomodoroPhase | None:
        """The work period or break under way at a given moment, or None once the work is done."""
        return next((phase for phase in self.phases if phase.ends_at > now), None)

    def work_done(self, now: datetime) -> timedelta:
        """How much of the committed work is done at a given moment. Breaks do not count."""
        return sum(
            (
                min(max(now, phase.starts_at), phase.ends_at) - phase.starts_at
                for phase in self.phases
                if phase.is_work
            ),
            timedelta(0),
        )


class ShouldOfferCoworkingUseCase(ABC):
    @abstractmethod
    async def execute(self, request: ShouldOfferCoworkingRequest) -> bool:
        """Whether to post a co-working message for a member who just joined a voice channel.

        Yes for a person who joins a channel the bot created and that is still
        open. Not for bots, and not for the host while the channel is waiting
        for them to name it (the user's choice): the bot offers it to them as
        soon as they have named it, and when they join after that. Not for a
        member whose pomodoro timer is running either (the user's choice):
        they have one already.
        """


class GetPomodoroUseCase(ABC):
    @abstractmethod
    async def execute(self, request: GetPomodoroRequest) -> PomodoroPlan | None:
        """The member's pomodoro timer, running or finished, split into work periods and breaks.

        None if they have never started one, or the bot has restarted since.
        """
