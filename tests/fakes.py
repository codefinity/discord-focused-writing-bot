"""Fake driven ports, for testing use cases without Discord or a database."""

from dataclasses import replace

from bot.core.domain.errors import TryAgainLater
from bot.core.domain.pomodoro import PomodoroTimer
from bot.core.domain.temp_channel import TempChannel
from bot.core.ports.driven.channel_repository import ChannelRepository
from bot.core.ports.driven.muted_guests import MutedGuests
from bot.core.ports.driven.pomodoro_timers import PomodoroTimers
from bot.core.ports.driven.unnamed_channels import UnnamedChannels
from bot.core.ports.driven.voice_platform import VoiceChannelState, VoiceMember, VoicePlatform

GUILD_ID = 1
TRIGGER_ID = 10
OTHER_TRIGGER_ID = 11  # a second trigger channel, in another category
CHANNEL_ID = 600
HOST_ID = 100
GUEST_ID = 200
OTHER_GUEST_ID = 201


class FakePlatform(VoicePlatform):
    """Discord as a few dictionaries: who is in which voice channel, and each channel's settings."""

    def __init__(self) -> None:
        self.voice: dict[int, int] = {}  # member ID -> voice channel ID
        self.channels: dict[int, dict] = {}  # settings of each channel that exists
        self.created: dict[int, dict] = {}  # settings each channel was created with
        self.deleted: list[int] = []
        self.server_muted: set[int] = set()
        self.bots: set[int] = set()  # members who are bots
        self.user_limits_set: list[int] = []  # each user limit set after creation, in order
        self.names: dict[int, str] = {}  # member ID -> display name, if not 'Member <ID>'
        self.after_create = lambda: None  # lets a test act while a channel is created
        self.create_error: Exception | None = None
        self.move_error: Exception | None = None
        self.rate_limited = False
        self._last_id = 500

    async def create_voice_channel(self, *, guild_id, name, user_limit, in_category_of):
        if self.create_error is not None:
            raise self.create_error
        self._last_id += 1
        settings = {
            "guild_id": guild_id,
            "name": name,
            "user_limit": user_limit,
            "in_category_of": in_category_of,
        }
        self.created[self._last_id] = dict(settings)
        self.channels[self._last_id] = {**settings, "locked": False}
        self.after_create()
        return self._last_id

    async def delete_channel(self, channel_id):
        self.deleted.append(channel_id)
        self.channels.pop(channel_id, None)

    async def count_members(self, channel_id):
        if channel_id not in self.channels:
            return None
        return sum(1 for in_channel in self.voice.values() if in_channel == channel_id)

    async def is_member_in_channel(self, *, member_id, channel_id):
        return self.voice.get(member_id) == channel_id

    async def get_channel_state(self, channel_id):
        if channel_id not in self.channels:
            return None
        settings = self.channels[channel_id]
        return VoiceChannelState(
            name=settings["name"],
            user_limit=settings["user_limit"],
            members=tuple(
                VoiceMember(
                    member_id=member_id,
                    display_name=self.names.get(member_id, f"Member {member_id}"),
                    server_muted=member_id in self.server_muted,
                    is_bot=member_id in self.bots,
                )
                for member_id, in_channel in self.voice.items()
                if in_channel == channel_id
            ),
        )

    async def move_member(self, *, guild_id, member_id, channel_id):
        if self.move_error is not None:
            raise self.move_error
        if member_id not in self.voice:
            return False
        self.voice[member_id] = channel_id
        return True

    async def rename_channel(self, channel_id, name):
        if self.rate_limited:
            raise TryAgainLater(600.0)
        self.channels[channel_id]["name"] = name

    async def set_user_limit(self, channel_id, user_limit):
        self.user_limits_set.append(user_limit)
        self.channels[channel_id]["user_limit"] = user_limit

    async def set_locked(self, *, channel_id, host_id, locked):
        self.channels[channel_id]["locked"] = locked
        self.channels[channel_id]["lock_host_id"] = host_id

    async def hand_over_lock(self, *, channel_id, old_host_id, new_host_id):
        if self.rate_limited:
            raise TryAgainLater(600.0)
        settings = self.channels[channel_id]
        if settings["locked"] and settings.get("lock_host_id") == old_host_id:
            settings["lock_host_id"] = new_host_id

    async def disconnect_member(self, *, guild_id, member_id):
        self.voice.pop(member_id, None)

    async def set_server_mute(self, *, guild_id, member_id, muted):
        if member_id not in self.voice:
            return False
        if muted:
            self.server_muted.add(member_id)
        else:
            self.server_muted.discard(member_id)
        return True


