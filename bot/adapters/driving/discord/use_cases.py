"""The use cases the Discord adapter calls, each typed by its driving port.

main.py builds the implementations and hands them to the client. Commands
change something; queries only read.
"""

from dataclasses import dataclass

from bot.core.ports.driving.commands.coworking import (
    AddPomodoroTimeUseCase,
    DeleteAbandonedPomodoroUseCase,
    DeleteChannelPomodorosUseCase,
    DeletePomodoroUseCase,
    StartPomodoroUseCase,
)
from bot.core.ports.driving.commands.create_channel import (
    CloseChannelUseCase,
    CreateChannelUseCase,
    SetNameAndLimitUseCase,
)
from bot.core.ports.driving.commands.host_controls import (
    KickGuestUseCase,
    LockChannelUseCase,
    MuteGuestUseCase,
    RenameChannelUseCase,
    SetUserLimitUseCase,
    TransferOwnershipUseCase,
    UnlockChannelUseCase,
    UnmuteGuestUseCase,
)
from bot.core.ports.driving.commands.housekeeping import (
    CloseEmptyChannelUseCase,
    CloseUnnamedChannelUseCase,
    EndDeletedChannelUseCase,
    ReconcileUseCase,
    ReleaseMuteUseCase,
)
from bot.core.ports.driving.queries.coworking import (
    GetPomodoroUseCase,
    ShouldOfferCoworkingUseCase,
)
from bot.core.ports.driving.queries.host_controls import (
    GetHostedChannelUseCase,
    ListGuestsUseCase,
)


@dataclass(frozen=True)
class UseCases:
    # --- Commands ---
    # Feature 1
    create_channel: CreateChannelUseCase
    set_name_and_limit: SetNameAndLimitUseCase
    close_channel: CloseChannelUseCase  # the naming prompt's End Writing button
    # Features 3 to 11
    rename_channel: RenameChannelUseCase
    set_user_limit: SetUserLimitUseCase
    kick_guest: KickGuestUseCase
    lock_channel: LockChannelUseCase
    unlock_channel: UnlockChannelUseCase
    mute_guest: MuteGuestUseCase
    unmute_guest: UnmuteGuestUseCase
    transfer_ownership: TransferOwnershipUseCase
    # Feature 10: each member's own pomodoro timer
    start_pomodoro: StartPomodoroUseCase
    add_pomodoro_time: AddPomodoroTimeUseCase
    delete_pomodoro: DeletePomodoroUseCase
    delete_abandoned_pomodoro: DeleteAbandonedPomodoroUseCase  # when its member has been away 5 minutes
    delete_channel_pomodoros: DeleteChannelPomodorosUseCase  # when their channel is deleted
    # Feature 2 and other housekeeping
    close_empty_channel: CloseEmptyChannelUseCase
    close_unnamed_channel: CloseUnnamedChannelUseCase
    end_deleted_channel: EndDeletedChannelUseCase
    reconcile: ReconcileUseCase
    release_mute: ReleaseMuteUseCase

    # --- Queries ---
    # Features 1, 3 to 9 and 11: what the popups and the control panel's lists show
    get_hosted_channel: GetHostedChannelUseCase
    list_guests: ListGuestsUseCase
    # Feature 10: each member's own pomodoro timer
    should_offer_coworking: ShouldOfferCoworkingUseCase
    get_pomodoro: GetPomodoroUseCase
