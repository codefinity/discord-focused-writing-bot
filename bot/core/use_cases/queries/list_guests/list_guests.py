"""Features 5, 8, 9 and 11: the guests the host can pick to kick, mute, unmute or make the host."""

from bot.core.domain.errors import NotATempChannel
from bot.core.ports.driven.channel_repository import ChannelRepository
from bot.core.ports.driven.muted_guests import MutedGuests
from bot.core.ports.driven.voice_platform import VoiceMember, VoicePlatform
from bot.core.ports.driving.queries.host_controls import (
    Guest,
    GuestAction,
    ListGuestsRequest,
    ListGuestsUseCase,
)
from bot.core.use_cases.host_access import require_host


class ListGuests(ListGuestsUseCase):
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

    async def execute(self, request: ListGuestsRequest) -> list[Guest]:
        channel = await require_host(self._repository, request.channel_id, request.actor_id)
        state = await self._platform.get_channel_state(channel.channel_id)
        if state is None:
            raise NotATempChannel  # Deleted, and its end not recorded yet.

        guests = [
            member
            for member in state.members
            if member.member_id != channel.host_id
            and await self._can_pick(member, request.action, channel.channel_id)
        ]
        guests.sort(key=lambda member: member.display_name.casefold())
        return [Guest(member_id=m.member_id, display_name=m.display_name) for m in guests]

    async def _can_pick(self, member: VoiceMember, action: GuestAction, channel_id: int) -> bool:
        match action:
            case GuestAction.KICK:
                return True
            case GuestAction.MUTE:
                return not member.server_muted
            case GuestAction.UNMUTE:
                # The same rule as UnmuteGuest: only mutes applied in this
                # channel, so a moderator's mute is not offered.
                muted_in = await self._muted_guests.channel_of(member.member_id)
                return member.server_muted and muted_in == channel_id
            case GuestAction.TRANSFER:
                # The same rule as TransferOwnership: a bot cannot use the controls.
                return not member.is_bot
