"""Feature 10: each member's own pomodoro timer or long sprint, one at a time, the work added to it, and whom the bot offers it to."""

import asyncio
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from bot.core.domain.errors import (
    InvalidAddedTime,
    InvalidPomodoro,
    NoPomodoroRunning,
    NotInCoworkingChannel,
    PomodoroAlreadyRunning,
)
from bot.core.ports.driving.commands.coworking import (
    AddPomodoroTimeRequest,
    DeletePomodoroRequest,
    StartPomodoroRequest,
)
from bot.core.ports.driving.queries.coworking import (
    GetPomodoroRequest,
    PomodoroPlan,
    ShouldOfferCoworkingRequest,
)
from bot.core.use_cases.commands.add_pomodoro_time import AddPomodoroTime
from bot.core.use_cases.commands.delete_abandoned_pomodoro import DeleteAbandonedPomodoro
from bot.core.use_cases.commands.delete_channel_pomodoros import DeleteChannelPomodoros
from bot.core.use_cases.commands.delete_pomodoro import DeletePomodoro
from bot.core.use_cases.commands.start_pomodoro import StartPomodoro
from bot.core.use_cases.queries.get_pomodoro import GetPomodoro
from bot.core.use_cases.queries.should_offer_coworking import ShouldOfferCoworking
from tests.fakes import (
    CHANNEL_ID,
    GUEST_ID,
    HOST_ID,
    OTHER_GUEST_ID,
    FakePlatform,
    FakePomodoroTimers,
    open_channel,
)

START = datetime(2026, 12, 13, 14, 0, tzinfo=UTC)
# A long sprint has no work duration and no break duration.
SPRINT = {"work": None, "rest": None}


def at(minutes: float) -> datetime:
    return START + timedelta(minutes=minutes)


def in_channel(*member_ids: int) -> FakePlatform:
    """Discord, with these members in the voice channel CHANNEL_ID."""
    platform = FakePlatform()
    platform.channels[CHANNEL_ID] = {"name": "Chill room", "user_limit": 5, "locked": False}
    for member_id in member_ids:
        platform.voice[member_id] = CHANNEL_ID
    return platform


def start(timers, *, member_id=GUEST_ID, minutes=0, committed=120, work=25, rest=5, platform=None) -> None:
    """The member starts a timer in CHANNEL_ID, the given number of minutes after START. By default they are in it."""
    request = StartPomodoroRequest(
        member_id=member_id,
        channel_id=CHANNEL_ID,
        started_at=at(minutes),
        committed_minutes=committed,
        work_minutes=work,
        break_minutes=rest,
    )
    platform = platform or in_channel(member_id)
    asyncio.run(StartPomodoro(pomodoro_timers=timers, platform=platform).execute(request))


def add(timers, minutes, *, now, member_id=GUEST_ID) -> None:
    """The member adds work to their timer, the given number of minutes (now) after START."""
    request = AddPomodoroTimeRequest(member_id=member_id, minutes=minutes, now=at(now))
    asyncio.run(AddPomodoroTime(pomodoro_timers=timers).execute(request))


def get(timers, member_id=GUEST_ID) -> PomodoroPlan | None:
    return asyncio.run(GetPomodoro(pomodoro_timers=timers).execute(GetPomodoroRequest(member_id=member_id)))


def plan(committed=120, work=25, rest=5) -> PomodoroPlan:
    """The timer a member starts at START with these settings."""
    timers = FakePomodoroTimers()
    start(timers, committed=committed, work=work, rest=rest)
    pomodoro = get(timers)
    assert pomodoro is not None
    return pomodoro


def summary(pomodoro: PomodoroPlan) -> list[tuple[str, int, float, float]]:
    """Each phase as (kind, number, start, end), in minutes from the start."""
    return [
        (
            "work" if phase.is_work else "break",
            phase.number,
            (phase.starts_at - START) / timedelta(minutes=1),
            (phase.ends_at - START) / timedelta(minutes=1),
        )
        for phase in pomodoro.phases
    ]


