"""The popups for naming the channel (feature 1e) and setting the limit (feature 4), and the control panel."""

import asyncio
from collections.abc import Callable

import discord

from bot.adapters.driving.discord.ui.create_channel import NameAndLimitModal
from bot.adapters.driving.discord.ui.host_controls import HostControlsView, UserLimitModal


def build[T](make: Callable[[], T]) -> T:
    async def run() -> T:
        return make()  # discord.py needs a running event loop for this

    return asyncio.run(run())


def chosen(select: discord.ui.Select) -> list[str]:
    return [option.value for option in select.options if option.default]


def label_texts(modal: discord.ui.Modal) -> list[str]:
    return [item.text for item in modal.children if isinstance(item, discord.ui.Label)]


def test_offers_a_user_limit_from_2_to_5_with_2_chosen():
    select = build(NameAndLimitModal).user_limit

    assert [option.value for option in select.options] == ["2", "3", "4", "5"]
    assert chosen(select) == ["2"]
    assert select.required
    assert (select.min_values, select.max_values) == (1, 1)


def test_set_limit_offers_2_to_5_with_the_current_limit_chosen():
    select = build(lambda: UserLimitModal(current_limit=4)).user_limit

    assert [option.value for option in select.options] == ["2", "3", "4", "5"]
    assert chosen(select) == ["4"]
    assert select.required


def test_set_limit_chooses_nothing_when_the_current_limit_is_outside_2_to_5():
    # For example, an admin set the limit in Discord.
    assert chosen(build(lambda: UserLimitModal(current_limit=10)).user_limit) == []


def test_the_naming_popup_asks_for_the_name_then_the_user_limit_and_no_topic():
    assert label_texts(build(NameAndLimitModal)) == ["Channel name", "User limit"]


def test_transfer_ownership_is_last_with_the_guest_buttons():
    buttons = [item for item in build(HostControlsView).children if isinstance(item, discord.ui.Button)]
    last_row = [button.label for button in buttons if button.row == buttons[-1].row]

    assert last_row == ["Kick", "Mute", "Unmute", "Transfer Ownership"]


def test_the_panel_has_no_button_to_end_the_channel():
    # The user's choice: only the naming prompt has End Writing.
    labels = [item.label for item in build(HostControlsView).children if isinstance(item, discord.ui.Button)]

    assert "End Writing" not in labels


def test_the_panel_has_no_start_co_working_button():
    # Everyone starts their own timer from the message posted when they join.
    labels = [item.label for item in build(HostControlsView).children if isinstance(item, discord.ui.Button)]

    assert "Start Co-Working" not in labels
