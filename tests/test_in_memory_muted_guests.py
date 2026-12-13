import asyncio

from bot.adapters.driven.memory.muted_guests import InMemoryMutedGuests


def test_remembers_and_forgets_where_a_guest_was_muted():
    async def scenario():
        muted_guests = InMemoryMutedGuests()
        await muted_guests.add(200, 600)
        remembered = await muted_guests.channel_of(200)
        await muted_guests.remove(200)
        await muted_guests.remove(200)  # forgetting twice is harmless
        return remembered, await muted_guests.channel_of(200)

    assert asyncio.run(scenario()) == (600, None)
