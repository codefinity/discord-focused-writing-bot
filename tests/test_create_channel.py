"""Feature 1: create a channel for a member who joins a trigger channel, let them name it,
and delete it if they do not name it in time."""

import asyncio

import pytest

from bot.core.domain.errors import (
    AlreadyHostsChannel,
    InvalidChannelName,
    InvalidUserLimit,
    NotATempChannel,
    NotInTriggerChannel,
    NotTheHost,
    TryAgainLater,
)
from bot.core.domain.temp_channel import STARTING_USER_LIMIT, TempChannel
from bot.core.ports.driving.commands.create_channel import (
    CreateChannelRequest,
    SetNameAndLimitRequest,
)
from bot.core.ports.driving.commands.host_controls import HostActionRequest
from bot.core.use_cases.commands.close_channel import CloseChannel
from bot.core.use_cases.commands.close_unnamed_channel import CloseUnnamedChannel
from bot.core.use_cases.commands.create_channel import CreateChannel
from bot.core.use_cases.commands.set_name_and_limit import SetNameAndLimit
from tests.fakes import (
    CHANNEL_ID,
    GUEST_ID,
    GUILD_ID,
    HOST_ID,
    OTHER_TRIGGER_ID,
    TRIGGER_ID,
    FakeUnnamedChannels,
    open_channel,
)

MEMBER_ID = HOST_ID  # the member who creates the channel becomes its host


@pytest.fixture(autouse=True)
def member_in_trigger_channel(platform):
    platform.voice[MEMBER_ID] = TRIGGER_ID


def create(
    platform,
    repository,
    member_name="Nikhil",
    trigger_channel_id=TRIGGER_ID,
    unnamed_channels=None,
) -> int:
    use_case = CreateChannel(
        platform=platform,
        repository=repository,
        unnamed_channels=unnamed_channels or FakeUnnamedChannels(),
        trigger_channel_ids=frozenset({TRIGGER_ID, OTHER_TRIGGER_ID}),
    )
    request = CreateChannelRequest(
        guild_id=GUILD_ID,
        member_id=MEMBER_ID,
        member_name=member_name,
        trigger_channel_id=trigger_channel_id,
    )
    return asyncio.run(use_case.execute(request))


def test_creates_a_channel_named_after_the_member_saves_the_host_and_moves_them_in(
    platform, repository
):
    channel_id = create(platform, repository)

    assert platform.created[channel_id] == {
        "guild_id": GUILD_ID,
        "name": "📝Nikhil's Writing Space",
        "user_limit": 2,  # the naming popup's default
        "in_category_of": TRIGGER_ID,
    }
    assert repository.added == [
        TempChannel(
            channel_id=channel_id,
            guild_id=GUILD_ID,
            host_id=MEMBER_ID,
            name="📝Nikhil's Writing Space",
            topic=None,
        )
    ]
    assert platform.voice[MEMBER_ID] == channel_id
    assert platform.deleted == [] and repository.ended == []


@pytest.mark.parametrize(
    ("member_name", "channel_name"),
    [
        ("Nikhil", "📝Nikhil's Writing Space"),
        ("  Nikhil  ", "📝Nikhil's Writing Space"),
        ("x" * 120, "📝" + "x" * 82 + "'s Writing Space"),  # 98 characters after the icon
        ("   ", "📝Writing Space"),
    ],
)
def test_the_temporary_name_has_the_icon_and_is_trimmed_cut_to_fit_and_never_blank(
    platform, repository, member_name, channel_name
):
    channel_id = create(platform, repository, member_name=member_name)
    assert platform.created[channel_id]["name"] == channel_name


def test_passes_on_discords_limit_on_creating_channels_and_saves_nothing(
    platform, repository, unnamed_channels
):
    # Discord limits how many channels a bot can create in a server over 24 hours.
    platform.create_error = TryAgainLater(59669.0)

    with pytest.raises(TryAgainLater) as refusal:
        create(platform, repository, unnamed_channels=unnamed_channels)

    assert refusal.value.retry_after == 59669.0
    assert repository.added == [] and unnamed_channels.channel_ids == set()
    assert platform.voice[MEMBER_ID] == TRIGGER_ID  # still in the trigger channel


