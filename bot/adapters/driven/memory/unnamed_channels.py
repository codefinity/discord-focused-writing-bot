"""Remembers the channels waiting for a name in memory only (driven adapter for the UnnamedChannels port).

The cost: if the bot restarts while a channel is waiting, it forgets the
channel, and does not delete it when the time is up.
"""

from bot.core.ports.driven.unnamed_channels import UnnamedChannels


class InMemoryUnnamedChannels(UnnamedChannels):
    def __init__(self) -> None:
        self._channel_ids: set[int] = set()

    async def add(self, channel_id: int) -> None:
        self._channel_ids.add(channel_id)

    async def remove(self, channel_id: int) -> bool:
        if channel_id not in self._channel_ids:
            return False
        self._channel_ids.remove(channel_id)
        return True

    async def contains(self, channel_id: int) -> bool:
        return channel_id in self._channel_ids
