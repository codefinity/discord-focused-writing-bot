"""Feature 10: each member's own pomodoro timer, and the rules for its settings.

A member commits to an amount of work, split into work periods of the length
they choose, with a break of the length they choose between two work periods.
The last work period is shorter when the work does not divide evenly, and no
break follows it. A long sprint (the user's request) is a timer without
pomodoros: all the committed work is one work period, with no breaks.

A member has one timer at a time (the user's choice). They can add work to it
while it runs, delete it, and start a new one once it has finished or been
deleted. A timer belongs to the voice channel it was started in, and is
deleted when its member has been out of that channel for AWAY_TIME_LIMIT (the
user's request).
"""

import math
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from bot.core.domain.errors import InvalidAddedTime, InvalidPomodoro

# The settings a member can choose (the user's request). The popup offers
# fewer, in round steps; these are the limits the core enforces.
COMMITTED_MINUTES_MIN = 1
COMMITTED_MINUTES_MAX = 12 * 60
WORK_MINUTES_MIN = 5
WORK_MINUTES_MAX = 120
BREAK_MINUTES_MIN = 1
BREAK_MINUTES_MAX = 60
# How long a member can be out of their timer's voice channel before the
# timer is deleted (the user's request).
AWAY_TIME_LIMIT = timedelta(minutes=5)


@dataclass(frozen=True)
class Phase:
    """A work period or a break, numbered from 1 among its kind."""

    is_work: bool
    number: int
    starts_at: datetime
    ends_at: datetime


@dataclass(frozen=True)
class PomodoroTimer:
    """A member's pomodoro timer: where and when it started, and its settings."""

    member_id: int
    channel_id: int
    """The voice channel it was started in. Its member must stay in it, or come back within AWAY_TIME_LIMIT."""
    started_at: datetime
    committed_minutes: int
    """How long the member commits to work in all, breaks not included."""
    work_minutes: int | None
    """How long each work period lasts, or None for a long sprint."""
    break_minutes: int | None
    """How long each break between two work periods lasts, or None for a long sprint."""

    @property
    def is_sprint(self) -> bool:
        """Whether it is a long sprint: one work period of all the committed work, with no breaks."""
        return self.work_minutes is None or self.break_minutes is None

    def phases(self) -> list[Phase]:
        committed = timedelta(minutes=self.committed_minutes)
        if self.work_minutes is None or self.break_minutes is None:
            # A long sprint: one work period, which grows when work is added.
            return pomodoro_phases(self.started_at, committed=committed, work=committed, rest=timedelta(0))
        return pomodoro_phases(
            self.started_at,
            committed=committed,
            work=timedelta(minutes=self.work_minutes),
            rest=timedelta(minutes=self.break_minutes),
        )

    @property
    def ends_at(self) -> datetime:
        return self.phases()[-1].ends_at

    def is_running(self, now: datetime) -> bool:
        """Whether the work is not done yet at a given moment."""
        return now < self.ends_at

    @property
    def most_minutes_to_add(self) -> int:
        """How much work can still be added before the timer holds the most a timer can."""
        return max(COMMITTED_MINUTES_MAX - self.committed_minutes, 0)

    def with_added_time(self, minutes: int) -> "PomodoroTimer":
        """The same timer with more work committed, or raise InvalidAddedTime.

        The work periods and breaks are counted again from the start, so those
        already past stay as they were. The added work makes the last work
        period longer, up to the work duration, and then adds work periods and
        breaks after it. Add it only while the timer runs: once it has
        finished, the new work would start in the past.
        """
        if not 1 <= minutes <= self.most_minutes_to_add:
            raise InvalidAddedTime(self.most_minutes_to_add)
        return replace(self, committed_minutes=self.committed_minutes + minutes)


def clean_pomodoro(committed_minutes: int, work_minutes: int | None, break_minutes: int | None) -> None:
    """Raise InvalidPomodoro unless each setting is within its limits.

    A long sprint has neither a work duration nor a break duration (both
    None), and the same limits on the committed work.
    """
    if not COMMITTED_MINUTES_MIN <= committed_minutes <= COMMITTED_MINUTES_MAX:
        raise InvalidPomodoro
    if work_minutes is None and break_minutes is None:
        return
    if (
        work_minutes is None
        or break_minutes is None
        or not WORK_MINUTES_MIN <= work_minutes <= WORK_MINUTES_MAX
        or not BREAK_MINUTES_MIN <= break_minutes <= BREAK_MINUTES_MAX
    ):
        raise InvalidPomodoro


def pomodoro_phases(
    started_at: datetime, committed: timedelta, work: timedelta, rest: timedelta
) -> list[Phase]:
    """The work periods and breaks, in order, from the start until the committed work is done."""
    work_periods = math.ceil(committed / work)
    phases: list[Phase] = []
    at = started_at
    for number in range(1, work_periods + 1):
        length = min(work, committed - work * (number - 1))
        phases.append(Phase(is_work=True, number=number, starts_at=at, ends_at=at + length))
        at += length
        if number < work_periods:
            phases.append(Phase(is_work=False, number=number, starts_at=at, ends_at=at + rest))
            at += rest
    return phases