def test_refuses_a_member_who_is_not_in_the_trigger_channel(platform, repository):
    platform.voice[MEMBER_ID] = 999  # in some other voice channel

    with pytest.raises(NotInTriggerChannel):
        create(platform, repository)
    assert platform.created == {} and repository.added == []


# --- Several trigger channels -------------------------------------------------


def test_creates_the_channel_in_the_category_of_the_trigger_channel_joined(platform, repository):
    platform.voice[MEMBER_ID] = OTHER_TRIGGER_ID

    channel_id = create(platform, repository, trigger_channel_id=OTHER_TRIGGER_ID)

    assert platform.created[channel_id]["in_category_of"] == OTHER_TRIGGER_ID
    assert platform.voice[MEMBER_ID] == channel_id


def test_refuses_a_member_who_moved_to_another_trigger_channel(platform, repository):
    # They joined TRIGGER_ID, then moved to OTHER_TRIGGER_ID, which creates
    # their channel there instead.
    platform.voice[MEMBER_ID] = OTHER_TRIGGER_ID

    with pytest.raises(NotInTriggerChannel):
        create(platform, repository, trigger_channel_id=TRIGGER_ID)
    assert platform.created == {} and repository.added == []


def test_refuses_a_channel_that_is_not_a_trigger_channel(platform, repository):
    platform.voice[MEMBER_ID] = 999

    with pytest.raises(NotInTriggerChannel):
        create(platform, repository, trigger_channel_id=999)
    assert platform.created == {} and repository.added == []


# --- No empty channel left behind ---------------------------------------------


def test_deletes_and_ends_the_channel_if_the_member_leaves_while_it_is_created(platform, repository):
    platform.after_create = lambda: platform.voice.pop(MEMBER_ID)

    with pytest.raises(NotInTriggerChannel):
        create(platform, repository)

    [channel_id] = platform.created
    assert platform.deleted == [channel_id]
    assert repository.ended == [channel_id]


def test_deletes_and_ends_the_channel_if_discord_says_the_member_left(platform, repository):
    async def member_gone(**_):
        return False

    platform.move_member = member_gone

    with pytest.raises(NotInTriggerChannel):
        create(platform, repository)

    [channel_id] = platform.created
    assert platform.deleted == [channel_id]
    assert repository.ended == [channel_id]


def test_deletes_the_channel_if_saving_it_fails(platform, repository):
    repository.add_error = RuntimeError("disk full")

    with pytest.raises(RuntimeError, match="disk full"):
        create(platform, repository)

    [channel_id] = platform.created
    assert platform.deleted == [channel_id]
    assert repository.ended == []  # there is no row to end
    assert platform.voice[MEMBER_ID] == TRIGGER_ID  # not moved


def test_deletes_and_ends_the_channel_if_moving_the_member_fails(platform, repository):
    platform.move_error = PermissionError("missing Move Members")

    with pytest.raises(PermissionError):
        create(platform, repository)

    [channel_id] = platform.created
    assert platform.deleted == [channel_id]
    assert repository.ended == [channel_id]


# --- One channel per host -----------------------------------------------------

OLD_CHANNEL_ID = 700  # a channel the member created earlier


def test_refuses_a_member_who_hosts_a_channel_with_people_in_it(platform, repository):
    # The member left their channel, but a guest is still in it.
    open_channel(platform, repository, channel_id=OLD_CHANNEL_ID, host_id=MEMBER_ID, members=(GUEST_ID,))

    with pytest.raises(AlreadyHostsChannel) as refusal:
        create(platform, repository)

    assert refusal.value.channel_id == OLD_CHANNEL_ID
    assert platform.created == {} and platform.deleted == []
    assert repository.ended == []


def test_creates_a_channel_once_the_previous_one_has_ended(platform, repository):
    open_channel(platform, repository, channel_id=OLD_CHANNEL_ID, host_id=MEMBER_ID, members=())
    repository.ended.append(OLD_CHANNEL_ID)

    channel_id = create(platform, repository)
    assert platform.voice[MEMBER_ID] == channel_id


