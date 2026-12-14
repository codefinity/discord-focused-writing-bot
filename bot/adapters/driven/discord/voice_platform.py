"""Makes the changes the core asks for in Discord (driven adapter for the VoicePlatform port)."""

from collections.abc import Awaitable, Mapping
from typing import Any

import discord

from bot.core.domain.errors import TryAgainLater
from bot.core.ports.driven.voice_platform import VoiceChannelState, VoiceMember, VoicePlatform

AUDIT_LOG_REASON = "Temporary voice channel"

# Discord's error code for moving or muting a member who is not connected to voice.
TARGET_NOT_CONNECTED_TO_VOICE = 40032

Overwrites = Mapping[discord.Role | discord.Member | discord.Object, discord.PermissionOverwrite]


class DiscordVoicePlatform(VoicePlatform):
    def __init__(self, client: discord.Client) -> None:
        self._client = client

    async def create_voice_channel(
        self,
        *,
        guild_id: int,
        name: str,
        user_limit: int,
        in_category_of: int,
    ) -> int:
        guild = self._guild(guild_id)
        anchor = guild.get_channel(in_category_of)
        category = anchor.category if anchor is not None else None

        # Discord limits how many channels a bot can create in a server over 24
        # hours, and can then refuse for hours.
        channel = await _within_rate_limit(
            guild.create_voice_channel(
                name,
                category=category,
                overwrites=_new_channel_overwrites(guild, category),
                user_limit=user_limit,
                reason=AUDIT_LOG_REASON,
            )
        )
        return channel.id

    async def delete_channel(self, channel_id: int) -> None:
        channel = self._client.get_channel(channel_id)
        if isinstance(channel, discord.abc.GuildChannel):
            await self._delete(channel)

    async def count_members(self, channel_id: int) -> int | None:
        channel = self._client.get_channel(channel_id)
        if not isinstance(channel, discord.VoiceChannel):
            return None
        return len(channel.voice_states)

    async def is_member_in_channel(self, *, member_id: int, channel_id: int) -> bool:
        channel = self._client.get_channel(channel_id)
        return isinstance(channel, discord.VoiceChannel) and member_id in channel.voice_states

    async def get_channel_state(self, channel_id: int) -> VoiceChannelState | None:
        channel = self._client.get_channel(channel_id)
        if not isinstance(channel, discord.VoiceChannel):
            return None
        return VoiceChannelState(
            name=channel.name,
            user_limit=channel.user_limit,
            members=tuple(
                VoiceMember(
                    member_id=member.id,
                    display_name=member.display_name,
                    server_muted=member.voice is not None and member.voice.mute,
                    is_bot=member.bot,
                )
                for member in channel.members
            ),
        )

    async def move_member(self, *, guild_id: int, member_id: int, channel_id: int) -> bool:
        guild = self._guild(guild_id)
        channel = self._voice_channel(channel_id)

        # discord.py keeps every member who is in a voice channel in its cache,
        # so a member missing from it is not connected to voice.
        member = guild.get_member(member_id)
        if member is None:
            return False

        try:
            await member.move_to(channel, reason=AUDIT_LOG_REASON)
        except discord.HTTPException as error:
            if error.code == TARGET_NOT_CONNECTED_TO_VOICE:
                return False
            raise
        return True

    async def rename_channel(self, channel_id: int, name: str) -> None:
        channel = self._voice_channel(channel_id)
        await _within_rate_limit(channel.edit(name=name, reason=AUDIT_LOG_REASON))

    async def set_user_limit(self, channel_id: int, user_limit: int) -> None:
        channel = self._voice_channel(channel_id)
        await _within_rate_limit(channel.edit(user_limit=user_limit, reason=AUDIT_LOG_REASON))

    async def set_locked(self, *, channel_id: int, host_id: int, locked: bool) -> None:
        channel = self._voice_channel(channel_id)
        guild = channel.guild
        category_overwrites: Overwrites = channel.category.overwrites if channel.category else {}
        overwrites = dict(channel.overwrites)

        # Locking denies Connect to @everyone and to every role with its own
        # overwrite in the channel, because a role that allows Connect would
        # still get in. It allows Connect to the host, so they can rejoin, and
        # to the bot: its own roles lose Connect too, and Discord answers every
        # request about a voice channel the bot cannot connect to with Missing
        # Access, so the bot could no longer unlock, rename or even delete it.
        # A member's own overwrite beats every role's.
        # Unlocking sets Connect for each of them back to the category's value.
        roles = {guild.default_role}
        roles.update(target for target in overwrites if isinstance(target, discord.Role))
        for role in roles:
            connect = False if locked else _category_connect(category_overwrites, role.id)
            _set_connect(overwrites, role, connect)

        host = (
            _target_with_id(overwrites, host_id)
            or guild.get_member(host_id)
            or discord.Object(id=host_id, type=discord.Member)
        )
        bot = _target_with_id(overwrites, guild.me.id) or guild.me
        for member in (host, bot):
            connect = True if locked else _category_connect(category_overwrites, member.id)
            _set_connect(overwrites, member, connect)

        await _within_rate_limit(
            channel.edit(
                overwrites={target: o for target, o in overwrites.items() if not o.is_empty()},
                reason=AUDIT_LOG_REASON,
            )
        )

    async def hand_over_lock(self, *, channel_id: int, old_host_id: int, new_host_id: int) -> None:
        channel = self._voice_channel(channel_id)
        category_overwrites: Overwrites = channel.category.overwrites if channel.category else {}
        overwrites = dict(channel.overwrites)

        # Locking allows Connect to the host; unlocking sets it back to the
        # category's value. So the channel is locked if the old host is
        # allowed Connect where the category does not allow it to them.
        old_host = _target_with_id(overwrites, old_host_id)
        if (
            old_host is None
            or overwrites[old_host].connect is not True
            or _category_connect(category_overwrites, old_host_id) is True
        ):
            return

        _set_connect(overwrites, old_host, _category_connect(category_overwrites, old_host_id))
        new_host = (
            _target_with_id(overwrites, new_host_id)
            or channel.guild.get_member(new_host_id)
            or discord.Object(id=new_host_id, type=discord.Member)
        )
        _set_connect(overwrites, new_host, True)
        await _within_rate_limit(
            channel.edit(
                overwrites={target: o for target, o in overwrites.items() if not o.is_empty()},
                reason=AUDIT_LOG_REASON,
            )
        )

    async def disconnect_member(self, *, guild_id: int, member_id: int) -> None:
        member = self._guild(guild_id).get_member(member_id)
        if member is None or member.voice is None:
            return
        try:
            await member.move_to(None, reason=AUDIT_LOG_REASON)
        except discord.HTTPException as error:
            if error.code != TARGET_NOT_CONNECTED_TO_VOICE:
                raise

    async def set_server_mute(self, *, guild_id: int, member_id: int, muted: bool) -> bool:
        member = self._guild(guild_id).get_member(member_id)
        if member is None or member.voice is None:
            return False
        try:
            await member.edit(mute=muted, reason=AUDIT_LOG_REASON)
        except discord.HTTPException as error:
            if error.code == TARGET_NOT_CONNECTED_TO_VOICE:
                return False
            raise
        return True

    def _guild(self, guild_id: int) -> discord.Guild:
        guild = self._client.get_guild(guild_id)
        if guild is None:
            raise LookupError(f"The bot is not in server {guild_id}")
        return guild

    def _voice_channel(self, channel_id: int) -> discord.VoiceChannel:
        channel = self._client.get_channel(channel_id)
        if not isinstance(channel, discord.VoiceChannel):
            raise LookupError(f"Voice channel {channel_id} not found")
        return channel

    @staticmethod
    async def _delete(channel: discord.abc.GuildChannel) -> None:
        try:
            await channel.delete(reason=AUDIT_LOG_REASON)
        except discord.NotFound:
            pass  # Already deleted.


