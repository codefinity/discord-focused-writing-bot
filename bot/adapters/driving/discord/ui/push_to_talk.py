"""Discord UI for push-to-talk: the card in each new channel, and the setup help behind its button.

Every channel the bot creates denies Use Voice Activity, so its members are
heard only while they hold their push-to-talk key (see voice_platform.py). A
bot can only answer someone privately in reply to a click, not when they join
a voice channel, so the card has a button whose reply only the member who
clicked it sees (the user's choice).
"""

import discord

from bot.adapters.driving.discord.ui.messages import reply

CARD_TEXT = (
    "\N{MICROPHONE} This channel uses **push-to-talk**: you're heard only while you hold "
    "your push-to-talk key. Click the button below to see how to set it up."
)

HELP_TEXT = """\
**How to set up push-to-talk**

**In the Discord app on a computer**
1. Open **User Settings** (the \N{GEAR}\N{VARIATION SELECTOR-16} next to your name, at the bottom left).
2. Go to **Voice & Video**, and set **Input Mode** to **Push to Talk**.
3. Under **Shortcut**, click **Record Keybind**, press the key or mouse button you want, \
then click **Stop Recording**.
4. Hold it while you talk. It works even when Discord isn't the window in front.

**Good choices** (they don't type anything, so you can keep working in other apps)
- A spare **side button on your mouse**: the easiest to reach.
- **Right Ctrl** on Windows or Linux, or **Right Option** on a Mac.
- **Pause**, if your keyboard has one.

**Good combinations**, if you'd rather hold two keys (press them together while recording). \
Use only these keys, so nothing types:
- **Ctrl + Alt** on Windows or Linux.
- **Control + Option** on a Mac.
- **Ctrl + Shift** on Windows or Linux, unless it switches your keyboard layout.

**Avoid** letters, numbers and Space, which type in your other apps while you hold them; \
Caps Lock, Num Lock and Scroll Lock, which switch something on or off each time; \
Alt on Windows, which can open menus; and F5, which reloads pages. \
Avoid combinations with a letter or number too, such as Ctrl + S: the app you're working in \
still gets them, so it would save, print or open tabs while you talk. \
Alt + Shift, Ctrl + Space and Windows + Space switch your keyboard language.

**On a phone:** set **Input Mode** to **Push to Talk** in the app's voice settings, \
if Discord hasn't already, then hold the talk button at the bottom of the voice screen.

**In a web browser:** push-to-talk works only while the Discord tab is in front, \
so the app is better for focused writing.

If you're still on push-to-talk after you leave, set **Input Mode** back to **Voice Activity**."""


async def post_push_to_talk_card(channel: discord.VoiceChannel) -> None:
    """Tell the members of a new channel that it uses push-to-talk, with a button for the setup help."""
    view = PushToTalkHelpView()
    await channel.send(
        embed=discord.Embed(description=CARD_TEXT, colour=discord.Colour.blurple()),
        view=view,
        allowed_mentions=discord.AllowedMentions.none(),
    )
    # The PushToTalkHelpView registered in setup_hook handles clicks on every
    # card, including cards posted before a restart (see post_control_panel).
    view.stop()


class PushToTalkHelpView(discord.ui.View):
    """The card's button. Anyone may click it: the help changes nothing."""

    def __init__(self) -> None:
        super().__init__(timeout=None)

    @discord.ui.button(
        label="How do I set up push-to-talk?",
        emoji="\N{MICROPHONE}",
        style=discord.ButtonStyle.danger,  # red, so members notice it (the user's choice)
        custom_id="tempvoice:pushtotalk",
    )
    async def help(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await reply(interaction, HELP_TEXT)
