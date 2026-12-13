import asyncio
from datetime import UTC, datetime

from bot.adapters.driven.memory.pomodoro_timers import InMemoryPomodoroTimers
from bot.core.domain.pomodoro import PomodoroTimer

START = datetime(2026, 12, 13, 14, 0, tzinfo=UTC)


def timer(member_id: int, committed: int = 120, channel_id: int = 600) -> PomodoroTimer:
    return PomodoroTimer(
        member_id=member_id,
        channel_id=channel_id,
        started_at=START,
        committed_minutes=committed,
        work_minutes=25,
        break_minutes=5,
    )


def test_remembers_one_timer_per_member():
    async def scenario():
        timers = InMemoryPomodoroTimers()
        await timers.save(timer(200))
        await timers.save(timer(200, committed=150))  # replaces the first
        await timers.save(timer(201))
        await timers.save(timer(203))
        await timers.remove(203)
        await timers.remove(204)  # never had one
        return await timers.get(200), await timers.get(201), await timers.get(202), await timers.get(203)

    assert asyncio.run(scenario()) == (timer(200, committed=150), timer(201), None, None)


def test_lists_the_timers_of_a_channel():
    async def scenario():
        timers = InMemoryPomodoroTimers()
        await timers.save(timer(200))
        await timers.save(timer(201))
        await timers.save(timer(202, channel_id=601))
        return await timers.list_in_channel(600), await timers.list_in_channel(602)

    assert asyncio.run(scenario()) == ([timer(200), timer(201)], [])
