"""Feature 9: the host lifts a mute they applied."""

from bot.core.domain.errors import GuestNotInChannel, NotMutedByHost
from bot.core.ports.driven.channel_repository import ChannelRepository
from bot.core.ports.driven.muted_guests import MutedGuests
from bot.core.ports.driven.voice_platform import VoicePlatform
from bot.core.ports.driving.commands.host_controls import GuestActionRequest, UnmuteGuestUseCase
from bot.core.use_cases.host_access import require_guest, require_host


class UnmuteGuest(UnmuteGuestUseCase):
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
        # Only mutes applied in this channel can be lifted, so a host cannot
        # undo a mute that a moderator applied.
        if await self._muted_guests.channel_of(request.guest_id) != channel.channel_id:
            raise NotMutedByHost
        unmuted = await self._platform.set_server_mute(
            guild_id=channel.guild_id, member_id=request.guest_id, muted=False
        )
        if not unmuted:
            # They disconnected in the meantime. Keep the record, so the mute
            # is lifted when they next join voice (see release_mute).
            raise GuestNotInChannel
        await self._muted_guests.remove(request.guest_id)
