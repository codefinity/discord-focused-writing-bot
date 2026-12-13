"""Feature 10 in Discord: the co-working message, its popups, and each member's own timer."""

import asyncio
import re
from datetime import UTC, datetime, timedelta
from dataclasses import replace
from types import SimpleNamespace

import discord
import pytest

from bot.adapters.driving.discord.client import TempVoiceClient
from bot.adapters.driving.discord.ui import coworking
from bot.adapters.driving.discord.ui.coworking import (
    ALREADY_RUNNING,
    AddTimeModal,
    LongSprintButton,
    PomodoroButton,
    PomodoroModal,
    PomodoroTimerView,
    ShowTimerButton,
    SprintModal,
    DELETED_WHILE_AWAY,
    DELETED_WITH_CHANNEL,
    coworking_offer_embed,
    deleted_embed,
    minutes_label,
    not_yours,
    offer_view,
    phase_change,
    pomodoro_embed,
    redraw_pomodoro,
)
from bot.adapters.driving.discord.ui.messages import explain
from bot.core.domain.errors import InvalidAddedTime, NoPomodoroRunning, NotInCoworkingChannel
from bot.core.domain.pomodoro import PomodoroTimer
from bot.core.ports.driving.queries.coworking import GetPomodoroRequest, PomodoroPlan
from bot.core.use_cases.commands.add_pomodoro_time import AddPomodoroTime
from bot.core.use_cases.commands.delete_abandoned_pomodoro import DeleteAbandonedPomodoro
from bot.core.use_cases.commands.delete_channel_pomodoros import DeleteChannelPomodoros
from bot.core.use_cases.commands.delete_pomodoro import DeletePomodoro
from bot.core.use_cases.commands.start_pomodoro import StartPomodoro
from bot.core.use_cases.queries.get_pomodoro import GetPomodoro
from tests.fakes import FakePlatform, FakePomodoroTimers

START = datetime(2026, 12, 13, 14, 0, tzinfo=UTC)
MEMBER_ID = 200
OTHER_MEMBER_ID = 201
CHANNEL_ID = 600
READY = [
    ("Pomodoro", "tempvoice:pomodoro:start:200", False),
    ("Long Sprint", "tempvoice:pomodoro:sprint:200", False),
]
RUNNING = [
    ("Pomodoro", "tempvoice:pomodoro:start:200", True),
    ("Long Sprint", "tempvoice:pomodoro:sprint:200", True),
    ("Show my timer", "tempvoice:pomodoro:show:200", False),
]
SPRINT = {"work": None, "rest": None}
GREEN, BLUE, PURPLE, EMPTY = "🟩", "🟦", "🟪", "⬛"


def build(make):
    async def run():
        return make()  # discord.py needs a running event loop for this

    return asyncio.run(run())


def timer(committed=120, work=25, rest=5) -> PomodoroTimer:
    """A timer the member started at START."""
    return PomodoroTimer(
        member_id=MEMBER_ID,
        channel_id=CHANNEL_ID,
        started_at=START,
        committed_minutes=committed,
        work_minutes=work,
        break_minutes=rest,
    )


def plan(committed=120, work=25, rest=5) -> PomodoroPlan:
    timers = FakePomodoroTimers()
    asyncio.run(timers.save(timer(committed, work, rest)))
    pomodoro = asyncio.run(GetPomodoro(pomodoro_timers=timers).execute(GetPomodoroRequest(member_id=MEMBER_ID)))
    assert pomodoro is not None
    return pomodoro


def at(minutes: float) -> datetime:
    return START + timedelta(minutes=minutes)


def tag(moment: datetime, style: str) -> str:
    return f"<t:{int(moment.timestamp())}:{style}>"


# --- The message and the popup ------------------------------------------------


def buttons(view: discord.ui.View) -> list[tuple[str, str, bool]]:
    """Each of the message's buttons as (label, custom ID, disabled)."""
    return [(child.item.label, child.item.custom_id, child.item.disabled) for child in view.children]


def test_the_message_mentions_the_member_and_has_their_start_button():
    view = build(lambda: offer_view(MEMBER_ID, running=False))

    assert coworking_offer_embed().description.startswith("Click **Pomodoro**")
    assert "**Long Sprint**" in coworking_offer_embed().description
    assert buttons(view) == READY
    assert view.children[0].item.style is discord.ButtonStyle.success
    assert view.children[1].item.style is discord.ButtonStyle.success


def test_while_their_timer_runs_start_is_disabled_and_show_my_timer_appears():
    view = build(lambda: offer_view(MEMBER_ID, running=True))

    assert buttons(view) == RUNNING
    assert view.children[2].item.style is discord.ButtonStyle.secondary


@pytest.mark.parametrize("button_class", [PomodoroButton, LongSprintButton, ShowTimerButton])
def test_each_button_knows_whose_it_is(button_class):
    item = button_class(MEMBER_ID)
    match = re.fullmatch(button_class.__discord_ui_compiled_template__, item.custom_id)

    rebuilt = asyncio.run(button_class.from_custom_id(None, item.item, match))  # type: ignore[arg-type]

    assert rebuilt.member_id == MEMBER_ID


@pytest.mark.parametrize("custom_id", ["tempvoice:pomodoro:refresh", "tempvoice:pomodoro:add", "tempvoice:pomodoro"])
def test_the_buttons_templates_catch_no_other_button(custom_id):
    for button_class in (PomodoroButton, LongSprintButton, ShowTimerButton):
        assert not re.fullmatch(button_class.__discord_ui_compiled_template__, custom_id)