def test_splits_the_work_into_periods_with_breaks_between_them():
    assert summary(plan(committed=120, work=25, rest=5)) == [
        ("work", 1, 0, 25),
        ("break", 1, 25, 30),
        ("work", 2, 30, 55),
        ("break", 2, 55, 60),
        ("work", 3, 60, 85),
        ("break", 3, 85, 90),
        ("work", 4, 90, 115),
        ("break", 4, 115, 120),
        ("work", 5, 120, 140),  # what is left of the 2 hours: 20 minutes
    ]


def test_the_session_ends_after_the_committed_work_and_the_breaks():
    pomodoro = plan(committed=120, work=25, rest=5)

    assert pomodoro.work_periods == 5
    assert pomodoro.ends_at == at(140)


def test_work_that_divides_evenly_has_no_short_period_and_no_break_at_the_end():
    assert summary(plan(committed=60, work=30, rest=10)) == [
        ("work", 1, 0, 30),
        ("break", 1, 30, 40),
        ("work", 2, 40, 70),
    ]


def test_work_shorter_than_one_period_is_a_single_period():
    assert summary(plan(committed=30, work=45, rest=5)) == [("work", 1, 0, 30)]


@pytest.mark.parametrize(
    ("minutes", "kind", "number"),
    [(0, "work", 1), (24.9, "work", 1), (25, "break", 1), (29, "break", 1), (30, "work", 2), (139, "work", 5)],
)
def test_finds_the_phase_under_way(minutes, kind, number):
    phase = plan().phase_at(at(minutes))

    assert ("work" if phase.is_work else "break", phase.number) == (kind, number)


def test_finds_no_phase_once_the_work_is_done():
    assert plan().phase_at(at(140)) is None


@pytest.mark.parametrize(
    ("minutes", "done"),
    [(-1, 0), (0, 0), (10, 10), (25, 25), (27, 25), (30, 25), (31, 26), (130, 110), (140, 120), (200, 120)],
)
def test_counts_the_work_done_but_not_the_breaks(minutes, done):
    assert plan().work_done(at(minutes)) == timedelta(minutes=done)


# --- Long sprints ---------------------------------------------------------------


def test_a_long_sprint_is_one_work_period_without_breaks():
    sprint = plan(committed=180, **SPRINT)

    assert summary(sprint) == [("work", 1, 0, 180)]
    assert (sprint.is_sprint, sprint.work_periods, sprint.ends_at) == (True, 1, at(180))
    assert sprint.work_done(at(90)) == timedelta(minutes=90)
    assert not plan().is_sprint


@pytest.mark.parametrize("committed", [1, 12 * 60])
def test_accepts_a_sprint_of_1_minute_to_12_hours(committed):
    assert plan(committed, **SPRINT).ends_at == at(committed)


@pytest.mark.parametrize(
    ("committed", "work", "rest"),
    [(0, None, None), (12 * 60 + 1, None, None), (120, None, 5), (120, 25, None)],
)
def test_refuses_a_sprint_outside_the_limits_or_half_a_sprint(committed, work, rest):
    with pytest.raises(InvalidPomodoro):
        plan(committed, work, rest)


def test_adding_work_to_a_sprint_makes_it_longer(pomodoro_timers):
    start(pomodoro_timers, **SPRINT)

    add(pomodoro_timers, 90, now=100)

    assert summary(get(pomodoro_timers)) == [("work", 1, 0, 210)]


@pytest.mark.parametrize(("first", "second"), [({}, SPRINT), (SPRINT, {})], ids=["sprint", "pomodoro"])
def test_refuses_any_second_timer_while_the_first_runs(pomodoro_timers, first, second):
    start(pomodoro_timers, **first)

    with pytest.raises(PomodoroAlreadyRunning):
        start(pomodoro_timers, minutes=60, **second)

    assert get(pomodoro_timers).is_sprint == (first == SPRINT)


