"""Feature 2: record the end of a temporary channel that was deleted, for example by an admin."""

from bot.core.ports.driven.channel_repository import ChannelRepository
from bot.core.ports.driving.commands.housekeeping import EndDeletedChannelUseCase


class EndDeletedChannel(EndDeletedChannelUseCase):
    def __init__(self, *, repository: ChannelRepository) -> None:
        self._repository = repository

    async def execute(self, channel_id: int) -> None:
        # end() does nothing for channels the bot did not create or that have
        # already ended, such as one the bot deleted itself a moment ago.
        await self._repository.end(channel_id)