def test_closes_a_previous_channel_left_empty_and_creates_the_new_one(platform, repository):
    # It emptied while the bot was offline, and reconcile has not closed it.
    open_channel(platform, repository, channel_id=OLD_CHANNEL_ID, host_id=MEMBER_ID, members=())

    channel_id = create(platform, repository)

    assert platform.deleted == [OLD_CHANNEL_ID]
    assert repository.ended == [OLD_CHANNEL_ID]
    assert platform.voice[MEMBER_ID] == channel_id


def test_records_the_end_of_a_previous_channel_deleted_in_discord(platform, repository):
    open_channel(platform, repository, channel_id=OLD_CHANNEL_ID, host_id=MEMBER_ID, members=())
    del platform.channels[OLD_CHANNEL_ID]  # deleted by an admin while the bot was offline

    channel_id = create(platform, repository)

    assert platform.deleted == []  # nothing left to delete
    assert repository.ended == [OLD_CHANNEL_ID]
    assert platform.voice[MEMBER_ID] == channel_id


def test_a_channel_hosted_by_someone_else_does_not_count(platform, repository):
    open_channel(platform, repository, channel_id=OLD_CHANNEL_ID, host_id=GUEST_ID, members=(GUEST_ID,))

    create(platform, repository)
    assert repository.ended == []


# --- The countdown to name the channel ----------------------------------------


def test_a_new_channel_waits_for_its_host_to_name_it(platform, repository, unnamed_channels):
    channel_id = create(platform, repository, unnamed_channels=unnamed_channels)
    assert unnamed_channels.channel_ids == {channel_id}


def test_the_channel_waits_for_a_name_before_the_host_arrives_in_it(platform, repository, unnamed_channels):
    # Discord can report the host's arrival before the move returns, and the
    # bot must not post them a co-working message then (ShouldOfferCoworking).
    waiting_when_moved = []
    move = platform.move_member

    async def move_and_look(**kwargs):
        waiting_when_moved.append(set(unnamed_channels.channel_ids))
        return await move(**kwargs)

    platform.move_member = move_and_look
    channel_id = create(platform, repository, unnamed_channels=unnamed_channels)

    assert waiting_when_moved == [{channel_id}]


def test_a_channel_whose_move_fails_does_not_wait(platform, repository, unnamed_channels):
    platform.move_error = RuntimeError("Discord is down")

    with pytest.raises(RuntimeError):
        create(platform, repository, unnamed_channels=unnamed_channels)
    assert unnamed_channels.channel_ids == set()


def test_a_channel_closed_while_it_is_created_does_not_wait(platform, repository, unnamed_channels):
    platform.after_create = lambda: platform.voice.pop(MEMBER_ID)

    with pytest.raises(NotInTriggerChannel):
        create(platform, repository, unnamed_channels=unnamed_channels)
    assert unnamed_channels.channel_ids == set()


def close_unnamed(platform, repository, unnamed_channels, channel_id=CHANNEL_ID):
    use_case = CloseUnnamedChannel(
        platform=platform, repository=repository, unnamed_channels=unnamed_channels
    )
    asyncio.run(use_case.execute(channel_id))


def test_deletes_and_ends_a_channel_its_host_has_not_named(platform, repository, unnamed_channels):
    open_channel(platform, repository)  # the host and a guest are in it
    unnamed_channels.channel_ids.add(CHANNEL_ID)

    close_unnamed(platform, repository, unnamed_channels)

    assert platform.deleted == [CHANNEL_ID]
    assert repository.ended == [CHANNEL_ID]
    assert unnamed_channels.channel_ids == set()


def test_keeps_a_channel_its_host_has_named(platform, repository, unnamed_channels):
    open_channel(platform, repository)

    close_unnamed(platform, repository, unnamed_channels)

    assert platform.deleted == [] and repository.ended == []


def test_forgets_an_unnamed_channel_that_has_already_ended(platform, repository, unnamed_channels):
    open_channel(platform, repository, members=())
    repository.ended.append(CHANNEL_ID)  # everyone left before the time ran out
    unnamed_channels.channel_ids.add(CHANNEL_ID)

    close_unnamed(platform, repository, unnamed_channels)

    assert platform.deleted == []
    assert repository.ended == [CHANNEL_ID]
    assert unnamed_channels.channel_ids == set()


