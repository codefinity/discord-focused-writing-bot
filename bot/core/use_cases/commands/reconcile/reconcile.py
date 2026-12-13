"""Bring the database in line with Discord after the bot (re)connects."""

import logging

from bot.core.ports.driven.channel_repository import ChannelRepository
from bot.core.ports.driving.commands.housekeeping import CloseEmptyChannelUseCase, ReconcileUseCase

log = logging.getLogger(__name__)


class Reconcile(ReconcileUseCase):
    def __init__(
        self,
        *,
        repository: ChannelRepository,
        close_empty_channel: CloseEmptyChannelUseCase,
    ) -> None:
        self._repository = repository
        self._close_empty_channel = close_empty_channel

    async def execute(self) -> None:
        # Closing an open channel that is empty or gone is exactly what is
        # needed for channels that changed while the bot was offline.
        for channel in await self._repository.list_open():
            try:
                await self._close_empty_channel.execute(channel.channel_id)
            except Exception:
                # Carry on, so one failing channel does not stop the others.
                log.exception("Could not reconcile channel %s", channel.channel_id)