def test_runs_until_the_work_is_done():
    assert plan().is_running(at(139.9))
    assert not plan().is_running(at(140))


@pytest.mark.parametrize(
    ("committed", "work", "rest"),
    [(1, 25, 5), (12 * 60, 25, 5), (120, 5, 5), (120, 120, 5), (120, 25, 1), (120, 25, 60)],
)
def test_accepts_settings_within_the_limits(committed, work, rest):
    assert plan(committed, work, rest).phases


@pytest.mark.parametrize(
    ("committed", "work", "rest"),
    [(0, 25, 5), (12 * 60 + 1, 25, 5), (120, 4, 5), (120, 121, 5), (120, 25, 0), (120, 25, 61)],
)
def test_refuses_settings_outside_the_limits(committed, work, rest):
    with pytest.raises(InvalidPomodoro):
        plan(committed, work, rest)


def test_keeps_no_timer_with_settings_outside_the_limits(pomodoro_timers):
    with pytest.raises(InvalidPomodoro):
        start(pomodoro_timers, committed=0)

    assert get(pomodoro_timers) is None


# --- One timer per member ------------------------------------------------------


def test_a_member_has_no_timer_until_they_start_one(pomodoro_timers):
    assert get(pomodoro_timers) is None


def test_refuses_a_second_timer_while_the_first_runs(pomodoro_timers):
    start(pomodoro_timers)

    with pytest.raises(PomodoroAlreadyRunning):
        start(pomodoro_timers, minutes=139, committed=30, work=15, rest=5)

    assert (get(pomodoro_timers).started_at, get(pomodoro_timers).committed_minutes) == (START, 120)


def test_a_finished_timer_makes_way_for_a_new_one(pomodoro_timers):
    start(pomodoro_timers)
    start(pomodoro_timers, minutes=140, committed=60)

    assert (get(pomodoro_timers).started_at, get(pomodoro_timers).committed_minutes) == (at(140), 60)


def test_each_member_has_a_timer_of_their_own(pomodoro_timers):
    start(pomodoro_timers)
    start(pomodoro_timers, member_id=OTHER_GUEST_ID, minutes=1, committed=60)
    add(pomodoro_timers, 30, now=2)

    assert get(pomodoro_timers).committed_minutes == 150
    assert get(pomodoro_timers, OTHER_GUEST_ID).committed_minutes == 60


def test_a_timer_belongs_to_the_channel_it_was_started_in(pomodoro_timers):
    start(pomodoro_timers)

    assert get(pomodoro_timers).channel_id == CHANNEL_ID


def test_refuses_a_timer_to_a_member_who_is_not_in_the_channel(pomodoro_timers):
    # For example a member who reads the channel's text chat after leaving it.
    with pytest.raises(NotInCoworkingChannel):
        start(pomodoro_timers, platform=in_channel(OTHER_GUEST_ID))

    assert get(pomodoro_timers) is None


# --- Deleting a timer -----------------------------------------------------------


def delete(timers, *, now, member_id=GUEST_ID) -> None:
    request = DeletePomodoroRequest(member_id=member_id, now=at(now))
    asyncio.run(DeletePomodoro(pomodoro_timers=timers).execute(request))


def test_a_member_deletes_their_timer_and_can_start_a_new_one(pomodoro_timers):
    start(pomodoro_timers)

    delete(pomodoro_timers, now=10)
    assert get(pomodoro_timers) is None

    start(pomodoro_timers, minutes=11, committed=60)
    assert (get(pomodoro_timers).started_at, get(pomodoro_timers).committed_minutes) == (at(11), 60)


def test_deleting_leaves_other_members_timers_alone(pomodoro_timers):
    start(pomodoro_timers)
    start(pomodoro_timers, member_id=OTHER_GUEST_ID)

    delete(pomodoro_timers, now=10)

    assert get(pomodoro_timers, OTHER_GUEST_ID) is not None