def test_each_button_template_catches_only_its_own_button():
    classes = (PomodoroButton, LongSprintButton, ShowTimerButton)
    for button_class in classes:
        for other in classes:
            caught = re.fullmatch(button_class.__discord_ui_compiled_template__, other(MEMBER_ID).custom_id)
            assert bool(caught) == (button_class is other)


def test_the_popup_asks_for_the_committed_time_the_work_and_the_break():
    popup = build(PomodoroModal)

    labels = [item.text for item in popup.children if isinstance(item, discord.ui.Label)]
    assert labels == ["Time committed for work", "Work duration", "Break duration"]


def test_the_popup_offers_round_choices_and_starts_with_2_hours_of_25_and_5_minutes():
    popup = build(PomodoroModal)

    def values(select):
        return [int(option.value) for option in select.options]

    def chosen(select):
        return [option.label for option in select.options if option.default]

    assert values(popup.committed) == list(range(30, 721, 30))
    assert values(popup.work) == [15, 20, 25, 30, 35, 40, 45, 50, 55, 60, 75, 90]
    assert values(popup.rest) == [5, 10, 15, 20, 25, 30]
    assert (chosen(popup.committed), chosen(popup.work), chosen(popup.rest)) == (["2 h"], ["25 min"], ["5 min"])
    assert all(len(select.options) <= 25 for select in (popup.committed, popup.work, popup.rest))


def test_the_sprint_popup_asks_only_for_its_length_and_starts_with_2_hours():
    popup = build(SprintModal)

    labels = [item.text for item in popup.children if isinstance(item, discord.ui.Label)]
    assert labels == ["Sprint length"]
    assert [int(option.value) for option in popup.committed.options] == list(range(30, 721, 30))
    assert [option.label for option in popup.committed.options if option.default] == ["2 h"]
    assert len(popup.committed.options) <= 25


@pytest.mark.parametrize(("minutes", "label"), [(5, "5 min"), (60, "1 h"), (90, "1 h 30 min"), (720, "12 h")])
def test_choices_read_in_hours_and_minutes(minutes, label):
    assert minutes_label(minutes) == label


# --- The timer ----------------------------------------------------------------


def test_a_work_period_shows_its_bar_its_end_and_what_comes_next():
    embed = pomodoro_embed(plan(), at(0))
    [time_left, progress, session] = embed.fields

    assert embed.title == "🍅 Work 1 of 5"
    assert embed.description == f"Until {tag(at(25), 't')} ({tag(at(25), 'R')})\nNext: ☕ a 5 min break"
    assert time_left.value == f"{GREEN * 10}  **0 h 25 min**"
    assert (progress.name, progress.value) == ("Total progress", f"{EMPTY * 10}  **0 h 0 min of 2 h** (0%)")
    assert embed.colour == discord.Colour.green()
    assert session.value == (
        "2 h of work, in work periods of 25 min with 5 min breaks. "
        f"You'll be done at {tag(at(140), 't')} ({tag(at(140), 'R')}).\n"
        "I'll ping you in this channel when each work period or break ends. "
        "If you're out of the voice channel for 5 min, I'll delete the timer."
    )
    assert embed.footer.text is None


def test_a_break_shows_a_blue_bar():
    embed = pomodoro_embed(plan(), at(27))

    assert embed.title == "☕ Break 1 of 4"
    assert embed.fields[0].value == f"{BLUE * 6}{EMPTY * 4}  **0 h 3 min**"
    assert embed.colour == discord.Colour.blue()
    assert embed.description.endswith("Next: 🍅 work 2 of 5")
    # The break does not add to the work done.
    assert embed.fields[1].value == f"{PURPLE * 2}{EMPTY * 8}  **0 h 25 min of 2 h** (20%)"


def test_total_progress_rounds_down_so_it_is_full_only_at_the_end():
    [_, progress, _] = pomodoro_embed(plan(), at(139.9)).fields

    assert progress.value == f"{PURPLE * 9}{EMPTY}  **1 h 59 min of 2 h** (99%)"


def test_the_last_work_period_says_what_is_next_is_the_end():
    assert pomodoro_embed(plan(), at(130)).description.endswith("Next: you're done!")


def test_a_sprint_shows_one_bar_to_its_end_and_no_breaks():
    embed = pomodoro_embed(plan(**SPRINT), at(60))
    # No Total progress bar: it would only mirror the time left.
    [time_left, session] = embed.fields

    assert embed.title == "🏃 Long sprint"
    assert embed.description == f"Until {tag(at(120), 't')} ({tag(at(120), 'R')})\nNext: you're done!"
    assert (time_left.name, time_left.value) == ("Time left", f"{'🟨' * 5}{EMPTY * 5}  **1 h 0 min**")  # yellow from half
    assert embed.colour == discord.Colour.gold()
    assert session.value == (
        "2 h of work in one long sprint, without breaks. "
        f"You'll be done at {tag(at(120), 't')} ({tag(at(120), 'R')}).\n"
        "I'll ping you in this channel when it ends. "
        "If you're out of the voice channel for 5 min, I'll delete the timer."
    )


def test_a_finished_sprint_says_the_work_is_done():
    assert pomodoro_embed(plan(**SPRINT), at(120)).title == "🎉 Done!"


def test_the_bot_tells_the_member_only_when_their_sprint_ends():
    sprint = plan(**SPRINT)

    assert [phase.ends_at for phase in sprint.phases] == [at(120)]
    assert phase_change("<@200>", sprint, at(120)) == "<@200>, 🎉 you've done your 2 h of work. Well done!"