# --- Naming the new channel ---------------------------------------------------


@pytest.fixture
def new_channel(platform, repository):
    """A channel just created for the host, with its temporary name and starting user limit."""
    channel = open_channel(platform, repository)
    platform.channels[CHANNEL_ID].update(
        name="📝Nikhil's Writing Space", user_limit=STARTING_USER_LIMIT
    )
    return channel


def set_name_and_limit(
    platform,
    repository,
    name="Chill room",
    user_limit=STARTING_USER_LIMIT,
    actor_id=HOST_ID,
    unnamed_channels=None,
):
    use_case = SetNameAndLimit(
        platform=platform,
        repository=repository,
        unnamed_channels=unnamed_channels or FakeUnnamedChannels(),
    )
    request = SetNameAndLimitRequest(
        channel_id=CHANNEL_ID, actor_id=actor_id, name=name, user_limit=user_limit
    )
    return asyncio.run(use_case.execute(request))


def test_sets_the_name_with_the_icon(platform, repository, new_channel):
    name = set_name_and_limit(platform, repository, "  Movie night  ")
    assert name == "📝Movie night"
    assert platform.channels[CHANNEL_ID]["name"] == "📝Movie night"


def test_keeps_the_name_it_was_created_with_in_the_database(platform, repository, new_channel):
    set_name_and_limit(platform, repository)
    assert repository.channels[CHANNEL_ID].name == "Chill room"  # what open_channel saved


def test_keeping_the_name_does_not_spend_a_rename(platform, repository, new_channel):
    platform.rate_limited = True  # a rename would raise TryAgainLater

    name = set_name_and_limit(platform, repository, name="Nikhil's Writing Space")
    assert name == "📝Nikhil's Writing Space"


def test_an_icon_the_host_types_is_not_doubled(platform, repository, new_channel):
    assert set_name_and_limit(platform, repository, name="📝 Movie night") == "📝Movie night"
    assert platform.channels[CHANNEL_ID]["name"] == "📝Movie night"


def test_accepts_a_name_of_98_characters(platform, repository, new_channel):
    set_name_and_limit(platform, repository, name="x" * 98)
    assert platform.channels[CHANNEL_ID]["name"] == "📝" + "x" * 98


@pytest.mark.parametrize("name", ["", "   ", "📝", "x" * 99])
def test_refuses_an_invalid_name_and_changes_nothing(platform, repository, new_channel, name):
    with pytest.raises(InvalidChannelName):
        set_name_and_limit(platform, repository, name=name, user_limit=4)
    assert platform.channels[CHANNEL_ID]["name"] == "📝Nikhil's Writing Space"
    assert platform.user_limits_set == []


def test_refuses_a_guest(platform, repository, new_channel):
    with pytest.raises(NotTheHost):
        set_name_and_limit(platform, repository, actor_id=GUEST_ID, user_limit=4)
    assert platform.channels[CHANNEL_ID]["name"] == "📝Nikhil's Writing Space"
    assert platform.user_limits_set == []


@pytest.mark.parametrize("user_limit", [2, 3, 4, 5])
def test_sets_the_user_limit_the_host_chose(platform, repository, new_channel, user_limit):
    set_name_and_limit(platform, repository, user_limit=user_limit)
    assert platform.channels[CHANNEL_ID]["user_limit"] == user_limit


def test_keeping_the_starting_user_limit_sends_no_request(platform, repository, new_channel):
    set_name_and_limit(platform, repository, user_limit=STARTING_USER_LIMIT)
    assert platform.user_limits_set == []
    assert platform.channels[CHANNEL_ID]["user_limit"] == STARTING_USER_LIMIT


@pytest.mark.parametrize("user_limit", [-1, 0, 1, 6, 99])
def test_refuses_a_user_limit_outside_2_to_5_and_changes_nothing(
    platform, repository, new_channel, user_limit
):
    with pytest.raises(InvalidUserLimit):
        set_name_and_limit(platform, repository, user_limit=user_limit)
    assert platform.channels[CHANNEL_ID]["name"] == "📝Nikhil's Writing Space"
    assert platform.channels[CHANNEL_ID]["user_limit"] == STARTING_USER_LIMIT


