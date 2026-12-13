"""Feature 8: the host server-mutes a guest.

The mute is lifted when the guest leaves the channel (see release_mute).
"""

from bot.core.domain.errors import GuestNotInChannel
from bot.core.ports.driven.channel_repository import ChannelRepository
from bot.core.ports.driven.muted_guests import MutedGuests
from bot.core.ports.driven.voice_platform import VoicePlatform
from bot.core.ports.driving.commands.host_controls import GuestActionRequest, MuteGuestUseCase
from bot.core.use_cases.host_access import require_guest, require_host


class MuteGuest(MuteGuestUseCase):
    def __init__(
        self,
        *,
        platform: VoicePlatform,
        repository: ChannelRepository,
        muted_guests: MutedGuests,
    ) -> None:
        self._platform = platform
        self._repository = repository
        self._muted_guests = muted_guests

    async def execute(self, request: GuestActionRequest) -> None:
        channel = await require_host(self._repository, request.channel_id, request.actor_id)
        await require_guest(self._platform, channel, request.guest_id)
        muted = await self._platform.set_server_mute(
            guild_id=channel.guild_id, member_id=request.guest_id, muted=True
        )
        if not muted:
            raise GuestNotInChannel  # They disconnected in the meantime.
        await self._muted_guests.add(request.guest_id, channel.channel_id)
