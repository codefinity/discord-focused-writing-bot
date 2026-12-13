"""Features 3 to 7: rename, set the user limit, kick, lock and unlock."""

import asyncio

import pytest

from bot.core.domain.errors import (
    CannotTargetHost,
    GuestNotInChannel,
    InvalidChannelName,
    InvalidUserLimit,
    NotTheHost,
    TryAgainLater,
)
from bot.core.ports.driving.commands.host_controls import (
    GuestActionRequest,
    HostActionRequest,
    RenameChannelRequest,
    SetUserLimitRequest,
)
from bot.core.use_cases.commands.kick_guest import KickGuest
from bot.core.use_cases.commands.lock_channel import LockChannel
from bot.core.use_cases.commands.rename_channel import RenameChannel
from bot.core.use_cases.commands.set_user_limit import SetUserLimit
from bot.core.use_cases.commands.unlock_channel import UnlockChannel
from tests.fakes import CHANNEL_ID, GUEST_ID, HOST_ID, OTHER_GUEST_ID, open_channel


@pytest.fixture(autouse=True)
def channel(platform, repository):
    return open_channel(platform, repository)


# --- Feature 3: rename --------------------------------------------------------


def rename(platform, repository, name, actor_id=HOST_ID):
    use_case = RenameChannel(platform=platform, repository=repository)
    return asyncio.run(use_case.execute(RenameChannelRequest(CHANNEL_ID, actor_id, name)))


def test_rename_renames_the_channel_and_returns_the_name_with_the_icon(platform, repository):
    assert rename(platform, repository, "  Movie night  ") == "📝Movie night"
    assert platform.channels[CHANNEL_ID]["name"] == "📝Movie night"


def test_rename_does_not_double_an_icon_the_host_types(platform, repository):
    assert rename(platform, repository, "📝Movie night") == "📝Movie night"


def test_rename_accepts_98_characters_after_the_icon(platform, repository):
    assert rename(platform, repository, "x" * 98) == "📝" + "x" * 98


def test_rename_keeps_the_original_name_in_the_database(platform, repository):
    rename(platform, repository, "Movie night")
    assert repository.channels[CHANNEL_ID].name == "Chill room"


def test_rename_refuses_a_guest(platform, repository):
    with pytest.raises(NotTheHost):
        rename(platform, repository, "Mine now", actor_id=GUEST_ID)
    assert platform.channels[CHANNEL_ID]["name"] == "Chill room"


@pytest.mark.parametrize("name", ["", "   ", "📝", "x" * 99])
def test_rename_refuses_an_invalid_name(platform, repository, name):
    with pytest.raises(InvalidChannelName):
        rename(platform, repository, name)


def test_rename_passes_on_discords_rate_limit(platform, repository):
    platform.rate_limited = True
    with pytest.raises(TryAgainLater):
        rename(platform, repository, "Movie night")


# --- Feature 4: user limit ----------------------------------------------------


def set_limit(platform, repository, user_limit, actor_id=HOST_ID):
    use_case = SetUserLimit(platform=platform, repository=repository)
    asyncio.run(use_case.execute(SetUserLimitRequest(CHANNEL_ID, actor_id, user_limit)))


@pytest.mark.parametrize("user_limit", [2, 3, 4, 5])
def test_set_user_limit_sets_it(platform, repository, user_limit):
    set_limit(platform, repository, user_limit)
    assert platform.channels[CHANNEL_ID]["user_limit"] == user_limit


@pytest.mark.parametrize("user_limit", [-1, 0, 1, 6, 99])
def test_set_user_limit_refuses_anything_but_2_to_5(platform, repository, user_limit):
    platform.channels[CHANNEL_ID]["user_limit"] = 3
    with pytest.raises(InvalidUserLimit):
        set_limit(platform, repository, user_limit)
    assert platform.channels[CHANNEL_ID]["user_limit"] == 3


def test_set_user_limit_refuses_a_guest(platform, repository):
    with pytest.raises(NotTheHost):
        set_limit(platform, repository, 2, actor_id=GUEST_ID)


# --- Feature 5: kick ----------------------------------------------------------


def kick(platform, repository, guest_id, actor_id=HOST_ID):
    use_case = KickGuest(platform=platform, repository=repository)
    asyncio.run(use_case.execute(GuestActionRequest(CHANNEL_ID, actor_id, guest_id)))


def test_kick_disconnects_the_guest(platform, repository):
    kick(platform, repository, GUEST_ID)
    assert GUEST_ID not in platform.voice
    assert platform.voice[HOST_ID] == CHANNEL_ID


def test_kick_refuses_the_host_themselves(platform, repository):
    with pytest.raises(CannotTargetHost):
        kick(platform, repository, HOST_ID)


def test_kick_refuses_someone_not_in_the_channel(platform, repository):
    platform.voice[OTHER_GUEST_ID] = 999
    with pytest.raises(GuestNotInChannel):
        kick(platform, repository, OTHER_GUEST_ID)
    assert platform.voice[OTHER_GUEST_ID] == 999


def test_kick_refuses_a_guest(platform, repository):
    platform.voice[OTHER_GUEST_ID] = CHANNEL_ID
    with pytest.raises(NotTheHost):
        kick(platform, repository, OTHER_GUEST_ID, actor_id=GUEST_ID)
    assert platform.voice[OTHER_GUEST_ID] == CHANNEL_ID


# --- Features 6 and 7: lock and unlock ----------------------------------------


def test_lock_locks_the_channel_and_lets_the_host_in(platform, repository):
    asyncio.run(
        LockChannel(platform=platform, repository=repository).execute(
            HostActionRequest(CHANNEL_ID, HOST_ID)
        )
    )
    assert platform.channels[CHANNEL_ID]["locked"] is True
    assert platform.channels[CHANNEL_ID]["lock_host_id"] == HOST_ID


def test_unlock_unlocks_the_channel(platform, repository):
    platform.channels[CHANNEL_ID]["locked"] = True
    asyncio.run(
        UnlockChannel(platform=platform, repository=repository).execute(
            HostActionRequest(CHANNEL_ID, HOST_ID)
        )
    )
    assert platform.channels[CHANNEL_ID]["locked"] is False


@pytest.mark.parametrize("use_case_class", [LockChannel, UnlockChannel])
def test_lock_and_unlock_refuse_a_guest(platform, repository, use_case_class):
    use_case = use_case_class(platform=platform, repository=repository)
    with pytest.raises(NotTheHost):
        asyncio.run(use_case.execute(HostActionRequest(CHANNEL_ID, GUEST_ID)))
    assert platform.channels[CHANNEL_ID]["locked"] is False
