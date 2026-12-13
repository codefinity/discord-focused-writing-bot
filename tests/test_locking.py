"""The permission overwrites DiscordVoicePlatform sends to Discord: for a new channel, for
Lock and Unlock, and for handing a locked channel to a new host."""

import asyncio
from types import SimpleNamespace

import discord
import pytest

from bot.adapters.driven.discord.voice_platform import DiscordVoicePlatform

CHANNEL_ID = 500
TRIGGER_ID = 400
EVERYONE_ID = 1  # @everyone's role has the server's ID.
MEMBERS_ROLE_ID = 2
BOT_ROLE_ID = 3
HOST_ID = 10
GUEST_ID = 11
BOT_ID = 99

Overwrites = dict[object, discord.PermissionOverwrite]


class FakeVoiceChannel(discord.VoiceChannel):
    """A voice channel whose overwrites and category are set by the test."""

    # Shadow discord.py's properties so plain attributes can stand in for them.
    overwrites: Overwrites = {}  # type: ignore[assignment]
    category = None  # type: ignore[assignment]

    def __init__(self, *, guild, overwrites: Overwrites, category) -> None:
        self.guild = guild
        self.overwrites = overwrites
        self.category = category
        self.edits: list[Overwrites] = []

    async def edit(self, *, overwrites: Overwrites, reason: str) -> None:  # type: ignore[override]
        self.edits.append(overwrites)
        self.overwrites = overwrites

    def __repr__(self) -> str:
        return f"<FakeVoiceChannel overwrites={self.overwrites!r}>"


guild = SimpleNamespace(
    me=discord.Object(id=BOT_ID, type=discord.Member),
    get_member=lambda member_id: discord.Object(id=member_id, type=discord.Member),
)


def role(role_id: int) -> discord.Role:
    return discord.Role(guild=guild, state=None, data={"id": role_id, "name": f"role {role_id}"})  # type: ignore[arg-type]


everyone, members_role, bot_role = role(EVERYONE_ID), role(MEMBERS_ROLE_ID), role(BOT_ROLE_ID)
guild.default_role = everyone

PUBLIC: Overwrites = {}
# Only the Members role sees the category; the bot's role was let in so the bot
# can manage its channels.
PRIVATE: Overwrites = {
    everyone: discord.PermissionOverwrite(view_channel=False, connect=False),
    members_role: discord.PermissionOverwrite(view_channel=True, connect=True),
    bot_role: discord.PermissionOverwrite(view_channel=True, connect=True),
}

# Who is who: their own ID and the IDs of their roles besides @everyone.
HOST = (HOST_ID, [MEMBERS_ROLE_ID])
GUEST = (GUEST_ID, [MEMBERS_ROLE_ID])
BOT = (BOT_ID, [BOT_ROLE_ID])


def allows(overwrites: Overwrites, who: tuple[int, list[int]], permission: str) -> bool:
    """Apply the overwrites in Discord's order to someone whose roles grant the permission.

    @everyone's overwrite first, then the person's other roles' overwrites
    together (an allow beats a deny), then the person's own overwrite.
    """
    member_id, role_ids = who
    by_id = {target.id: getattr(overwrite, permission) for target, overwrite in overwrites.items()}
    allowed = True
    if by_id.get(EVERYONE_ID) is not None:
        allowed = by_id[EVERYONE_ID]
    role_values = {by_id.get(role_id) for role_id in role_ids}
    if True in role_values:
        allowed = True
    elif False in role_values:
        allowed = False
    if by_id.get(member_id) is not None:
        allowed = by_id[member_id]
    return allowed


def can_connect(overwrites: Overwrites, who: tuple[int, list[int]]) -> bool:
    return allows(overwrites, who, "connect")


def can_set_status(overwrites: Overwrites, who: tuple[int, list[int]]) -> bool:
    return allows(overwrites, who, "set_voice_channel_status")


def can_talk_without_push_to_talk(overwrites: Overwrites, who: tuple[int, list[int]]) -> bool:
    return allows(overwrites, who, "use_voice_activation")


def copy(overwrites: Overwrites) -> Overwrites:
    return {target: discord.PermissionOverwrite.from_pair(*o.pair()) for target, o in overwrites.items()}