@pytest.mark.parametrize("has_timer", [False, True])
def test_refuses_to_delete_without_a_running_timer(pomodoro_timers, has_timer):
    if has_timer:
        start(pomodoro_timers)  # and it has finished by minute 140

    with pytest.raises(NoPomodoroRunning):
        delete(pomodoro_timers, now=140)


def delete_if_away(timers, platform, member_id=GUEST_ID) -> bool:
    return asyncio.run(DeleteAbandonedPomodoro(pomodoro_timers=timers, platform=platform).execute(member_id))


def test_deletes_the_timer_of_a_member_who_is_still_away(pomodoro_timers):
    start(pomodoro_timers)

    assert delete_if_away(pomodoro_timers, in_channel(OTHER_GUEST_ID))
    assert get(pomodoro_timers) is None


def test_keeps_the_timer_of_a_member_who_came_back(pomodoro_timers):
    start(pomodoro_timers)

    assert not delete_if_away(pomodoro_timers, in_channel(GUEST_ID))
    assert get(pomodoro_timers) is not None


def test_deletes_the_timer_of_a_channel_that_is_gone(pomodoro_timers):
    # Nobody can come back to it.
    start(pomodoro_timers)

    assert delete_if_away(pomodoro_timers, FakePlatform())
    assert get(pomodoro_timers) is None


def test_deleting_an_absent_members_timer_does_nothing_without_one(pomodoro_timers):
    assert not delete_if_away(pomodoro_timers, FakePlatform())


def test_deletes_every_timer_of_a_deleted_channel(pomodoro_timers):
    start(pomodoro_timers)
    start(pomodoro_timers, member_id=OTHER_GUEST_ID, committed=1)  # finished by minute 1
    in_another_channel = replace(pomodoro_timers.timers[GUEST_ID], member_id=HOST_ID, channel_id=CHANNEL_ID + 1)
    pomodoro_timers.timers[HOST_ID] = in_another_channel

    deleted = asyncio.run(DeleteChannelPomodoros(pomodoro_timers=pomodoro_timers).execute(CHANNEL_ID))

    assert sorted(deleted) == sorted([GUEST_ID, OTHER_GUEST_ID])
    assert list(pomodoro_timers.timers) == [HOST_ID]  # the timer of another channel stays


def test_a_deleted_channel_without_timers_deletes_none(pomodoro_timers):
    assert asyncio.run(DeleteChannelPomodoros(pomodoro_timers=pomodoro_timers).execute(CHANNEL_ID)) == []


# --- Adding time ----------------------------------------------------------------


def test_adds_work_to_the_running_timer_after_what_is_past(pomodoro_timers):
    start(pomodoro_timers)
    before = summary(get(pomodoro_timers))

    add(pomodoro_timers, 30, now=135)  # in the last, 20-minute work period

    after = get(pomodoro_timers)
    assert after.committed_minutes == 150
    assert summary(after)[:8] == before[:8]
    assert summary(after)[8:] == [
        ("work", 5, 120, 145),  # the last work period grows to a full one
        ("break", 5, 145, 150),
        ("work", 6, 150, 175),
    ]
    assert after.phase_at(at(135)).number == 5  # the work under way goes on
    assert after.ends_at == at(175)


def test_shows_how_much_work_can_still_be_added():
    assert plan(committed=120).most_minutes_to_add == 10 * 60
    assert plan(committed=12 * 60).most_minutes_to_add == 0


def test_adds_work_up_to_12_hours(pomodoro_timers):
    start(pomodoro_timers)
    add(pomodoro_timers, 10 * 60, now=1)

    assert (get(pomodoro_timers).committed_minutes, get(pomodoro_timers).most_minutes_to_add) == (12 * 60, 0)
    with pytest.raises(InvalidAddedTime) as refusal:
        add(pomodoro_timers, 1, now=2)
    assert refusal.value.most_minutes == 0