class FakeRepository(ChannelRepository):
    def __init__(self) -> None:
        self.channels: dict[int, TempChannel] = {}
        self.ended: list[int] = []
        self.add_error: Exception | None = None

    @property
    def added(self) -> list[TempChannel]:
        return list(self.channels.values())

    async def add(self, channel):
        if self.add_error is not None:
            raise self.add_error
        self.channels[channel.channel_id] = channel

    async def end(self, channel_id):
        if channel_id in self.channels and channel_id not in self.ended:
            self.ended.append(channel_id)

    async def set_host(self, channel_id, host_id):
        if channel_id in self.channels and channel_id not in self.ended:
            self.channels[channel_id] = replace(self.channels[channel_id], host_id=host_id)

    async def get_open(self, channel_id):
        if channel_id in self.ended:
            return None
        return self.channels.get(channel_id)

    async def get_open_hosted_by(self, host_id):
        open_channels = [c for c in await self.list_open() if c.host_id == host_id]
        assert len(open_channels) <= 1, "a member hosts at most one open channel"
        return open_channels[0] if open_channels else None

    async def list_open(self):
        return [c for c in self.channels.values() if c.channel_id not in self.ended]


class FakeMutedGuests(MutedGuests):
    def __init__(self) -> None:
        self.channels: dict[int, int] = {}  # member ID -> channel they were muted in

    async def add(self, member_id, channel_id):
        self.channels[member_id] = channel_id

    async def channel_of(self, member_id):
        return self.channels.get(member_id)

    async def remove(self, member_id):
        self.channels.pop(member_id, None)


class FakeUnnamedChannels(UnnamedChannels):
    def __init__(self) -> None:
        self.channel_ids: set[int] = set()

    async def add(self, channel_id):
        self.channel_ids.add(channel_id)

    async def remove(self, channel_id):
        if channel_id not in self.channel_ids:
            return False
        self.channel_ids.remove(channel_id)
        return True

    async def contains(self, channel_id):
        return channel_id in self.channel_ids


class FakePomodoroTimers(PomodoroTimers):
    def __init__(self) -> None:
        self.timers: dict[int, PomodoroTimer] = {}

    async def get(self, member_id):
        return self.timers.get(member_id)

    async def save(self, timer):
        self.timers[timer.member_id] = timer

    async def remove(self, member_id):
        self.timers.pop(member_id, None)

    async def list_in_channel(self, channel_id):
        return [timer for timer in self.timers.values() if timer.channel_id == channel_id]


def open_channel(
    platform: FakePlatform,
    repository: FakeRepository,
    *,
    channel_id: int = CHANNEL_ID,
    host_id: int = HOST_ID,
    members: tuple[int, ...] = (HOST_ID, GUEST_ID),
) -> TempChannel:
    """Set up an open temporary channel that exists in Discord, with members in it."""
    channel = TempChannel(
        channel_id=channel_id, guild_id=GUILD_ID, host_id=host_id, name="Chill room", topic=None
    )
    repository.channels[channel_id] = channel
    platform.channels[channel_id] = {"name": "Chill room", "user_limit": 5, "locked": False}
    for member_id in members:
        platform.voice[member_id] = channel_id
    return channel