def test_the_timer_says_when_the_work_is_done():
    embed = pomodoro_embed(plan(), at(140))

    assert embed.title == "🎉 Done!"
    assert embed.description == f"You did your 2 h of work. You finished at {tag(at(140), 't')}."
    [progress] = embed.fields
    assert progress.value == f"{PURPLE * 10}  **2 h 0 min of 2 h** (100%)"


def test_a_paused_timer_says_so_and_how_to_refresh_it():
    assert "Click Refresh" in pomodoro_embed(plan(), at(14), paused=True).footer.text


def test_the_timer_has_refresh_add_time_and_delete_buttons():
    timer_buttons = build(PomodoroTimerView).children

    assert [(button.label, button.custom_id) for button in timer_buttons] == [
        ("Refresh", "tempvoice:pomodoro:refresh"),
        ("Add time", "tempvoice:pomodoro:add"),
        ("Delete timer", "tempvoice:pomodoro:delete"),
    ]
    assert timer_buttons[2].style is discord.ButtonStyle.danger


@pytest.mark.parametrize(
    ("why", "reason"),
    [
        (None, "You deleted it."),
        (DELETED_WHILE_AWAY, "You were out of its voice channel for 5 min, so I deleted it."),
        (DELETED_WITH_CHANNEL, "Its voice channel was deleted, so I deleted it too."),
    ],
)
def test_a_deleted_timer_says_why_and_how_to_start_again(why, reason):
    embed = deleted_embed() if why is None else deleted_embed(why)

    assert embed.title == "\N{WASTEBASKET} Timer deleted"
    assert embed.description == f"{reason} Click **Pomodoro** or **Long Sprint** to start a new one."


@pytest.mark.parametrize(
    ("minutes", "message"),
    [
        (25, f"<@200>, ☕ work 1 of 5 is done. Take a 5 min break, until {tag(at(30), 't')}."),
        (30, f"<@200>, 🍅 break's over. Work 2 of 5 starts now, until {tag(at(55), 't')}."),
        (140, "<@200>, 🎉 you've done your 2 h of work. Well done!"),
    ],
)
def test_the_bot_tells_the_member_when_each_work_period_and_break_ends(minutes, message):
    assert phase_change("<@200>", plan(), at(minutes)) == message


def test_the_add_time_popup_asks_for_hours_and_minutes_and_starts_with_30_minutes():
    popup = build(lambda: AddTimeModal(10 * 60))

    labels = [item.text for item in popup.children if isinstance(item, discord.ui.Label)]
    assert labels == ["Hours to add", "Minutes to add"]
    assert [option.label for option in popup.hours.options] == [f"{hours} h" for hours in range(11)]
    assert [int(option.value) for option in popup.minutes.options] == list(range(0, 60, 5))
    assert [option.label for option in popup.hours.options if option.default] == ["0 h"]
    assert [option.label for option in popup.minutes.options if option.default] == ["30 min"]


def test_the_add_time_popup_offers_no_more_hours_than_the_timer_can_take():
    popup = build(lambda: AddTimeModal(90))

    assert [int(option.value) for option in popup.hours.options] == [0, 1]


# --- Redrawing the timer ------------------------------------------------------


class Interaction:
    """The click a timer was shown in reply to. Records the bot's edits to that reply."""

    def __init__(self, *, created_at: datetime = START, user_id: int = 200, gone: bool = False) -> None:
        self.created_at = created_at
        self.user = SimpleNamespace(id=user_id)
        self.edits: list[discord.Embed] = []
        self._gone = gone

    async def edit_original_response(self, *, embed: discord.Embed, **_) -> None:
        if self._gone:
            raise discord.NotFound(SimpleNamespace(status=404, reason="Not Found"), "Unknown Message")
        self.edits.append(embed)


@pytest.fixture
def clock(monkeypatch):
    """A clock that starts with the click, and that asyncio.sleep moves on."""
    now = [START]

    async def sleep(seconds: float) -> None:
        now[0] += timedelta(seconds=seconds)

    monkeypatch.setattr(coworking.discord.utils, "utcnow", lambda: now[0])
    monkeypatch.setattr(coworking.asyncio, "sleep", sleep)
    return now


def clocks(edits: list[discord.Embed]) -> list[str]:
    return [embed.title if embed.title == "🎉 Done!" else embed.fields[0].value.split("**")[1] for embed in edits]


def test_redraws_every_minute_then_says_it_stopped_before_discord_stops_it(clock):
    interaction = Interaction()

    asyncio.run(redraw_pomodoro(interaction, plan()))  # type: ignore[arg-type]

    assert clocks(interaction.edits) == [f"0 h {25 - minute} min" for minute in range(1, 15)]
    assert [embed.footer.text is not None for embed in interaction.edits] == [False] * 13 + [True]
    assert clock[0] == at(14)


def test_redraws_at_the_switch_to_a_break(clock):
    clock[0] = at(20)
    interaction = Interaction(created_at=at(20))

    asyncio.run(redraw_pomodoro(interaction, plan()))  # type: ignore[arg-type]

    titles = [embed.title for embed in interaction.edits]
    assert titles[:5] == ["🍅 Work 1 of 5"] * 4 + ["☕ Break 1 of 4"]  # at 21 to 24, then 25


def test_stops_once_the_work_is_done(clock):
    interaction = Interaction()

    asyncio.run(redraw_pomodoro(interaction, plan(committed=5, work=5)))  # type: ignore[arg-type]

    assert clocks(interaction.edits) == ["0 h 4 min", "0 h 3 min", "0 h 2 min", "0 h 1 min", "🎉 Done!"]
    assert clock[0] == at(5)


def test_stops_when_the_reply_is_gone(clock):
    asyncio.run(redraw_pomodoro(Interaction(gone=True), plan()))  # type: ignore[arg-type]

    assert clock[0] == at(1)  # one try, then it stopped


