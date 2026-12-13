"""The queries behind the control panel's popups and lists (features 3 to 11)."""

import asyncio
import copy

import pytest

from bot.core.domain.errors import NotATempChannel, NotTheHost
from bot.core.ports.driving.commands.host_controls import GuestActionRequest
from bot.core.ports.driving.queries.host_controls import (
    GetHostedChannelRequest,
    Guest,
    GuestAction,
    HostedChannel,
    ListGuestsRequest,
)
from bot.core.use_cases.commands.mute_guest import MuteGuest
from bot.core.use_cases.commands.unmute_guest import UnmuteGuest
from bot.core.use_cases.queries.get_hosted_channel import GetHostedChannel
from bot.core.use_cases.queries.list_guests import ListGuests
from tests.fakes import CHANNEL_ID, GUEST_ID, HOST_ID, OTHER_GUEST_ID, open_channel


@pytest.fixture(autouse=True)
def channel(platform, repository):
    return open_channel(platform, repository, members=(HOST_ID, GUEST_ID, OTHER_GUEST_ID))


def get_hosted_channel(platform, repository, channel_id=CHANNEL_ID, actor_id=HOST_ID):
    use_case = GetHostedChannel(platform=platform, repository=repository)
    return asyncio.run(use_case.execute(GetHostedChannelRequest(channel_id, actor_id)))


def list_guests(platform, repository, muted_guests, action, actor_id=HOST_ID):
    use_case = ListGuests(platform=platform, repository=repository, muted_guests=muted_guests)
    return asyncio.run(use_case.execute(ListGuestsRequest(CHANNEL_ID, actor_id, action)))


def ids(guests):
    return [guest.member_id for guest in guests]


# --- GetHostedChannel ---------------------------------------------------------


def test_get_hosted_channel_returns_the_current_name_and_limit(platform, repository):
    platform.channels[CHANNEL_ID].update(name="Movie night", user_limit=8)

    assert get_hosted_channel(platform, repository) == HostedChannel(
        channel_id=CHANNEL_ID, name="Movie night", user_limit=8
    )


def test_get_hosted_channel_leaves_out_the_icon_so_the_host_does_not_edit_it(platform, repository):
    platform.channels[CHANNEL_ID]["name"] = "📝Movie night"

    assert get_hosted_channel(platform, repository).name == "Movie night"


def test_get_hosted_channel_refuses_a_guest(platform, repository):
    with pytest.raises(NotTheHost):
        get_hosted_channel(platform, repository, actor_id=GUEST_ID)


def test_get_hosted_channel_refuses_a_channel_the_bot_did_not_create(platform, repository):
    with pytest.raises(NotATempChannel):
        get_hosted_channel(platform, repository, channel_id=999)


def test_get_hosted_channel_refuses_a_channel_that_has_ended(platform, repository):
    repository.ended.append(CHANNEL_ID)
    with pytest.raises(NotATempChannel):
        get_hosted_channel(platform, repository)


def test_get_hosted_channel_refuses_a_channel_deleted_in_discord(platform, repository):
    del platform.channels[CHANNEL_ID]  # Deleted, and its end not recorded yet.
    with pytest.raises(NotATempChannel):
        get_hosted_channel(platform, repository)


# --- ListGuests ---------------------------------------------------------------


def test_kick_lists_every_guest_by_name_but_not_the_host(platform, repository, muted_guests):
    platform.names.update({GUEST_ID: "zoe", OTHER_GUEST_ID: "Adam"})
    platform.server_muted.add(GUEST_ID)

    assert list_guests(platform, repository, muted_guests, GuestAction.KICK) == [
        Guest(member_id=OTHER_GUEST_ID, display_name="Adam"),
        Guest(member_id=GUEST_ID, display_name="zoe"),
    ]


def test_kick_lists_nobody_when_the_host_is_alone(platform, repository, muted_guests):
    platform.voice = {HOST_ID: CHANNEL_ID}
    assert list_guests(platform, repository, muted_guests, GuestAction.KICK) == []


def test_mute_lists_only_guests_who_are_not_muted(platform, repository, muted_guests):
    platform.server_muted.add(OTHER_GUEST_ID)
    assert ids(list_guests(platform, repository, muted_guests, GuestAction.MUTE)) == [GUEST_ID]


def test_unmute_lists_only_guests_the_host_muted_here(platform, repository, muted_guests):
    # The host muted GUEST_ID with the panel; a moderator muted OTHER_GUEST_ID.
    platform.server_muted.update({GUEST_ID, OTHER_GUEST_ID})
    muted_guests.channels[GUEST_ID] = CHANNEL_ID

    assert ids(list_guests(platform, repository, muted_guests, GuestAction.UNMUTE)) == [GUEST_ID]


def test_unmute_leaves_out_a_guest_muted_in_another_channel(platform, repository, muted_guests):
    platform.server_muted.add(GUEST_ID)
    muted_guests.channels[GUEST_ID] = 999
    assert list_guests(platform, repository, muted_guests, GuestAction.UNMUTE) == []


def test_unmute_leaves_out_a_guest_a_moderator_already_unmuted(platform, repository, muted_guests):
    muted_guests.channels[GUEST_ID] = CHANNEL_ID  # Muted with the panel, but no longer muted.
    assert list_guests(platform, repository, muted_guests, GuestAction.UNMUTE) == []


def test_transfer_lists_every_guest_but_bots(platform, repository, muted_guests):
    platform.voice[300] = CHANNEL_ID
    platform.bots.add(300)  # a music bot, say

    guests = list_guests(platform, repository, muted_guests, GuestAction.TRANSFER)

    assert sorted(ids(guests)) == [GUEST_ID, OTHER_GUEST_ID]


@pytest.mark.parametrize("action", list(GuestAction))
def test_list_guests_refuses_a_guest(platform, repository, muted_guests, action):
    with pytest.raises(NotTheHost):
        list_guests(platform, repository, muted_guests, action, actor_id=GUEST_ID)


def test_list_guests_refuses_a_channel_deleted_in_discord(platform, repository, muted_guests):
    del platform.channels[CHANNEL_ID]
    with pytest.raises(NotATempChannel):
        list_guests(platform, repository, muted_guests, GuestAction.KICK)


# --- Queries and commands agree -----------------------------------------------


def test_every_guest_listed_for_mute_and_unmute_can_be_muted_and_unmuted(
    platform, repository, muted_guests
):
    mute = MuteGuest(platform=platform, repository=repository, muted_guests=muted_guests)
    unmute = UnmuteGuest(platform=platform, repository=repository, muted_guests=muted_guests)

    for guest in list_guests(platform, repository, muted_guests, GuestAction.MUTE):
        asyncio.run(mute.execute(GuestActionRequest(CHANNEL_ID, HOST_ID, guest.member_id)))
    assert platform.server_muted == {GUEST_ID, OTHER_GUEST_ID}

    for guest in list_guests(platform, repository, muted_guests, GuestAction.UNMUTE):
        asyncio.run(unmute.execute(GuestActionRequest(CHANNEL_ID, HOST_ID, guest.member_id)))
    assert platform.server_muted == set()


def test_queries_change_nothing(platform, repository, muted_guests):
    platform.server_muted.update({GUEST_ID, OTHER_GUEST_ID})
    muted_guests.channels[GUEST_ID] = CHANNEL_ID
    state = [platform.__dict__, repository.__dict__, muted_guests.__dict__]
    before = copy.deepcopy(state)

    get_hosted_channel(platform, repository)
    for action in GuestAction:
        list_guests(platform, repository, muted_guests, action)

    assert state == before
