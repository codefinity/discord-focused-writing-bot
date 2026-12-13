"""Starts the bot.

This is the composition root: the only place that reads the configuration and
decides which adapters the core uses.
"""

import asyncio
import os
from dataclasses import dataclass
from pathlib import Path

import discord
from dotenv import load_dotenv

from bot.adapters.driven.discord.voice_platform import DiscordVoicePlatform
from bot.adapters.driven.memory.muted_guests import InMemoryMutedGuests
from bot.adapters.driven.memory.pomodoro_timers import InMemoryPomodoroTimers
from bot.adapters.driven.memory.unnamed_channels import InMemoryUnnamedChannels
from bot.adapters.driven.sqlite.channel_repository import SqliteChannelRepository
from bot.adapters.driving.discord.client import TempVoiceClient
from bot.adapters.driving.discord.use_cases import UseCases
from bot.core.ports.driven.channel_repository import ChannelRepository
from bot.core.use_cases.commands.add_pomodoro_time import AddPomodoroTime
from bot.core.use_cases.commands.close_channel import CloseChannel
from bot.core.use_cases.commands.close_empty_channel import CloseEmptyChannel
from bot.core.use_cases.commands.close_unnamed_channel import CloseUnnamedChannel
from bot.core.use_cases.commands.create_channel import CreateChannel
from bot.core.use_cases.commands.delete_abandoned_pomodoro import DeleteAbandonedPomodoro
from bot.core.use_cases.commands.delete_channel_pomodoros import DeleteChannelPomodoros
from bot.core.use_cases.commands.delete_pomodoro import DeletePomodoro
from bot.core.use_cases.commands.end_deleted_channel import EndDeletedChannel
from bot.core.use_cases.commands.kick_guest import KickGuest
from bot.core.use_cases.commands.lock_channel import LockChannel
from bot.core.use_cases.commands.mute_guest import MuteGuest
from bot.core.use_cases.commands.reconcile import Reconcile
from bot.core.use_cases.commands.release_mute import ReleaseMute
from bot.core.use_cases.commands.rename_channel import RenameChannel
from bot.core.use_cases.commands.set_name_and_limit import SetNameAndLimit
from bot.core.use_cases.commands.set_user_limit import SetUserLimit
from bot.core.use_cases.commands.start_pomodoro import StartPomodoro
from bot.core.use_cases.commands.transfer_ownership import TransferOwnership
from bot.core.use_cases.commands.unlock_channel import UnlockChannel
from bot.core.use_cases.commands.unmute_guest import UnmuteGuest
from bot.core.use_cases.queries.get_hosted_channel import GetHostedChannel
from bot.core.use_cases.queries.get_pomodoro import GetPomodoro
from bot.core.use_cases.queries.list_guests import ListGuests
from bot.core.use_cases.queries.should_offer_coworking import ShouldOfferCoworking


@dataclass(frozen=True)
class Settings:
    token: str
    trigger_channel_ids: frozenset[int]
    bug_report_channel_id: int | None
    database_path: Path


def parse_channel_ids(raw: str) -> frozenset[int]:
    """Parse channel IDs separated by commas, or raise ValueError.

    Spaces and empty entries (such as a trailing comma) are ignored.
    """
    entries = [entry.strip() for entry in raw.split(",") if entry.strip()]
    if not entries or not all(entry.isdecimal() for entry in entries):
        raise ValueError(f"not a list of channel IDs: {raw!r}")
    return frozenset(int(entry) for entry in entries)


def parse_optional_channel_id(raw: str) -> int | None:
    """Parse one channel ID, or return None if it is blank. Raise ValueError otherwise."""
    entry = raw.strip()
    if not entry:
        return None
    if not entry.isdecimal():
        raise ValueError(f"not a channel ID: {raw!r}")
    return int(entry)