# --- Clicks: one timer per member, and adding time -----------------------------


class Response:
    """Records how the bot answered a click."""

    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def is_done(self) -> bool:
        return bool(self.calls)

    async def send_modal(self, modal) -> None:
        self.calls.append(("popup", modal))

    async def send_message(self, content=None, **message) -> None:
        self.calls.append(("message", content, message))

    async def edit_message(self, **message) -> None:
        self.calls.append(("edit", message))


class Followup:
    def __init__(self, response: Response) -> None:
        self._response = response

    async def send(self, content, **message) -> None:
        self._response.calls.append(("followup", content, message))


class OfferMessage:
    """The member's co-working message. Records the buttons the bot gives it."""

    def __init__(self, *, gone: bool = False) -> None:
        self.id = 900
        self.views: list[discord.ui.View] = []
        self._gone = gone

    async def edit(self, *, view) -> None:
        if self._gone:
            raise discord.NotFound(SimpleNamespace(status=404, reason="Not Found"), "Unknown Message")
        self.views.append(view)


def in_voice(*member_ids: int) -> FakePlatform:
    """Discord, with these members in the voice channel CHANNEL_ID."""
    platform = FakePlatform()
    platform.channels[CHANNEL_ID] = {"name": "Chill room", "user_limit": 5, "locked": False}
    for member_id in member_ids:
        platform.voice[member_id] = CHANNEL_ID
    return platform


class Client:
    """The use cases a click reaches, with the member's timers, and what the bot then does in the background."""

    def __init__(self, timers: FakePomodoroTimers, platform: FakePlatform) -> None:
        self.use_cases = SimpleNamespace(
            start_pomodoro=StartPomodoro(pomodoro_timers=timers, platform=platform),
            add_pomodoro_time=AddPomodoroTime(pomodoro_timers=timers),
            delete_pomodoro=DeletePomodoro(pomodoro_timers=timers),
            get_pomodoro=GetPomodoro(pomodoro_timers=timers),
        )
        self.redrawn: list[PomodoroPlan] = []
        self.tracked: list[tuple[int, OfferMessage]] = []
        self.followed: list[int] = []
        self.deleted: list[int] = []

    def start_redrawing(self, interaction, plan) -> None:
        self.redrawn.append(plan)

    def track_offer(self, member_id, message) -> None:
        self.tracked.append((member_id, message))

    def follow_pomodoro(self, member_id, plan) -> None:
        self.followed.append(member_id)

    async def pomodoro_deleted(self, member_id) -> None:
        self.deleted.append(member_id)


def clicker(timers: FakePomodoroTimers, *, user_id: int = MEMBER_ID, in_channel: bool = True) -> SimpleNamespace:
    """A click by the member (or another), in the voice channel's text chat: on their co-working message, or their timer."""
    response = Response()
    return SimpleNamespace(
        user=SimpleNamespace(id=user_id),
        channel_id=CHANNEL_ID,
        client=Client(timers, in_voice(user_id) if in_channel else in_voice()),
        response=response,
        followup=Followup(response),
        message=OfferMessage(),
    )


def run(interaction, act) -> None:
    """act(interaction) runs inside an event loop."""

    async def scenario():
        await act(interaction)

    asyncio.run(scenario())


def click(timers: FakePomodoroTimers, act, *, user_id: int = MEMBER_ID) -> tuple[list[tuple], list[PomodoroPlan]]:
    """The member clicks. Returns the answers and the redrawn timers."""
    interaction = clicker(timers, user_id=user_id)
    run(interaction, act)
    return interaction.response.calls, interaction.client.redrawn


def press(make_item):
    async def act(interaction):
        await make_item().callback(interaction)

    return act


def button(view_class, label):
    async def act(interaction):
        [found] = [item for item in view_class().children if item.label == label]
        await found.callback(interaction)

    return act


START_BUTTON = press(lambda: PomodoroButton(MEMBER_ID))
SPRINT_BUTTON = press(lambda: LongSprintButton(MEMBER_ID))
SHOW_BUTTON = press(lambda: ShowTimerButton(MEMBER_ID))


def submit(make_popup, **chosen):
    """Fill in a popup's selects (by attribute name) and submit it."""

    async def fill_in(interaction):
        popup = make_popup()
        for name, value in chosen.items():
            getattr(popup, name)._values = [str(value)]
        await popup.on_submit(interaction)

    return fill_in


@pytest.fixture
def timers() -> FakePomodoroTimers:
    return FakePomodoroTimers()


def test_start_opens_the_popup_for_a_member_without_a_timer(clock, timers):
    [(kind, popup)], _ = click(timers, START_BUTTON)

    assert (kind, type(popup)) == ("popup", PomodoroModal)


@pytest.mark.parametrize("act", [START_BUTTON, SPRINT_BUTTON, SHOW_BUTTON])
def test_only_the_member_the_message_mentions_can_use_its_buttons(clock, timers, act):
    timers.timers[MEMBER_ID] = timer()
    interaction = clicker(timers, user_id=OTHER_MEMBER_ID)

    run(interaction, act)

    assert interaction.response.calls == [("message", not_yours(MEMBER_ID), {"ephemeral": True})]
    assert interaction.message.views == [] and interaction.client.redrawn == []
    assert OTHER_MEMBER_ID not in timers.timers


