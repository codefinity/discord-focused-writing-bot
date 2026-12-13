"""Lifts the bot's server mute once a guest is outside the channel they were muted in."""

from bot.core.ports.driven.muted_guests import MutedGuests
from bot.core.ports.driven.voice_platform import VoicePlatform
from bot.core.ports.driving.commands.housekeeping import ReleaseMuteRequest, ReleaseMuteUseCase


class ReleaseMute(ReleaseMuteUseCase):
    def __init__(self, *, platform: VoicePlatform, muted_guests: MutedGuests) -> None:
        self._platform = platform
        self._muted_guests = muted_guests

    async def execute(self, request: ReleaseMuteRequest) -> None:
        muted_in = await self._muted_guests.channel_of(request.member_id)
        if muted_in is None or request.channel_id == muted_in:
            return
        if request.channel_id is None:
            # Discord only lets the bot unmute members who are in voice. Keep
            # the record and lift the mute when they next join a channel.
            return
        unmuted = await self._platform.set_server_mute(
            guild_id=request.guild_id, member_id=request.member_id, muted=False
        )
        if unmuted:
            await self._muted_guests.remove(request.member_id)