def load_settings() -> Settings:
    """Read the settings from the environment, after loading them from .env."""
    load_dotenv()

    token = os.getenv("DISCORD_TOKEN", "").strip()
    if not token:
        raise SystemExit("DISCORD_TOKEN is not set. Add the bot's token to the .env file.")

    try:
        trigger_channel_ids = parse_channel_ids(os.getenv("TRIGGER_CHANNEL_IDS", ""))
    except ValueError:
        raise SystemExit(
            "TRIGGER_CHANNEL_IDS must list the numeric IDs of the trigger voice channels, "
            "separated by commas."
        ) from None

    try:
        bug_report_channel_id = parse_optional_channel_id(os.getenv("BUG_REPORT_CHANNEL_ID", ""))
    except ValueError:
        raise SystemExit(
            "BUG_REPORT_CHANNEL_ID must be the numeric ID of the channel for bug reports, or empty."
        ) from None

    return Settings(
        token=token,
        trigger_channel_ids=trigger_channel_ids,
        bug_report_channel_id=bug_report_channel_id,
        database_path=Path(os.getenv("DATABASE_PATH", "bot.db")),
    )


def build_use_cases(
    client: TempVoiceClient, repository: ChannelRepository, trigger_channel_ids: frozenset[int]
) -> UseCases:
    platform = DiscordVoicePlatform(client)
    muted_guests = InMemoryMutedGuests()
    unnamed_channels = InMemoryUnnamedChannels()
    pomodoro_timers = InMemoryPomodoroTimers()
    close_empty_channel = CloseEmptyChannel(platform=platform, repository=repository)
    return UseCases(
        create_channel=CreateChannel(
            platform=platform,
            repository=repository,
            unnamed_channels=unnamed_channels,
            trigger_channel_ids=trigger_channel_ids,
        ),
        set_name_and_limit=SetNameAndLimit(
            platform=platform, repository=repository, unnamed_channels=unnamed_channels
        ),
        close_channel=CloseChannel(platform=platform, repository=repository),
        rename_channel=RenameChannel(platform=platform, repository=repository),
        set_user_limit=SetUserLimit(platform=platform, repository=repository),
        kick_guest=KickGuest(platform=platform, repository=repository),
        lock_channel=LockChannel(platform=platform, repository=repository),
        unlock_channel=UnlockChannel(platform=platform, repository=repository),
        mute_guest=MuteGuest(platform=platform, repository=repository, muted_guests=muted_guests),
        unmute_guest=UnmuteGuest(platform=platform, repository=repository, muted_guests=muted_guests),
        transfer_ownership=TransferOwnership(
            platform=platform, repository=repository, muted_guests=muted_guests
        ),
        start_pomodoro=StartPomodoro(pomodoro_timers=pomodoro_timers, platform=platform),
        add_pomodoro_time=AddPomodoroTime(pomodoro_timers=pomodoro_timers),
        delete_pomodoro=DeletePomodoro(pomodoro_timers=pomodoro_timers),
        delete_abandoned_pomodoro=DeleteAbandonedPomodoro(pomodoro_timers=pomodoro_timers, platform=platform),
        delete_channel_pomodoros=DeleteChannelPomodoros(pomodoro_timers=pomodoro_timers),
        close_empty_channel=close_empty_channel,
        close_unnamed_channel=CloseUnnamedChannel(
            platform=platform, repository=repository, unnamed_channels=unnamed_channels
        ),
        end_deleted_channel=EndDeletedChannel(repository=repository),
        reconcile=Reconcile(repository=repository, close_empty_channel=close_empty_channel),
        release_mute=ReleaseMute(platform=platform, muted_guests=muted_guests),
        get_hosted_channel=GetHostedChannel(platform=platform, repository=repository),
        list_guests=ListGuests(platform=platform, repository=repository, muted_guests=muted_guests),
        should_offer_coworking=ShouldOfferCoworking(
            repository=repository, unnamed_channels=unnamed_channels, pomodoro_timers=pomodoro_timers
        ),
        get_pomodoro=GetPomodoro(pomodoro_timers=pomodoro_timers),
    )


async def run(settings: Settings) -> None:
    repository = await SqliteChannelRepository.open(settings.database_path)
    try:
        client = TempVoiceClient(
            trigger_channel_ids=settings.trigger_channel_ids,
            bug_report_channel_id=settings.bug_report_channel_id,
        )
        client.use_cases = build_use_cases(client, repository, settings.trigger_channel_ids)
        async with client:
            await client.start(settings.token)
    finally:
        await repository.close()


def main() -> None:
    settings = load_settings()
    discord.utils.setup_logging()
    try:
        asyncio.run(run(settings))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