def test_the_popup_starts_the_timer_shows_it_only_to_the_member_and_disables_start(clock, timers):
    interaction = clicker(timers)

    run(interaction, submit(PomodoroModal, committed=90, work=30, rest=10))

    [(kind, content, message)] = interaction.response.calls
    assert (kind, content, message["ephemeral"]) == ("message", None, True)
    assert message["embed"].title == "🍅 Work 1 of 3"
    assert isinstance(message["view"], PomodoroTimerView)
    assert timers.timers[MEMBER_ID] == PomodoroTimer(
        member_id=MEMBER_ID,
        channel_id=CHANNEL_ID,
        started_at=START,
        committed_minutes=90,
        work_minutes=30,
        break_minutes=10,
    )
    assert [pomodoro.committed_minutes for pomodoro in interaction.client.redrawn] == [90]
    # Their message: Pomodoro and Long Sprint disabled, Show my timer added, until the timer ends.
    assert [buttons(view) for view in interaction.message.views] == [RUNNING]
    assert interaction.client.tracked == [(MEMBER_ID, interaction.message)]
    # The bot tells them in the channel when each work period and break ends.
    assert interaction.client.followed == [MEMBER_ID]


def test_the_popup_refuses_a_member_who_is_not_in_the_voice_channel(clock, timers):
    interaction = clicker(timers, in_channel=False)

    run(interaction, submit(PomodoroModal, committed=90, work=30, rest=10))

    assert interaction.response.calls == [("message", explain(NotInCoworkingChannel()), {"ephemeral": True})]
    assert timers.timers == {} and interaction.message.views == []


def test_start_on_a_message_left_enabled_shows_the_running_timer_and_disables_it(clock, timers):
    # For example an older message of theirs, from before they started the timer.
    timers.timers[MEMBER_ID] = timer()
    clock[0] = at(30)
    interaction = clicker(timers)

    run(interaction, START_BUTTON)

    [(kind, content, message)] = interaction.response.calls
    assert (kind, content, message["ephemeral"]) == ("message", ALREADY_RUNNING, True)
    assert message["embed"].title == "🍅 Work 2 of 5"
    assert interaction.client.redrawn == [plan()]
    assert [buttons(view) for view in interaction.message.views] == [RUNNING]
    assert interaction.client.tracked == [(MEMBER_ID, interaction.message)]
    assert interaction.client.followed == []  # the bot follows it already


def test_start_opens_the_popup_again_once_the_timer_has_finished(clock, timers):
    timers.timers[MEMBER_ID] = timer()
    clock[0] = at(140)

    [(kind, popup)], _ = click(timers, START_BUTTON)

    assert (kind, type(popup)) == ("popup", PomodoroModal)


def test_long_sprint_opens_its_popup_for_a_member_without_a_timer(clock, timers):
    [(kind, popup)], _ = click(timers, SPRINT_BUTTON)

    assert (kind, type(popup)) == ("popup", SprintModal)


def test_the_sprint_popup_starts_a_sprint_shows_it_only_to_the_member_and_disables_start(clock, timers):
    interaction = clicker(timers)

    run(interaction, submit(SprintModal, committed=180))

    [(kind, content, message)] = interaction.response.calls
    assert (kind, content, message["ephemeral"]) == ("message", None, True)
    assert message["embed"].title == "🏃 Long sprint"
    assert isinstance(message["view"], PomodoroTimerView)  # Refresh, Add time and Delete timer, as for a pomodoro
    assert timers.timers[MEMBER_ID] == timer(180, **SPRINT)
    assert [buttons(view) for view in interaction.message.views] == [RUNNING]
    assert interaction.client.tracked == [(MEMBER_ID, interaction.message)]
    assert interaction.client.followed == [MEMBER_ID]  # the bot pings them when it ends


def test_the_sprint_popup_refuses_a_member_who_is_not_in_the_voice_channel(clock, timers):
    interaction = clicker(timers, in_channel=False)

    run(interaction, submit(SprintModal, committed=180))

    assert interaction.response.calls == [("message", explain(NotInCoworkingChannel()), {"ephemeral": True})]
    assert timers.timers == {} and interaction.message.views == []


@pytest.mark.parametrize("running", [{}, SPRINT], ids=["pomodoro running", "sprint running"])
def test_long_sprint_on_a_message_left_enabled_shows_the_running_timer_and_disables_it(clock, timers, running):
    # A member has one timer at a time, a pomodoro or a sprint.
    timers.timers[MEMBER_ID] = timer(**running)
    clock[0] = at(30)
    interaction = clicker(timers)

    run(interaction, SPRINT_BUTTON)

    [(kind, content, message)] = interaction.response.calls
    assert (kind, content, message["ephemeral"]) == ("message", ALREADY_RUNNING, True)
    assert message["embed"].title == ("🏃 Long sprint" if running else "🍅 Work 2 of 5")
    assert [buttons(view) for view in interaction.message.views] == [RUNNING]


def test_a_second_popup_shows_the_timer_the_first_one_started(clock, timers):
    # Two popups opened before either was submitted, for example on two devices.
    timers.timers[MEMBER_ID] = timer()
    interaction = clicker(timers)

    run(interaction, submit(PomodoroModal, committed=30, work=15, rest=5))

    [(_, content, _)] = interaction.response.calls
    assert content == ALREADY_RUNNING
    assert [buttons(view) for view in interaction.message.views] == [RUNNING]
    assert interaction.client.followed == []
    assert timers.timers[MEMBER_ID] == timer()


def test_show_my_timer_shows_the_running_timer_again(clock, timers):
    timers.timers[MEMBER_ID] = timer()
    clock[0] = at(30)

    [(kind, content, message)], redrawn = click(timers, SHOW_BUTTON)

    assert (kind, content, message["ephemeral"]) == ("message", None, True)
    assert message["embed"].title == "🍅 Work 2 of 5"
    assert isinstance(message["view"], PomodoroTimerView)
    assert redrawn == [plan()]


