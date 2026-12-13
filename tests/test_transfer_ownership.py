"""Feature 11: the host hands the channel over to a guest."""

import asyncio

import pytest

from bot.core.domain.errors import (
    CannotTargetHost,
    CannotTransferToBot,
    GuestHostsAnotherChannel,
    GuestNotInChannel,
    NotATempChannel,
    NotTheHost,
    TryAgainLater,
)
from bot.core.ports.driving.commands.host_controls import GuestActionRequest, HostActionRequest
from bot.core.use_cases.commands.lock_channel import LockChannel
from bot.core.use_cases.commands.transfer_ownership import TransferOwnership
from tests.fakes import CHANNEL_ID, GUEST_ID, HOST_ID, OTHER_GUEST_ID, open_channel

BOT_ID = 300
GUESTS_CHANNEL_ID = 601  # a channel the guest hosts


@pytest.fixture(autouse=True)
def channel(platform, repository):
    return open_channel(platform, repository, members=(HOST_ID, GUEST_ID, OTHER_GUEST_ID))


def transfer(platform, repository, muted_guests, guest_id=GUEST_ID, actor_id=HOST_ID) -> None:
    use_case = TransferOwnership(platform=platform, repository=repository, muted_guests=muted_guests)
    asyncio.run(use_case.execute(GuestActionRequest(CHANNEL_ID, actor_id, guest_id)))


def host_of(repository) -> int:
    return repository.channels[CHANNEL_ID].host_id


def test_the_guest_becomes_the_host(platform, repository, muted_guests):
    transfer(platform, repository, muted_guests)

    assert host_of(repository) == GUEST_ID


def test_only_the_new_host_can_use_the_controls_afterwards(platform, repository, muted_guests):
    transfer(platform, repository, muted_guests)
    lock = LockChannel(platform=platform, repository=repository)

    with pytest.raises(NotTheHost):
        asyncio.run(lock.execute(HostActionRequest(CHANNEL_ID, HOST_ID)))
    asyncio.run(lock.execute(HostActionRequest(CHANNEL_ID, GUEST_ID)))


def test_the_old_host_may_then_host_a_channel_of_their_own(platform, repository, muted_guests):
    transfer(platform, repository, muted_guests)

    assert asyncio.run(repository.get_open_hosted_by(HOST_ID)) is None
    assert asyncio.run(repository.get_open_hosted_by(GUEST_ID)).channel_id == CHANNEL_ID


def test_a_guest_cannot_transfer_the_channel(platform, repository, muted_guests):
    with pytest.raises(NotTheHost):
        transfer(platform, repository, muted_guests, guest_id=OTHER_GUEST_ID, actor_id=GUEST_ID)
    assert host_of(repository) == HOST_ID


def test_the_host_cannot_transfer_it_to_themselves(platform, repository, muted_guests):
    with pytest.raises(CannotTargetHost):
        transfer(platform, repository, muted_guests, guest_id=HOST_ID)


def test_refuses_a_member_who_is_not_in_the_channel(platform, repository, muted_guests):
    platform.voice.pop(GUEST_ID)

    with pytest.raises(GuestNotInChannel):
        transfer(platform, repository, muted_guests)
    assert host_of(repository) == HOST_ID


def test_refuses_a_bot(platform, repository, muted_guests):
    platform.voice[BOT_ID] = CHANNEL_ID
    platform.bots.add(BOT_ID)

    with pytest.raises(CannotTransferToBot):
        transfer(platform, repository, muted_guests, guest_id=BOT_ID)
    assert host_of(repository) == HOST_ID


def test_refuses_a_guest_who_hosts_another_channel_with_people_in_it(
    platform, repository, muted_guests
):
    # The guest came over to this channel; someone stayed in theirs.
    open_channel(
        platform, repository, channel_id=GUESTS_CHANNEL_ID, host_id=GUEST_ID, members=(202,)
    )

    with pytest.raises(GuestHostsAnotherChannel) as refusal:
        transfer(platform, repository, muted_guests)
    assert refusal.value.channel_id == GUESTS_CHANNEL_ID
    assert host_of(repository) == HOST_ID


def test_closes_an_empty_channel_the_guest_hosts_and_transfers(platform, repository, muted_guests):
    open_channel(platform, repository, channel_id=GUESTS_CHANNEL_ID, host_id=GUEST_ID, members=())

    transfer(platform, repository, muted_guests)

    assert platform.deleted == [GUESTS_CHANNEL_ID]
    assert repository.ended == [GUESTS_CHANNEL_ID]
    assert host_of(repository) == GUEST_ID


def test_a_locked_channel_lets_the_new_host_rejoin_instead_of_the_old_one(
    platform, repository, muted_guests
):
    platform.channels[CHANNEL_ID].update(locked=True, lock_host_id=HOST_ID)

    transfer(platform, repository, muted_guests)

    assert platform.channels[CHANNEL_ID]["lock_host_id"] == GUEST_ID


def test_when_discord_refuses_to_change_the_lock_the_host_stays(platform, repository, muted_guests):
    platform.rate_limited = True

    with pytest.raises(TryAgainLater):
        transfer(platform, repository, muted_guests)
    assert host_of(repository) == HOST_ID


def test_lifts_a_mute_the_old_host_put_on_the_new_host(platform, repository, muted_guests):
    platform.server_muted.add(GUEST_ID)
    muted_guests.channels[GUEST_ID] = CHANNEL_ID

    transfer(platform, repository, muted_guests)

    assert GUEST_ID not in platform.server_muted
    assert GUEST_ID not in muted_guests.channels


def test_leaves_a_moderators_mute_on_the_new_host(platform, repository, muted_guests):
    platform.server_muted.add(GUEST_ID)  # not muted by the bot

    transfer(platform, repository, muted_guests)

    assert GUEST_ID in platform.server_muted


def test_refuses_a_channel_that_has_ended(platform, repository, muted_guests):
    repository.ended.append(CHANNEL_ID)

    with pytest.raises(NotATempChannel):
        transfer(platform, repository, muted_guests)