def as_pairs(overwrites: Overwrites) -> dict[int, tuple]:
    return {target.id: o.pair() for target, o in overwrites.items()}


def create(category_overwrites: Overwrites) -> Overwrites:
    """Create a channel in a category with these overwrites, and return the overwrites it got."""
    sent: list[Overwrites] = []

    async def create_voice_channel(name, *, category, overwrites, user_limit, reason):
        sent.append(overwrites)
        return SimpleNamespace(id=CHANNEL_ID)

    category = SimpleNamespace(overwrites=category_overwrites)
    server = SimpleNamespace(
        **vars(guild),
        get_channel=lambda channel_id: SimpleNamespace(category=category),
        create_voice_channel=create_voice_channel,
    )
    platform = DiscordVoicePlatform(SimpleNamespace(get_guild=lambda guild_id: server))  # type: ignore[arg-type]
    asyncio.run(
        platform.create_voice_channel(
            guild_id=EVERYONE_ID, name="Room", user_limit=2, in_category_of=TRIGGER_ID
        )
    )
    [overwrites] = sent
    return overwrites


def new_channel(category_overwrites: Overwrites) -> FakeVoiceChannel:
    """A channel as the bot creates it, in a category with these overwrites."""
    category = SimpleNamespace(overwrites=category_overwrites)
    return FakeVoiceChannel(guild=guild, overwrites=create(category_overwrites), category=category)


# --- A new channel ------------------------------------------------------------


@pytest.mark.parametrize("category", [PUBLIC, PRIVATE], ids=["public", "private"])
def test_only_the_bot_can_set_a_new_channels_status(category):
    overwrites = create(category)

    assert can_set_status(overwrites, BOT)
    assert not can_set_status(overwrites, HOST)
    assert not can_set_status(overwrites, GUEST)
    assert not can_set_status(overwrites, (GUEST_ID, []))


def test_a_member_the_category_lets_set_the_status_cannot_in_a_new_channel():
    guest = discord.Object(id=GUEST_ID, type=discord.Member)
    category = {**PRIVATE, guest: discord.PermissionOverwrite(set_voice_channel_status=True)}

    assert not can_set_status(create(category), GUEST)


@pytest.mark.parametrize("category", [PUBLIC, PRIVATE], ids=["public", "private"])
def test_everyone_in_a_new_channel_must_use_push_to_talk(category):
    overwrites = create(category)

    assert not can_talk_without_push_to_talk(overwrites, HOST)
    assert not can_talk_without_push_to_talk(overwrites, GUEST)
    assert not can_talk_without_push_to_talk(overwrites, (GUEST_ID, []))
    assert allows(overwrites, HOST, "speak")
    assert allows(overwrites, GUEST, "speak")


def test_a_member_the_category_lets_use_voice_activity_must_use_push_to_talk_in_a_new_channel():
    guest = discord.Object(id=GUEST_ID, type=discord.Member)
    category = {**PRIVATE, guest: discord.PermissionOverwrite(use_voice_activation=True)}

    assert not can_talk_without_push_to_talk(create(category), GUEST)


def test_the_bot_keeps_voice_activity_so_it_can_still_edit_the_channels_permissions():
    assert can_talk_without_push_to_talk(create(PRIVATE), BOT)


def test_a_new_channel_keeps_the_category_permissions():
    overwrites = create(PRIVATE)

    for target, overwrite in PRIVATE.items():
        assert overwrites[target].view_channel == overwrite.view_channel
        assert overwrites[target].connect == overwrite.connect
    assert can_connect(overwrites, BOT)
    assert not can_connect(overwrites, (GUEST_ID, []))


def test_creating_a_channel_leaves_the_category_overwrites_alone():
    category = copy(PRIVATE)

    create(category)

    assert as_pairs(category) == as_pairs(PRIVATE)


# --- Lock and Unlock ----------------------------------------------------------


def platform_for(channel: FakeVoiceChannel) -> DiscordVoicePlatform:
    return DiscordVoicePlatform(SimpleNamespace(get_channel=lambda channel_id: channel))  # type: ignore[arg-type]


def lock(channel: FakeVoiceChannel, *, locked: bool) -> Overwrites:
    platform = platform_for(channel)
    asyncio.run(platform.set_locked(channel_id=CHANNEL_ID, host_id=HOST_ID, locked=locked))
    return channel.edits[-1]