@pytest.mark.parametrize("lost", [False, True])
def test_show_my_timer_turns_start_back_on_once_there_is_no_running_timer(clock, timers, lost):
    # The bot missed the timer's end, for example because it restarted.
    if not lost:
        timers.timers[MEMBER_ID] = timer()
        clock[0] = at(140)

    calls, redrawn = click(timers, SHOW_BUTTON)

    [(first, edit), (second, content, message)] = calls
    assert (first, second) == ("edit", "followup")
    assert buttons(edit["view"]) == READY
    assert (content, message) == (explain(NoPomodoroRunning()), {"ephemeral": True})
    assert redrawn == []


def test_refresh_redraws_the_members_timer(clock, timers):
    timers.timers[MEMBER_ID] = timer()
    clock[0] = at(27)

    [(kind, message)], redrawn = click(timers, button(PomodoroTimerView, "Refresh"))

    assert kind == "edit"
    assert (message["content"], message["embed"].title) == (None, "☕ Break 1 of 4")
    assert redrawn == [plan()]


def test_refresh_says_when_the_timer_is_lost(clock, timers):
    [(kind, content, message)], redrawn = click(timers, button(PomodoroTimerView, "Refresh"))

    assert (kind, content, message) == ("message", explain(NoPomodoroRunning()), {"ephemeral": True})
    assert redrawn == []


def test_delete_deletes_the_running_timer_and_says_so(clock, timers):
    timers.timers[MEMBER_ID] = timer()
    clock[0] = at(30)
    interaction = clicker(timers)

    run(interaction, button(PomodoroTimerView, "Delete timer"))

    [(kind, message)] = interaction.response.calls
    assert kind == "edit"
    assert (message["content"], message["embed"].title, message["view"]) == (None, "\N{WASTEBASKET} Timer deleted", None)
    assert timers.timers == {}
    assert interaction.client.deleted == [MEMBER_ID]  # stops the rest, and turns the start buttons back on


@pytest.mark.parametrize("finished", [False, True])
def test_delete_refuses_without_a_running_timer(clock, timers, finished):
    if finished:
        timers.timers[MEMBER_ID] = timer()
        clock[0] = at(140)
    interaction = clicker(timers)

    run(interaction, button(PomodoroTimerView, "Delete timer"))

    assert interaction.response.calls == [("message", explain(NoPomodoroRunning()), {"ephemeral": True})]
    assert interaction.client.deleted == []


def test_add_time_asks_how_much_while_the_timer_runs(clock, timers):
    timers.timers[MEMBER_ID] = timer()

    [(kind, popup)], _ = click(timers, button(PomodoroTimerView, "Add time"))

    assert (kind, type(popup), popup.most_minutes) == ("popup", AddTimeModal, 10 * 60)


@pytest.mark.parametrize("finished", [False, True])
def test_add_time_refuses_without_a_running_timer(clock, timers, finished):
    if finished:
        timers.timers[MEMBER_ID] = timer()
        clock[0] = at(140)

    [(kind, content, _)], _ = click(timers, button(PomodoroTimerView, "Add time"))

    assert (kind, content) == ("message", explain(NoPomodoroRunning()))


def test_add_time_refuses_a_timer_that_holds_12_hours(clock, timers):
    timers.timers[MEMBER_ID] = timer(committed=12 * 60)

    [(kind, content, _)], _ = click(timers, button(PomodoroTimerView, "Add time"))

    assert (kind, content) == ("message", explain(InvalidAddedTime(0)))
    assert "12 h" in content


def test_the_add_time_popup_adds_the_work_and_redraws_the_timer(clock, timers):
    timers.timers[MEMBER_ID] = timer()
    clock[0] = at(135)

    [(kind, message)], redrawn = click(timers, submit(lambda: AddTimeModal(10 * 60), hours=1, minutes=30))

    assert timers.timers[MEMBER_ID].committed_minutes == 120 + 90
    assert kind == "edit"
    assert message["content"] == "Added **1 h 30 min** of work."
    assert message["embed"].fields[1].value.endswith("**1 h 55 min of 3 h 30 min** (54%)")
    assert [pomodoro.committed_minutes for pomodoro in redrawn] == [210]


def test_the_add_time_popup_explains_a_refusal(clock, timers):
    timers.timers[MEMBER_ID] = timer(committed=11 * 60)

    [(kind, content, _)], redrawn = click(timers, submit(lambda: AddTimeModal(60), hours=1, minutes=30))

    assert (kind, content) == ("message", explain(InvalidAddedTime(60)))
    assert "up to" not in content and "1 h" in content
    assert timers.timers[MEMBER_ID].committed_minutes == 11 * 60
    assert redrawn == []


# --- The client ---------------------------------------------------------------


class TextChat(discord.VoiceChannel):
    """A voice channel's text chat. Records what the bot posts there."""

    def __init__(self) -> None:
        self.id = CHANNEL_ID
        self.posted: list[dict] = []

    async def send(self, content, **message):  # type: ignore[override]
        self.posted.append({"content": content, **message})


def bot_client(timers: FakePomodoroTimers, platform: FakePlatform | None = None, chat: TextChat | None = None):
    """The real client, with the timers' use cases, and the timer's channel's text chat (None if it is gone)."""
    client = TempVoiceClient(trigger_channel_ids=frozenset({10}))
    platform = platform or in_voice()
    client.use_cases = SimpleNamespace(  # type: ignore[assignment]
        get_pomodoro=GetPomodoro(pomodoro_timers=timers),
        delete_abandoned_pomodoro=DeleteAbandonedPomodoro(pomodoro_timers=timers, platform=platform),
        delete_channel_pomodoros=DeleteChannelPomodoros(pomodoro_timers=timers),
        end_deleted_channel=SimpleNamespace(execute=_record_end),
    )
    client.get_channel = lambda channel_id: chat if channel_id == CHANNEL_ID else None  # type: ignore[method-assign]
    return client


