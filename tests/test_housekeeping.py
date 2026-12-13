"""Feature 2: deleting empty channels, recording ends, and reconciling after a restart."""

import asyncio

from bot.core.use_cases.commands.close_empty_channel import CloseEmptyChannel
from bot.core.use_cases.commands.end_deleted_channel import EndDeletedChannel
from bot.core.use_cases.commands.reconcile import Reconcile
from tests.fakes import CHANNEL_ID, GUEST_ID, HOST_ID, open_channel


def close_if_empty(platform, repository, channel_id=CHANNEL_ID):
    use_case = CloseEmptyChannel(platform=platform, repository=repository)
    asyncio.run(use_case.execute(channel_id))


def test_deletes_and_ends_a_channel_once_everyone_has_left(platform, repository):
    open_channel(platform, repository, members=())
    close_if_empty(platform, repository)
    assert platform.deleted == [CHANNEL_ID]
    assert repository.ended == [CHANNEL_ID]


def test_keeps_a_channel_while_anyone_is_in_it(platform, repository):
    open_channel(platform, repository, members=(GUEST_ID,))  # the host left, a guest stayed
    close_if_empty(platform, repository)
    assert platform.deleted == [] and repository.ended == []


def test_leaves_channels_the_bot_did_not_create_alone(platform, repository):
    platform.channels[777] = {"name": "General"}
    close_if_empty(platform, repository, channel_id=777)
    assert platform.deleted == [] and 777 in platform.channels


def test_only_records_the_end_if_the_channel_is_already_gone(platform, repository):
    open_channel(platform, repository, members=())
    del platform.channels[CHANNEL_ID]
    close_if_empty(platform, repository)
    assert platform.deleted == []
    assert repository.ended == [CHANNEL_ID]


def test_does_nothing_for_a_channel_that_has_already_ended(platform, repository):
    open_channel(platform, repository, members=())
    repository.ended.append(CHANNEL_ID)
    close_if_empty(platform, repository)
    assert platform.deleted == []


def test_records_the_end_of_a_channel_deleted_by_hand(platform, repository):
    open_channel(platform, repository)
    asyncio.run(EndDeletedChannel(repository=repository).execute(CHANNEL_ID))
    assert repository.ended == [CHANNEL_ID]


def test_reconcile_fixes_every_channel_that_changed_while_offline(platform, repository):
    open_channel(platform, repository, channel_id=601, members=())  # emptied
    open_channel(platform, repository, channel_id=602, members=(HOST_ID,))  # still in use
    open_channel(platform, repository, channel_id=603, members=())
    del platform.channels[603]  # deleted by an admin

    close_empty = CloseEmptyChannel(platform=platform, repository=repository)
    asyncio.run(Reconcile(repository=repository, close_empty_channel=close_empty).execute())

    assert platform.deleted == [601]
    assert sorted(repository.ended) == [601, 603]


def test_reconcile_carries_on_after_a_channel_fails(platform, repository):
    open_channel(platform, repository, channel_id=601, members=())
    open_channel(platform, repository, channel_id=602, members=())

    class FailsOnFirst(CloseEmptyChannel):
        async def execute(self, channel_id):
            if channel_id == 601:
                raise PermissionError("Missing Permissions")
            await super().execute(channel_id)

    close_empty = FailsOnFirst(platform=platform, repository=repository)
    asyncio.run(Reconcile(repository=repository, close_empty_channel=close_empty).execute())

    assert repository.ended == [602]
