"""The bars drawn in the naming prompt's countdown (feature 1g) and in each member's pomodoro timer (feature 10)."""

import math
from datetime import timedelta

import discord

COUNTDOWN_BAR_LENGTH = 10  # squares
EMPTY_SQUARE = "\N{BLACK LARGE SQUARE}"


def countdown_bar(share_left: float) -> tuple[str, discord.Colour]:
    """A bar of squares for the share of the time left (1.0 at the start, 0.0 at the end), and its colour.

    The bar shrinks as the time runs out, and is green, then yellow from half
    the time left, then red below a fifth. The colour is the embed's.
    """
    share_left = max(share_left, 0.0)
    if share_left > 0.5:
        square, colour = "\N{LARGE GREEN SQUARE}", discord.Colour.green()
    elif share_left > 0.2:
        square, colour = "\N{LARGE YELLOW SQUARE}", discord.Colour.gold()
    else:
        square, colour = "\N{LARGE RED SQUARE}", discord.Colour.red()
    return _bar(share_left, square), colour


def break_bar(share_left: float) -> str:
    """A blue bar for a break, which shrinks like countdown_bar's but keeps its colour."""
    return _bar(max(share_left, 0.0), "\N{LARGE BLUE SQUARE}")


def progress_bar(share_done: float) -> str:
    """A purple bar that fills up as the share done grows (0.0 to 1.0).

    A square fills only once its whole tenth is done, so the bar is full only
    at the end.
    """
    filled = min(math.floor(max(share_done, 0.0) * COUNTDOWN_BAR_LENGTH), COUNTDOWN_BAR_LENGTH)
    return "\N{LARGE PURPLE SQUARE}" * filled + EMPTY_SQUARE * (COUNTDOWN_BAR_LENGTH - filled)


def _bar(share_left: float, square: str) -> str:
    filled = min(math.ceil(share_left * COUNTDOWN_BAR_LENGTH), COUNTDOWN_BAR_LENGTH)
    return square * filled + EMPTY_SQUARE * (COUNTDOWN_BAR_LENGTH - filled)


def minutes_label(minutes: int) -> str:
    """A whole number of minutes, such as "25 min", "2 h" or "1 h 30 min"."""
    hours, rest = divmod(minutes, 60)
    if not hours:
        return f"{rest} min"
    return f"{hours} h" + (f" {rest} min" if rest else "")


def hours_and_minutes(duration: timedelta, *, round_up: bool = True) -> str:
    """A duration in hours and minutes, such as "1 h 45 min", "2 h 0 min" or "0 h 5 min".

    By default a part of a minute counts as a whole one, so a countdown
    reaches 0 only at its end. Time done is rounded down instead, so it
    reaches the total only at the end.
    """
    seconds = max(duration.total_seconds(), 0)
    whole_minutes = math.ceil(seconds / 60) if round_up else math.floor(seconds / 60)
    hours, minutes = divmod(whole_minutes, 60)
    return f"{hours} h {minutes} min"
