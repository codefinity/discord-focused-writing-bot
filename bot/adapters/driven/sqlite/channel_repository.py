"""Stores temporary channels in SQLite (driven adapter for the ChannelRepository port)."""

from pathlib import Path
from typing import Self

import aiosqlite

from bot.core.domain.temp_channel import TempChannel
from bot.core.ports.driven.channel_repository import ChannelRepository

SCHEMA_PATH = Path(__file__).with_name("dbscript.sql")

# Column order matches TempChannel's fields.
_CHANNEL_COLUMNS = "channel_id, guild_id, host_id, name, topic"


class SqliteChannelRepository(ChannelRepository):
    def __init__(self, connection: aiosqlite.Connection) -> None:
        self._db = connection

    @classmethod
    async def open(cls, path: Path | str) -> Self:
        """Open the database file, creating it and its tables if they don't exist."""
        connection = await aiosqlite.connect(path)
        try:
            await connection.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        except BaseException:
            await connection.close()
            raise
        return cls(connection)

    async def close(self) -> None:
        await self._db.close()

    async def add(self, channel: TempChannel) -> None:
        # started_at is filled in by the database default.
        await self._db.execute(
            "INSERT INTO temp_channels (channel_id, guild_id, host_id, name, topic)"
            " VALUES (?, ?, ?, ?, ?)",
            (channel.channel_id, channel.guild_id, channel.host_id, channel.name, channel.topic),
        )
        await self._db.commit()

    async def end(self, channel_id: int) -> None:
        # CURRENT_TIMESTAMP gives ended_at the same text format as started_at,
        # which the CHECK in dbscript.sql relies on to compare them.
        await self._db.execute(
            "UPDATE temp_channels SET ended_at = CURRENT_TIMESTAMP"
            " WHERE channel_id = ? AND ended_at IS NULL",
            (channel_id,),
        )
        await self._db.commit()

    async def set_host(self, channel_id: int, host_id: int) -> None:
        # The partial unique index ix_temp_channels_open_host_id refuses a
        # member who already hosts another open channel.
        await self._db.execute(
            "UPDATE temp_channels SET host_id = ?"
            " WHERE channel_id = ? AND ended_at IS NULL",
            (host_id, channel_id),
        )
        await self._db.commit()

    async def get_open(self, channel_id: int) -> TempChannel | None:
        async with self._db.execute(
            f"SELECT {_CHANNEL_COLUMNS} FROM temp_channels"
            " WHERE channel_id = ? AND ended_at IS NULL",
            (channel_id,),
        ) as cursor:
            row = await cursor.fetchone()
        return TempChannel(*row) if row is not None else None

    async def get_open_hosted_by(self, host_id: int) -> TempChannel | None:
        # Uses the partial unique index ix_temp_channels_open_host_id.
        async with self._db.execute(
            f"SELECT {_CHANNEL_COLUMNS} FROM temp_channels"
            " WHERE host_id = ? AND ended_at IS NULL",
            (host_id,),
        ) as cursor:
            row = await cursor.fetchone()
        return TempChannel(*row) if row is not None else None

    async def list_open(self) -> list[TempChannel]:
        async with self._db.execute(
            f"SELECT {_CHANNEL_COLUMNS} FROM temp_channels"
            " WHERE ended_at IS NULL ORDER BY started_at"
        ) as cursor:
            rows = await cursor.fetchall()
        return [TempChannel(*row) for row in rows]
