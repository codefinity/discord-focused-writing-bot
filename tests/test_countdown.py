"""The countdown drawn in the naming prompt (feature 1g)."""

from datetime import UTC, datetime, timedelta

import discord
import pytest

from bot.adapters.driving.discord.ui.create_channel import naming_prompt_embed

DEADLINE = datetime(2026, 12, 13, 12, 0, tzinfo=UTC)
GREEN, YELLOW, RED, EMPTY = "🟩", "🟨", "🟥", "⬛"


def draw(seconds_left: float) -> tuple[str, discord.Colour]:
    embed = naming_prompt_embed(DEADLINE, DEADLINE - timedelta(seconds=seconds_left))
    [field] = embed.fields
    return field.value, embed.colour


@pytest.mark.parametrize(
    ("seconds_left", "bar", "clock", "colour"),
    [
        (120, GREEN * 10, "2:00", discord.Colour.green()),
        (115, GREEN * 10, "1:55", discord.Colour.green()),
        (65, GREEN * 6 + EMPTY * 4, "1:05", discord.Colour.green()),
        (60, YELLOW * 5 + EMPTY * 5, "1:00", discord.Colour.gold()),
        (25, YELLOW * 3 + EMPTY * 7, "0:25", discord.Colour.gold()),
        (20, RED * 2 + EMPTY * 8, "0:20", discord.Colour.red()),
        (5, RED + EMPTY * 9, "0:05", discord.Colour.red()),
        (0, EMPTY * 10, "0:00", discord.Colour.red()),
    ],
)
def test_the_bar_shrinks_and_changes_colour_as_time_runs_out(seconds_left, bar, clock, colour):
    assert draw(seconds_left) == (f"{bar}  **{clock}**", colour)


def test_a_part_second_left_shows_as_a_whole_second():
    assert draw(4.2)[0].endswith("**0:05**")


def test_a_late_redraw_shows_no_time_left():
    assert draw(-3)[0] == f"{EMPTY * 10}  **0:00**"