ENDED: list[int] = []


async def _record_end(channel_id: int) -> None:
    ENDED.append(channel_id)


def follow(client, monkeypatch, clock, during_first_wait=lambda: None) -> list[float]:
    """Run the client's task that follows the member's timer. Returns its waits, in minutes."""
    waits: list[float] = []

    async def sleep(seconds: float) -> None:
        if not waits:
            during_first_wait()
        waits.append(seconds / 60)
        clock[0] += timedelta(seconds=seconds)

    monkeypatch.setattr(asyncio, "sleep", sleep)

    async def scenario():
        await client._announce_phase_changes(MEMBER_ID, START)

    asyncio.run(scenario())
    return waits


def test_the_bot_tells_the_member_when_each_period_ends_then_turns_start_back_on(clock, timers, monkeypatch):
    timers.timers[MEMBER_ID] = timer(committed=60)  # work 0-25, break 25-30, work 30-55, break 55-60, work 60-70
    chat, offer = TextChat(), OfferMessage()
    client = bot_client(timers, chat=chat)
    client.track_offer(MEMBER_ID, offer)  # type: ignore[arg-type]

    waits = follow(client, monkeypatch, clock)

    assert waits == [25, 5, 25, 5, 10]
    assert [message["content"] for message in chat.posted] == [
        phase_change("<@200>", plan(committed=60), at(minutes)) for minutes in (25, 30, 55, 60, 70)
    ]
    assert all(message["allowed_mentions"].to_dict()["users"] == [MEMBER_ID] for message in chat.posted)  # pings
    assert [buttons(view) for view in offer.views] == [READY]
    assert client._disabled_offers == {}


def test_the_bot_follows_the_time_added_to_a_timer(clock, timers, monkeypatch):
    timers.timers[MEMBER_ID] = timer(committed=30)  # work 0-25, break 25-30, work 30-35
    chat = TextChat()

    def add_30_minutes():
        timers.timers[MEMBER_ID] = timers.timers[MEMBER_ID].with_added_time(30)

    follow(bot_client(timers, chat=chat), monkeypatch, clock, during_first_wait=add_30_minutes)

    # No "done" at 35, the old end: the work now ends at 70.
    assert [message["content"] for message in chat.posted] == [
        phase_change("<@200>", plan(committed=60), at(minutes)) for minutes in (25, 30, 55, 60, 70)
    ]


def test_the_bot_stops_telling_a_member_whose_timer_was_deleted(clock, timers, monkeypatch):
    timers.timers[MEMBER_ID] = timer()
    chat, offer = TextChat(), OfferMessage()
    client = bot_client(timers, chat=chat)
    client.track_offer(MEMBER_ID, offer)  # type: ignore[arg-type]

    follow(client, monkeypatch, clock, during_first_wait=lambda: timers.timers.clear())

    assert chat.posted == []
    assert offer.views == []  # left to whoever deleted it


def test_the_bot_follows_a_timer_whose_channel_is_gone(clock, timers, monkeypatch):
    timers.timers[MEMBER_ID] = timer(committed=5)
    offer = OfferMessage(gone=True)
    client = bot_client(timers, chat=None)
    client.track_offer(MEMBER_ID, offer)  # type: ignore[arg-type]

    follow(client, monkeypatch, clock)  # does not raise

    assert clock[0] == at(5)


def test_leaving_the_timers_channel_starts_the_countdown_and_coming_back_stops_it():
    timers = FakePomodoroTimers()

    async def scenario():
        timers.timers[MEMBER_ID] = replace(timer(), started_at=discord.utils.utcnow())
        client = bot_client(timers)
        await client._check_presence(MEMBER_ID, None)  # left voice
        countdown = client._absences[MEMBER_ID]
        await client._check_presence(MEMBER_ID, 601)  # joined another channel: still away
        assert client._absences[MEMBER_ID] is countdown
        await client._check_presence(MEMBER_ID, CHANNEL_ID)  # came back
        await asyncio.sleep(0)
        assert countdown.cancelled() and MEMBER_ID not in client._absences

    asyncio.run(scenario())


@pytest.mark.parametrize("has_timer", [False, True])
def test_no_countdown_without_a_running_timer(has_timer):
    timers = FakePomodoroTimers()
    if has_timer:
        timers.timers[MEMBER_ID] = replace(timer(), started_at=START - timedelta(days=365))  # long finished

    async def scenario():
        client = bot_client(timers)
        await client._check_presence(MEMBER_ID, None)
        assert client._absences == {}

    asyncio.run(scenario())


class PendingTask:
    """A task the client may cancel."""

    def __init__(self) -> None:
        self.cancelled = False

    def cancel(self) -> None:
        self.cancelled = True


def test_after_5_minutes_away_the_bot_deletes_the_timer_and_lets_them_start_again(clock, timers):
    timers.timers[MEMBER_ID] = timer()
    shown, offer, session = Interaction(), OfferMessage(), PendingTask()
    client = bot_client(timers, platform=in_voice())  # the member is not back
    client._pomodoros[MEMBER_ID] = PendingTask()  # type: ignore[assignment]
    client._pomodoro_clicks[MEMBER_ID] = shown  # type: ignore[assignment]
    client._pomodoro_sessions[MEMBER_ID] = session  # type: ignore[assignment]
    client.track_offer(MEMBER_ID, offer)  # type: ignore[arg-type]

    asyncio.run(client._wait_then_delete(MEMBER_ID))

    assert clock[0] == at(5)
    assert timers.timers == {}
    assert session.cancelled  # no more messages in the channel
    assert [embed.description for embed in shown.edits] == [deleted_embed(DELETED_WHILE_AWAY).description]
    assert [buttons(view) for view in offer.views] == [READY]