def test_when_discord_refuses_the_rename_the_user_limit_is_not_set(
    platform, repository, new_channel
):
    platform.rate_limited = True

    with pytest.raises(TryAgainLater):
        set_name_and_limit(platform, repository, user_limit=4)
    assert platform.user_limits_set == []


def test_keeping_the_name_still_sets_the_user_limit(platform, repository, new_channel):
    platform.rate_limited = True  # a rename would raise TryAgainLater

    set_name_and_limit(platform, repository, name="Nikhil's Writing Space", user_limit=5)
    assert platform.channels[CHANNEL_ID]["user_limit"] == 5


def test_naming_the_channel_stops_the_countdown(platform, repository, new_channel, unnamed_channels):
    unnamed_channels.channel_ids.add(CHANNEL_ID)

    set_name_and_limit(platform, repository, unnamed_channels=unnamed_channels)
    close_unnamed(platform, repository, unnamed_channels)

    assert unnamed_channels.channel_ids == set()
    assert platform.deleted == [] and repository.ended == []


def test_the_countdown_stops_even_if_discord_refuses_the_rename(
    platform, repository, new_channel, unnamed_channels
):
    # The host answered in time; only Discord's rate limit got in the way.
    unnamed_channels.channel_ids.add(CHANNEL_ID)
    platform.rate_limited = True

    with pytest.raises(TryAgainLater):
        set_name_and_limit(platform, repository, unnamed_channels=unnamed_channels)
    assert unnamed_channels.channel_ids == set()


@pytest.mark.parametrize(
    ("change", "error"),
    [
        ({"actor_id": GUEST_ID}, NotTheHost),
        ({"name": "   "}, InvalidChannelName),
        ({"user_limit": 6}, InvalidUserLimit),
    ],
)
def test_a_refused_naming_does_not_stop_the_countdown(
    platform, repository, new_channel, unnamed_channels, change, error
):
    unnamed_channels.channel_ids.add(CHANNEL_ID)

    with pytest.raises(error):
        set_name_and_limit(platform, repository, unnamed_channels=unnamed_channels, **change)
    assert unnamed_channels.channel_ids == {CHANNEL_ID}


def test_refuses_a_channel_that_has_ended(platform, repository, new_channel):
    repository.ended.append(CHANNEL_ID)
    with pytest.raises(NotATempChannel):
        set_name_and_limit(platform, repository)


def test_refuses_a_channel_deleted_in_discord(platform, repository, new_channel):
    del platform.channels[CHANNEL_ID]
    with pytest.raises(NotATempChannel):
        set_name_and_limit(platform, repository)


# --- Ending the channel (the naming prompt's End Writing button) ------------


def end_channel(platform, repository, actor_id=HOST_ID):
    use_case = CloseChannel(platform=platform, repository=repository)
    asyncio.run(use_case.execute(HostActionRequest(channel_id=CHANNEL_ID, actor_id=actor_id)))


def test_the_host_ends_the_channel(platform, repository, new_channel):
    end_channel(platform, repository)

    assert platform.deleted == [CHANNEL_ID]
    assert repository.ended == [CHANNEL_ID]


def test_ending_the_channel_stops_its_countdown(platform, repository, new_channel, unnamed_channels):
    unnamed_channels.channel_ids.add(CHANNEL_ID)

    end_channel(platform, repository)
    close_unnamed(platform, repository, unnamed_channels)  # the time runs out later

    assert platform.deleted == [CHANNEL_ID]  # deleted once, by the host
    assert unnamed_channels.channel_ids == set()


def test_a_guest_cannot_end_the_channel(platform, repository, new_channel):
    with pytest.raises(NotTheHost):
        end_channel(platform, repository, actor_id=GUEST_ID)
    assert platform.deleted == [] and repository.ended == []


def test_a_channel_that_has_ended_cannot_be_ended_again(platform, repository, new_channel):
    repository.ended.append(CHANNEL_ID)
    with pytest.raises(NotATempChannel):
        end_channel(platform, repository)
    assert platform.deleted == []