async def _within_rate_limit[T](change: Awaitable[T]) -> T:
    """Await a change, turning a long Discord rate limit into TryAgainLater.

    The client is created with max_ratelimit_timeout, so discord.py raises
    RateLimited instead of waiting, for example, 10 minutes for a third rename.
    """
    try:
        return await change
    except discord.RateLimited as error:
        raise TryAgainLater(error.retry_after) from error


def _new_channel_overwrites(
    guild: discord.Guild, category: discord.CategoryChannel | None
) -> dict[Any, discord.PermissionOverwrite]:
    """The permission overwrites for a new channel.

    discord.py creates channels with no permission overwrites, so a channel in
    a private category would be visible to everyone: the category's are
    copied. Set Voice Channel Status is then denied to @everyone and to every
    role and member the category names, the host included (the user's choice),
    so nobody can change the status Discord shows under the channel's name (the
    bot sets none at present). It is allowed to the bot's own member, whose
    overwrite beats its roles', because Discord refuses an overwrite edit that
    sets a permission the bot lacks in the channel. Discord does not apply
    overwrites to members with Administrator.

    Use Voice Activity is left as the category sets it (the user's choice).
    Denying it made members use push-to-talk, but Discord then switched their
    own Input Mode to Push to Talk for every channel and server, and kept it
    after they left.
    """
    source: Overwrites = category.overwrites if category is not None else {}
    # Copies, so the category's own overwrites are never changed.
    overwrites = {
        target: discord.PermissionOverwrite.from_pair(*overwrite.pair())
        for target, overwrite in source.items()
    }
    for target in [guild.default_role, *overwrites]:
        if target.id != guild.me.id:
            _set_permissions(overwrites, target, set_voice_channel_status=False)
    bot = _target_with_id(overwrites, guild.me.id) or guild.me
    _set_permissions(overwrites, bot, set_voice_channel_status=True)
    return overwrites


def _set_permissions(
    overwrites: dict[Any, discord.PermissionOverwrite], target: Any, **permissions: bool | None
) -> None:
    overwrite = overwrites.get(target) or discord.PermissionOverwrite()
    overwrite.update(**permissions)
    overwrites[target] = overwrite


def _target_with_id(overwrites: Overwrites, target_id: int) -> Any:
    return next((target for target in overwrites if target.id == target_id), None)


def _set_connect(overwrites: dict[Any, discord.PermissionOverwrite], target: Any, connect: bool | None) -> None:
    overwrite = overwrites.get(target) or discord.PermissionOverwrite()
    overwrite.connect = connect
    overwrites[target] = overwrite


def _category_connect(category_overwrites: Overwrites, target_id: int) -> bool | None:
    target = _target_with_id(category_overwrites, target_id)
    return category_overwrites[target].connect if target is not None else None