def test_when_the_channel_is_deleted_the_bot_deletes_its_timers_and_stops_them(timers):
    timers.timers[MEMBER_ID] = timer()
    timers.timers[OTHER_MEMBER_ID] = replace(timer(), member_id=OTHER_MEMBER_ID, channel_id=CHANNEL_ID + 1)
    shown, session, countdown = Interaction(), PendingTask(), PendingTask()
    offer = OfferMessage(gone=True)  # deleted with the channel's text chat
    client = bot_client(timers)
    client._pomodoros[MEMBER_ID] = PendingTask()  # type: ignore[assignment]
    client._pomodoro_clicks[MEMBER_ID] = shown  # type: ignore[assignment]
    client._pomodoro_sessions[MEMBER_ID] = session  # type: ignore[assignment]
    client._absences[MEMBER_ID] = countdown  # type: ignore[assignment]
    client.track_offer(MEMBER_ID, offer)  # type: ignore[arg-type]
    ENDED.clear()

    asyncio.run(client.on_guild_channel_delete(SimpleNamespace(id=CHANNEL_ID)))  # type: ignore[arg-type]

    assert ENDED == [CHANNEL_ID]  # still recorded
    assert list(timers.timers) == [OTHER_MEMBER_ID]  # a timer of another channel stays
    assert session.cancelled and countdown.cancelled  # no more messages, no 5-minute wait
    assert [embed.description for embed in shown.edits] == [deleted_embed(DELETED_WITH_CHANNEL).description]
    assert client._disabled_offers == {}


def test_a_timer_reply_deleted_with_the_channel_is_no_error(timers, caplog):
    # Everyone leaves while their timers run: the bot deletes the channel, and
    # the replies that showed the timers go with its text chat.
    timers.timers[MEMBER_ID] = timer()
    timers.timers[OTHER_MEMBER_ID] = replace(timer(), member_id=OTHER_MEMBER_ID)
    client = bot_client(timers)
    for member_id in (MEMBER_ID, OTHER_MEMBER_ID):
        client._pomodoros[member_id] = PendingTask()  # type: ignore[assignment]
        client._pomodoro_clicks[member_id] = Interaction(user_id=member_id, gone=True)  # type: ignore[assignment]

    with caplog.at_level("INFO"):
        asyncio.run(client.on_guild_channel_delete(SimpleNamespace(id=CHANNEL_ID)))  # type: ignore[arg-type]

    assert timers.timers == {}
    assert caplog.records == []


def test_after_5_minutes_the_bot_keeps_the_timer_of_a_member_who_came_back(clock, timers):
    timers.timers[MEMBER_ID] = timer()
    offer = OfferMessage()
    client = bot_client(timers, platform=in_voice(MEMBER_ID))
    client.track_offer(MEMBER_ID, offer)  # type: ignore[arg-type]

    asyncio.run(client._wait_then_delete(MEMBER_ID))

    assert MEMBER_ID in timers.timers and offer.views == []


def test_redrawing_a_members_timer_again_stops_the_previous_redrawing():
    # A timer that runs now, by the real clock, so the redrawing does not end at once.
    timers = FakePomodoroTimers()
    asyncio.run(timers.save(replace(timer(), started_at=discord.utils.utcnow())))
    pomodoro = asyncio.run(GetPomodoro(pomodoro_timers=timers).execute(GetPomodoroRequest(member_id=MEMBER_ID)))

    async def scenario():
        client = TempVoiceClient(trigger_channel_ids=frozenset({10}))
        client.start_redrawing(Interaction(created_at=discord.utils.utcnow()), pomodoro)  # type: ignore[arg-type]
        first = client._pomodoros[200]
        client.start_redrawing(Interaction(created_at=discord.utils.utcnow()), pomodoro)  # type: ignore[arg-type]
        second = client._pomodoros[200]
        await asyncio.sleep(0)
        try:
            assert first.cancelled() and not second.done()
        finally:
            second.cancel()

    asyncio.run(scenario())


class VoiceChannel:
    """Records what the bot posts in a voice channel's text chat."""

    def __init__(self) -> None:
        self.id = 600
        self.posted: list[dict] = []

    async def send(self, content, **message):
        self.posted.append({"content": content, **message})


@pytest.mark.parametrize("offered", [True, False])
def test_the_client_posts_the_message_when_the_core_says_so(offered):
    channel = VoiceChannel()
    member = SimpleNamespace(id=200, bot=False, mention="<@200>")

    async def should_offer(request):
        return offered

    async def scenario():
        client = TempVoiceClient(trigger_channel_ids=frozenset({10}))
        client.use_cases = SimpleNamespace(should_offer_coworking=SimpleNamespace(execute=should_offer))
        await client._offer_coworking(member, channel)  # type: ignore[arg-type]

    asyncio.run(scenario())

    if offered:
        [message] = channel.posted
        assert message["content"] == "<@200>"  # outside the card, where a mention can ping
        assert message["embed"].description == coworking_offer_embed().description
        assert message["allowed_mentions"].to_dict()["users"] == [200]  # pings them
        assert buttons(message["view"]) == READY
    else:
        assert channel.posted == []