@pytest.mark.parametrize("minutes", [0, 10 * 60 + 1])
def test_refuses_to_add_nothing_or_more_than_the_timer_can_hold(pomodoro_timers, minutes):
    start(pomodoro_timers)

    with pytest.raises(InvalidAddedTime) as refusal:
        add(pomodoro_timers, minutes, now=1)

    assert refusal.value.most_minutes == 10 * 60
    assert get(pomodoro_timers).committed_minutes == 120


def test_refuses_to_add_work_without_a_timer(pomodoro_timers):
    with pytest.raises(NoPomodoroRunning):
        add(pomodoro_timers, 30, now=0)


def test_refuses_to_add_work_to_a_finished_timer(pomodoro_timers):
    # The new work would start in the past. The member starts a new timer instead.
    start(pomodoro_timers)

    with pytest.raises(NoPomodoroRunning):
        add(pomodoro_timers, 30, now=140)

    assert get(pomodoro_timers).committed_minutes == 120


# --- Whom the bot posts a co-working message for ------------------------------


@pytest.fixture
def channel(platform, repository):
    return open_channel(platform, repository)


def should_offer(
    repository, unnamed_channels, pomodoro_timers=None, *, member_id=GUEST_ID, is_bot=False, channel_id=CHANNEL_ID, now=0
):
    query = ShouldOfferCoworking(
        repository=repository,
        unnamed_channels=unnamed_channels,
        pomodoro_timers=pomodoro_timers or FakePomodoroTimers(),
    )
    request = ShouldOfferCoworkingRequest(
        channel_id=channel_id, member_id=member_id, member_is_bot=is_bot, now=at(now)
    )
    return asyncio.run(query.execute(request))


def test_offers_it_to_a_guest_who_joins(repository, unnamed_channels, channel):
    assert should_offer(repository, unnamed_channels)


def test_offers_it_to_a_guest_even_before_the_host_names_the_channel(repository, unnamed_channels, channel):
    unnamed_channels.channel_ids.add(CHANNEL_ID)
    assert should_offer(repository, unnamed_channels)


def test_not_to_the_host_while_the_channel_waits_for_a_name(repository, unnamed_channels, channel):
    # Both as the bot moves them into the channel it created, and if they
    # leave and come back before naming it.
    unnamed_channels.channel_ids.add(CHANNEL_ID)
    assert not should_offer(repository, unnamed_channels, member_id=HOST_ID)


def test_offers_it_to_the_host_once_they_have_named_the_channel(repository, unnamed_channels, channel):
    assert should_offer(repository, unnamed_channels, member_id=HOST_ID)


def test_not_to_a_bot(repository, unnamed_channels, channel):
    assert not should_offer(repository, unnamed_channels, is_bot=True)


def test_not_in_a_channel_the_bot_did_not_create(repository, unnamed_channels, channel):
    assert not should_offer(repository, unnamed_channels, channel_id=CHANNEL_ID + 1)


def test_not_in_a_channel_that_has_ended(repository, unnamed_channels, channel):
    repository.ended.append(CHANNEL_ID)
    assert not should_offer(repository, unnamed_channels)


def test_not_to_a_member_whose_timer_is_running(repository, unnamed_channels, pomodoro_timers, channel):
    # They have one already (the user's choice), for example after leaving and rejoining.
    start(pomodoro_timers)

    assert not should_offer(repository, unnamed_channels, pomodoro_timers, now=139)


def test_offers_it_again_once_their_timer_has_finished(repository, unnamed_channels, pomodoro_timers, channel):
    start(pomodoro_timers)

    assert should_offer(repository, unnamed_channels, pomodoro_timers, now=140)


def test_another_members_timer_does_not_matter(repository, unnamed_channels, pomodoro_timers, channel):
    start(pomodoro_timers, member_id=OTHER_GUEST_ID)

    assert should_offer(repository, unnamed_channels, pomodoro_timers, now=1)
