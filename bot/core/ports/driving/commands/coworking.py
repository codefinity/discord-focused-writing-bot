"""Command ports for feature 10: starting each member's own pomodoro timer, adding work to it, and deleting it.

Unlike the host's controls, these answer anyone in the channel, each for their
own timer. A member has one timer at a time (the user's choice). A long sprint
(the user's request) is a timer without pomodoros: one work period, no breaks.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class StartPomodoroRequest:
    member_id: int
    channel_id: int
    """The voice channel whose text chat the member clicked in. They must be in it."""
    started_at: datetime
    committed_minutes: int
    """How long the member commits to work in all, breaks not included."""
    work_minutes: int | None
    """How long each work period lasts. None, with break_minutes None, for a long sprint."""
    break_minutes: int | None
    """How long each break between two work periods lasts. None, with work_minutes None, for a long sprint."""


@dataclass(frozen=True)
class AddPomodoroTimeRequest:
    member_id: int
    minutes: int
    """The work to add."""
    now: datetime


@dataclass(frozen=True)
class DeletePomodoroRequest:
    member_id: int
    now: datetime


class StartPomodoroUseCase(ABC):
    @abstractmethod
    async def execute(self, request: StartPomodoroRequest) -> None:
        """Start the member's pomodoro timer. Ask GetPomodoro for what to show.

        Raises InvalidPomodoro unless the committed work is 1 minute to 12
        hours, and a work period 5 to 120 minutes and a break 1 to 60 minutes,
        or neither for a long sprint.
        Raises PomodoroAlreadyRunning while the member's timer is running: a
        member has one at a time. A finished timer is replaced. Raises
        NotInCoworkingChannel unless the member is in the voice channel: the
        timer belongs to it.
        """


class AddPomodoroTimeUseCase(ABC):
    @abstractmethod
    async def execute(self, request: AddPomodoroTimeRequest) -> None:
        """Add work to the member's running timer. Ask GetPomodoro for what to show.

        Raises NoPomodoroRunning if the member has no timer, or it has
        finished, and InvalidAddedTime unless the work added is at least 1
        minute and the timer then holds at most 12 hours of work.
        """


class DeletePomodoroUseCase(ABC):
    @abstractmethod
    async def execute(self, request: DeletePomodoroRequest) -> None:
        """Delete the member's running timer, so they can start a new one.

        Raises NoPomodoroRunning if the member has no timer, or it has finished.
        """


class DeleteChannelPomodorosUseCase(ABC):
    @abstractmethod
    async def execute(self, channel_id: int) -> list[int]:
        """Delete every timer that belongs to the voice channel, and return their members' IDs.

        Call it when the channel is deleted, however that happens (the user's
        request): nobody can come back to it.
        """


class DeleteAbandonedPomodoroUseCase(ABC):
    @abstractmethod
    async def execute(self, member_id: int) -> bool:
        """Delete the member's timer if they are not in its voice channel, and return whether it did.

        Call it AWAY_TIME_LIMIT after the member left the timer's channel
        (the user's request). Does nothing if they have come back, or have no
        timer.
        """
