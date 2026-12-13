import asyncio
import sqlite3

import pytest

from bot.adapters.driven.sqlite.channel_repository import SqliteChannelRepository
from bot.core.domain.temp_channel import TempChannel

CHANNEL = TempChannel(
    channel_id=1234567890123456789,  # a realistic 19-digit Discord ID
    guild_id=1,
    host_id=2,
    name="Chill room",
    topic="Late-night chat",
)


def rows(path):
    with sqlite3.connect(path) as db:
        return db.execute(
            "SELECT channel_id, guild_id, host_id, name, topic, started_at, ended_at"
            " FROM temp_channels"
        ).fetchall()


def test_add_saves_the_channel_with_a_start_time_and_no_end(tmp_path):
    path = tmp_path / "bot.db"

    async def scenario():
        repository = await SqliteChannelRepository.open(path)
        await repository.add(CHANNEL)
        await repository.close()

    asyncio.run(scenario())

    [(channel_id, guild_id, host_id, name, topic, started_at, ended_at)] = rows(path)
    assert (channel_id, guild_id, host_id, name, topic) == (
        1234567890123456789,
        1,
        2,
        "Chill room",
        "Late-night chat",
    )
    assert started_at is not None
    assert ended_at is None


def test_end_records_the_end_once(tmp_path):
    path = tmp_path / "bot.db"

    async def scenario():
        repository = await SqliteChannelRepository.open(path)
        await repository.add(CHANNEL)
        await repository.end(CHANNEL.channel_id)
        first_end = rows(path)[0][6]
        with sqlite3.connect(path) as db:  # pretend the channel ran long ago
            db.execute(
                "UPDATE temp_channels"
                " SET started_at = '2000-01-01 00:00:00', ended_at = '2000-01-01 01:00:00'"
            )
        await repository.end(CHANNEL.channel_id)
        await repository.close()
        return first_end

    first_end = asyncio.run(scenario())

    assert first_end is not None
    assert rows(path)[0][6] == "2000-01-01 01:00:00"


def test_opening_an_existing_database_keeps_its_rows(tmp_path):
    path = tmp_path / "bot.db"

    async def scenario():
        repository = await SqliteChannelRepository.open(path)
        await repository.add(CHANNEL)
        await repository.close()
        repository = await SqliteChannelRepository.open(path)
        await repository.close()

    asyncio.run(scenario())

    assert len(rows(path)) == 1


def test_get_open_and_list_open_return_only_channels_that_have_not_ended(tmp_path):
    other = TempChannel(channel_id=42, guild_id=1, host_id=3, name="Other room", topic=None)

    async def scenario():
        repository = await SqliteChannelRepository.open(tmp_path / "bot.db")
        await repository.add(CHANNEL)
        await repository.add(other)
        before = await repository.get_open(CHANNEL.channel_id), set(await repository.list_open())
        await repository.end(CHANNEL.channel_id)
        after = await repository.get_open(CHANNEL.channel_id), await repository.list_open()
        unknown = await repository.get_open(999)
        await repository.close()
        return before, after, unknown

    before, after, unknown = asyncio.run(scenario())

    assert before == (CHANNEL, {CHANNEL, other})
    assert after == (None, [other])
    assert unknown is None


def test_get_open_hosted_by_returns_the_open_channel_the_member_hosts(tmp_path):
    async def scenario():
        repository = await SqliteChannelRepository.open(tmp_path / "bot.db")
        await repository.add(CHANNEL)
        hosted = await repository.get_open_hosted_by(CHANNEL.host_id)
        other_member = await repository.get_open_hosted_by(999)
        await repository.end(CHANNEL.channel_id)
        after_end = await repository.get_open_hosted_by(CHANNEL.host_id)
        await repository.close()
        return hosted, other_member, after_end

    assert asyncio.run(scenario()) == (CHANNEL, None, None)


def test_a_member_cannot_host_two_open_channels(tmp_path):
    second = TempChannel(channel_id=42, guild_id=1, host_id=CHANNEL.host_id, name="Second", topic=None)

    async def scenario():
        repository = await SqliteChannelRepository.open(tmp_path / "bot.db")
        try:
            await repository.add(CHANNEL)
            with pytest.raises(sqlite3.IntegrityError):
                await repository.add(second)
            await repository.end(CHANNEL.channel_id)
            await repository.add(second)  # fine once the first has ended
            return await repository.get_open_hosted_by(CHANNEL.host_id)
        finally:
            await repository.close()

    assert asyncio.run(scenario()) == second


def test_set_host_hands_an_open_channel_to_another_member(tmp_path):
    new_host_id = 3

    async def scenario():
        repository = await SqliteChannelRepository.open(tmp_path / "bot.db")
        try:
            await repository.add(CHANNEL)
            await repository.set_host(CHANNEL.channel_id, new_host_id)
            channel = await repository.get_open(CHANNEL.channel_id)
            old_hosts = await repository.get_open_hosted_by(CHANNEL.host_id)
            await repository.end(CHANNEL.channel_id)
            await repository.set_host(CHANNEL.channel_id, CHANNEL.host_id)  # ended: no change
            return channel, old_hosts
        finally:
            await repository.close()

    channel, old_hosts = asyncio.run(scenario())

    assert channel.host_id == new_host_id
    assert old_hosts is None
    [(_, _, host_id, _, _, _, _)] = rows(tmp_path / "bot.db")
    assert host_id == new_host_id


def test_set_host_refuses_a_member_who_hosts_another_open_channel(tmp_path):
    second = TempChannel(channel_id=42, guild_id=1, host_id=3, name="Second", topic=None)

    async def scenario():
        repository = await SqliteChannelRepository.open(tmp_path / "bot.db")
        try:
            await repository.add(CHANNEL)
            await repository.add(second)
            with pytest.raises(sqlite3.IntegrityError):
                await repository.set_host(CHANNEL.channel_id, second.host_id)
            return await repository.get_open(CHANNEL.channel_id)
        finally:
            await repository.close()

    assert asyncio.run(scenario()).host_id == CHANNEL.host_id