@pytest.mark.parametrize("category", [PUBLIC, PRIVATE], ids=["public", "private"])
def test_the_bot_can_still_connect_to_a_locked_channel(category):
    """Discord refuses every request about a voice channel the bot cannot
    connect to, so without this the bot could not unlock or delete it."""
    overwrites = lock(new_channel(category), locked=True)

    assert can_connect(overwrites, BOT)


@pytest.mark.parametrize("category", [PUBLIC, PRIVATE], ids=["public", "private"])
def test_only_the_host_can_join_a_locked_channel(category):
    overwrites = lock(new_channel(category), locked=True)

    assert can_connect(overwrites, HOST)
    assert not can_connect(overwrites, GUEST)
    assert not can_connect(overwrites, (GUEST_ID, []))


def test_locking_keeps_the_other_permissions():
    overwrites = lock(new_channel(PRIVATE), locked=True)

    viewers = {target.id: o.view_channel for target, o in overwrites.items()}
    assert viewers[EVERYONE_ID] is False
    assert viewers[MEMBERS_ROLE_ID] is True
    assert viewers[BOT_ROLE_ID] is True


@pytest.mark.parametrize("category", [PUBLIC, PRIVATE], ids=["public", "private"])
def test_unlocking_puts_back_the_overwrites_the_channel_was_created_with(category):
    channel = new_channel(category)
    created_with = copy(channel.overwrites)
    lock(channel, locked=True)

    overwrites = lock(channel, locked=False)

    assert as_pairs(overwrites) == as_pairs(created_with)


def test_unlocking_keeps_an_overwrite_the_category_gives_the_bot():
    bot = discord.Object(id=BOT_ID, type=discord.Member)
    category = {**PRIVATE, bot: discord.PermissionOverwrite(connect=True, speak=True)}
    channel = new_channel(category)
    created_with = copy(channel.overwrites)
    lock(channel, locked=True)

    overwrites = lock(channel, locked=False)

    assert as_pairs(overwrites) == as_pairs(created_with)
    assert overwrites[bot].speak is True


@pytest.mark.parametrize("locked", [True, False], ids=["locked", "unlocked"])
def test_locking_and_unlocking_keep_the_status_the_bots_alone_and_push_to_talk(locked):
    channel = new_channel(PRIVATE)
    lock(channel, locked=True)

    overwrites = lock(channel, locked=locked)

    assert can_set_status(overwrites, BOT)
    assert not can_set_status(overwrites, HOST)
    assert not can_set_status(overwrites, GUEST)
    assert not can_talk_without_push_to_talk(overwrites, HOST)
    assert not can_talk_without_push_to_talk(overwrites, GUEST)


# --- Handing a locked channel to a new host -----------------------------------


def hand_over(channel: FakeVoiceChannel) -> None:
    platform = platform_for(channel)
    asyncio.run(platform.hand_over_lock(channel_id=CHANNEL_ID, old_host_id=HOST_ID, new_host_id=GUEST_ID))


@pytest.mark.parametrize("category", [PUBLIC, PRIVATE], ids=["public", "private"])
def test_the_new_host_and_not_the_old_one_can_join_a_locked_channel(category):
    channel = new_channel(category)
    lock(channel, locked=True)

    hand_over(channel)
    overwrites = channel.edits[-1]

    assert can_connect(overwrites, GUEST)
    assert not can_connect(overwrites, HOST)
    assert can_connect(overwrites, BOT)
    assert not can_talk_without_push_to_talk(overwrites, GUEST)


def test_handing_over_an_unlocked_channel_changes_nothing():
    channel = new_channel(PRIVATE)

    hand_over(channel)

    assert channel.edits == []


@pytest.mark.parametrize("category", [PUBLIC, PRIVATE], ids=["public", "private"])
def test_the_new_host_can_unlock_back_to_how_the_channel_was_created(category):
    channel = new_channel(category)
    created_with = copy(channel.overwrites)
    lock(channel, locked=True)
    hand_over(channel)

    platform = platform_for(channel)
    asyncio.run(platform.set_locked(channel_id=CHANNEL_ID, host_id=GUEST_ID, locked=False))

    assert as_pairs(channel.edits[-1]) == as_pairs(created_with)
