"""Features 8 and 9: mute and unmute, and lifting mutes once a guest has left."""

import asyncio

import pytest

from bot.core.domain.errors import (
    CannotTargetHost,
    GuestNotInChannel,
    NotMutedByHost,
    NotTheHost,
)
from bot.core.ports.driving.commands.host_controls import GuestActionRequest
from bot.core.ports.driving.commands.housekeeping import ReleaseMuteRequest
from bot.core.use_cases.commands.mute_guest import MuteGuest
from bot.core.use_cases.commands.release_mute import ReleaseMute
from bot.core.use_cases.commands.unmute_guest import UnmuteGuest
from tests.fakes import CHANNEL_ID, GUEST_ID, GUILD_ID, HOST_ID, OTHER_GUEST_ID, open_channel


@pytest.fixture(autouse=True)
def channel(platform, repository):
    return open_channel(platform, repository)


def mute(platform, repository, muted_guests, guest_id=GUEST_ID, actor_id=HOST_ID):
    use_case = MuteGuest(platform=platform, repository=repository, muted_guests=muted_guests)
    asyncio.run(use_case.execute(GuestActionRequest(CHANNEL_ID, actor_id, guest_id)))


def unmute(platform, repository, muted_guests, guest_id=GUEST_ID, actor_id=HOST_ID):
    use_case = UnmuteGuest(platform=platform, repository=repository, muted_guests=muted_guests)
    asyncio.run(use_case.execute(GuestActionRequest(CHANNEL_ID, actor_id, guest_id)))


def moved(platform, muted_guests, channel_id, member_id=GUEST_ID):
    """The member's voice channel changed to channel_id (None: they disconnected)."""
    if channel_id is None:
        platform.voice.pop(member_id, None)
    else:
        platform.voice[member_id] = channel_id
    use_case = ReleaseMute(platform=platform, muted_guests=muted_guests)
    asyncio.run(use_case.execute(ReleaseMuteRequest(GUILD_ID, member_id, channel_id)))


# --- Feature 8: mute ----------------------------------------------------------


def test_mute_server_mutes_the_guest_and_remembers_the_channel(platform, repository, muted_guests):
    mute(platform, repository, muted_guests)
    assert GUEST_ID in platform.server_muted
    assert muted_guests.channels == {GUEST_ID: CHANNEL_ID}


def test_mute_refuses_the_host_themselves(platform, repository, muted_guests):
    with pytest.raises(CannotTargetHost):
        mute(platform, repository, muted_guests, guest_id=HOST_ID)
    assert platform.server_muted == set()


def test_mute_refuses_someone_not_in_the_channel(platform, repository, muted_guests):
    platform.voice[OTHER_GUEST_ID] = 999
    with pytest.raises(GuestNotInChannel):
        mute(platform, repository, muted_guests, guest_id=OTHER_GUEST_ID)
    assert platform.server_muted == set() and muted_guests.channels == {}


def test_mute_refuses_a_guest(platform, repository, muted_guests):
    platform.voice[OTHER_GUEST_ID] = CHANNEL_ID
    with pytest.raises(NotTheHost):
        mute(platform, repository, muted_guests, guest_id=OTHER_GUEST_ID, actor_id=GUEST_ID)
    assert platform.server_muted == set()


# --- Feature 9: unmute --------------------------------------------------------


def test_unmute_lifts_the_mute_and_forgets_it(platform, repository, muted_guests):
    mute(platform, repository, muted_guests)
    unmute(platform, repository, muted_guests)
    assert platform.server_muted == set()
    assert muted_guests.channels == {}


def test_unmute_refuses_a_mute_the_host_did_not_apply(platform, repository, muted_guests):
    platform.server_muted.add(GUEST_ID)  # for example, muted by a moderator
    with pytest.raises(NotMutedByHost):
        unmute(platform, repository, muted_guests)
    assert GUEST_ID in platform.server_muted


def test_unmute_refuses_a_mute_applied_in_another_channel(platform, repository, muted_guests):
    platform.server_muted.add(GUEST_ID)
    muted_guests.channels[GUEST_ID] = 999
    with pytest.raises(NotMutedByHost):
        unmute(platform, repository, muted_guests)
    assert GUEST_ID in platform.server_muted


def test_unmute_refuses_a_guest(platform, repository, muted_guests):
    mute(platform, repository, muted_guests)
    platform.voice[OTHER_GUEST_ID] = CHANNEL_ID
    with pytest.raises(NotTheHost):
        unmute(platform, repository, muted_guests, actor_id=OTHER_GUEST_ID)
    assert GUEST_ID in platform.server_muted


# --- Lifting the mute once the guest has left ---------------------------------


def test_mute_is_lifted_when_the_guest_moves_to_another_channel(platform, repository, muted_guests):
    mute(platform, repository, muted_guests)
    moved(platform, muted_guests, 999)
    assert platform.server_muted == set()
    assert muted_guests.channels == {}


def test_mute_waits_while_the_guest_is_disconnected_then_lifts_when_they_rejoin_elsewhere(
    platform, repository, muted_guests
):
    mute(platform, repository, muted_guests)

    moved(platform, muted_guests, None)
    assert GUEST_ID in platform.server_muted  # Discord can't unmute someone out of voice
    assert muted_guests.channels == {GUEST_ID: CHANNEL_ID}

    moved(platform, muted_guests, 999)
    assert platform.server_muted == set()
    assert muted_guests.channels == {}


def test_mute_stays_when_the_guest_comes_back_to_the_same_channel(platform, repository, muted_guests):
    mute(platform, repository, muted_guests)
    moved(platform, muted_guests, None)
    moved(platform, muted_guests, CHANNEL_ID)
    assert GUEST_ID in platform.server_muted
    assert muted_guests.channels == {GUEST_ID: CHANNEL_ID}


def test_members_the_bot_did_not_mute_are_left_alone(platform, repository, muted_guests):
    platform.server_muted.add(OTHER_GUEST_ID)  # muted by a moderator
    moved(platform, muted_guests, 999, member_id=OTHER_GUEST_ID)
    assert OTHER_GUEST_ID in platform.server_muted
