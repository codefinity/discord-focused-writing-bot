"""Remembers muted guests in memory only (driven adapter for the MutedGuests port).

The user chose not to store muted guests in the database. The cost: if the bot
restarts while a guest it muted is out of voice, it can no longer lift that
mute, and a moderator has to.
"""

from bot.core.ports.driven.muted_guests import MutedGuests


class InMemoryMutedGuests(MutedGuests):
    def __init__(self) -> None:
        self._channels: dict[int, int] = {}  # member ID -> channel they were muted in

    async def add(self, member_id: int, channel_id: int) -> None:
        self._channels[member_id] = channel_id

    async def channel_of(self, member_id: int) -> int | None:
        return self._channels.get(member_id)

    async def remove(self, member_id: int) -> None:
        self._channels.pop(member_id, None)
