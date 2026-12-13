"""Feature 10: start a member's own pomodoro timer, one at a time."""

from bot.core.domain.errors import NotInCoworkingChannel, PomodoroAlreadyRunning
from bot.core.domain.pomodoro import PomodoroTimer, clean_pomodoro
from bot.core.ports.driven.pomodoro_timers import PomodoroTimers
from bot.core.ports.driven.voice_platform import VoicePlatform
from bot.core.ports.driving.commands.coworking import StartPomodoroRequest, StartPomodoroUseCase


class StartPomodoro(StartPomodoroUseCase):
    def __init__(self, *, pomodoro_timers: PomodoroTimers, platform: VoicePlatform) -> None:
        self._pomodoro_timers = pomodoro_timers
        self._platform = platform

    async def execute(self, request: StartPomodoroRequest) -> None:
        clean_pomodoro(request.committed_minutes, request.work_minutes, request.break_minutes)
        current = await self._pomodoro_timers.get(request.member_id)
        if current is not None and current.is_running(request.started_at):
            raise PomodoroAlreadyRunning
        if not await self._platform.is_member_in_channel(
            member_id=request.member_id, channel_id=request.channel_id
        ):
            raise NotInCoworkingChannel
        await self._pomodoro_timers.save(
            PomodoroTimer(
                member_id=request.member_id,
                channel_id=request.channel_id,
                started_at=request.started_at,
                committed_minutes=request.committed_minutes,
                work_minutes=request.work_minutes,
                break_minutes=request.break_minutes,
            )
        )
