"""Feature 11: the host hands the channel over to a guest, who becomes its host."""

from bot.core.domain.errors import (
    CannotTransferToBot,
    GuestHostsAnotherChannel,
    GuestNotInChannel,
    NotATempChannel,
)
from bot.core.ports.driven.channel_repository import ChannelRepository
from bot.core.ports.driven.muted_guests import MutedGuests
from bot.core.ports.driven.voice_platform import VoicePlatform
from bot.core.ports.driving.commands.host_controls import (
    GuestActionRequest,
    TransferOwnershipUseCase,
)
from bot.core.use_cases.empty_channels import close_if_empty
from bot.core.use_cases.host_access import require_guest, require_host


class TransferOwnership(TransferOwnershipUseCase):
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
        state = await self._platform.get_channel_state(channel.channel_id)
        if state is None:
            raise NotATempChannel  # Deleted in Discord, and its end not recorded yet.
        guest = next((m for m in state.members if m.member_id == request.guest_id), None)
        if guest is None:
            raise GuestNotInChannel
        if guest.is_bot:
            raise CannotTransferToBot

        # A member hosts one channel at a time, the same rule as CreateChannel's:
        # a channel of theirs that is empty or gone is closed, so it does not
        # stop them.
        hosted = await self._repository.get_open_hosted_by(request.guest_id)
        if hosted is not None and not await close_if_empty(
            self._platform, self._repository, hosted.channel_id
        ):
            raise GuestHostsAnotherChannel(hosted.channel_id)

        # Discord first: it is the step that may refuse (TryAgainLater), and
        # nothing has changed if it does.
        await self._platform.hand_over_lock(
            channel_id=channel.channel_id, old_host_id=channel.host_id, new_host_id=request.guest_id
        )
        await self._repository.set_host(channel.channel_id, request.guest_id)

        # A host cannot unmute themselves (CannotTargetHost), so lift a mute
        # the bot put on the new host in this channel. A moderator's stays.
        if await self._muted_guests.channel_of(request.guest_id) == channel.channel_id:
            unmuted = await self._platform.set_server_mute(
                guild_id=channel.guild_id, member_id=request.guest_id, muted=False
            )
            if unmuted:
                await self._muted_guests.remove(request.guest_id)
