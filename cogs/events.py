import time
from asyncio import sleep as asleep

import discord
from discord.ext import commands

from constants import (
    BOT_VERSION,
    GUILD_ID,
    HONEYPOT_CHANNEL_ID,
    LOG_CHANNEL_ID,
    SUS_ROLE_ID,
)
from JuiceBot import JuiceBot
from logger import LOGGER
from utils import error_embed


async def setup(bot: JuiceBot):
    await bot.add_cog(EventsCog(bot))


class EventsCog(commands.Cog):

    def __init__(self, bot: JuiceBot):
        self.bot = bot
        self.reactions = [
            ("<:bedge:1072508860046250024>", "🛏️"),
            ("<:catsleep:1077225171569606748>", "🛏️"),
            ("<:bed:1117936940432490496>", "☀️"),
            ("🛏️", "<:bedge:1072508860046250024>")
        ]
        self.deleted_messages = []
        self.next_deleted_message_log_time = 0


    @commands.Cog.listener()
    async def on_ready(self):
        LOGGER.info(f"[v{BOT_VERSION}] Bot connected as {self.bot.user.name if self.bot.user else 'unknown bot'}.")


    async def delete_and_remove_access(self, message: discord.Message, source: str):
        if message.guild is None or not type(message.author) is discord.Member:
            return
        message_content = f"Message: {message.content or 'None'}"
        filenames = f"Filenames: {', '.join(attachment.filename for attachment in message.attachments) if len(message.attachments) else 'None'}"
        LOGGER.warning(f"[{source}] Detected potential spam message from user {message.author} ({message.author.id}), deleting and removing the user's access. {message_content}; {filenames}")
        sus_role = message.guild.get_role(SUS_ROLE_ID)
        if sus_role:
            await message.author.add_roles(sus_role)
        await message.delete()


    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot:
            return
        if message.guild is None:
            LOGGER.info(f"DM from {message.author}: {message.content}")
        if message.guild is None or message.guild.id != GUILD_ID:
            return

        # AutoReact
        for trigger, reaction in self.reactions:
            if message.content == trigger:
                await message.add_reaction(reaction)

        # Spambot prevention
        has_mentions = len(message.role_mentions) > 0 or "@everyone" in message.content or "@here" in message.content
        is_all_jpg = len(message.attachments) > 0 and all(attachment.content_type == "image/jpeg" for attachment in message.attachments)
        if message.content == "" and len(message.attachments) == 4 and is_all_jpg:
            return await self.delete_and_remove_access(message, "4jpg")
        if has_mentions and is_all_jpg:
            return await self.delete_and_remove_access(message, "jpg+role_mentions")
        if message.content.count('|') >= 100:
            return await self.delete_and_remove_access(message, "spoilers")
        if message.content.count("imgur") == 4:
            return await self.delete_and_remove_access(message, "4imgur")
        if "discord.gg/" in message.content and has_mentions:
            return await self.delete_and_remove_access(message, "dgg+role_mentions")
        if message.channel.id == HONEYPOT_CHANNEL_ID:
            return await self.delete_and_remove_access(message, "honeypot")


    @commands.Cog.listener()
    async def on_bulk_message_delete(self, messages: list[discord.Message]):
        if messages[0].guild is None or messages[0].guild.id != GUILD_ID:
            return
        if len(messages) > 1:
            await self.send_multiple_deleted_messages_log(messages)
        else:
            await self.send_deleted_message_log(messages[0])


    @commands.Cog.listener()
    async def on_message_delete(self, message: discord.Message):
        if message.guild is None or message.guild.id != GUILD_ID or message.channel.id == LOG_CHANNEL_ID or message.is_system():
            return
        current_timestamp = time.time()
        self.next_deleted_message_log_time = current_timestamp
        self.deleted_messages.append(message)
        await asleep(5)
        if self.next_deleted_message_log_time == current_timestamp:
            if len(self.deleted_messages) == 1:
                await self.send_deleted_message_log(self.deleted_messages[0])
            else:
                await self.send_multiple_deleted_messages_log(self.deleted_messages)
            self.deleted_messages = []


    async def send_deleted_message_log(self, message: discord.Message):
        embed = error_embed(title="Message deleted", description=message.content or "No content.")
        embed.set_author(name=f"{message.author} ({message.author.id})", icon_url=message.author.avatar.url if message.author.avatar else None)
        if len(message.attachments) != 0:
            embed.add_field(name="Attachments", value=', '.join(attachment.filename for attachment in message.attachments), inline=False)
        embed.add_field(name="Channel", value=f"<#{message.channel.id}>")
        await self.bot.send_log(embed=embed)


    async def send_multiple_deleted_messages_log(self, messages: list[discord.Message]):
        messages.sort(key=lambda message: message.created_at)
        first = messages[0]
        rest = messages[1:]

        # Content
        if all(message.content == "" for message in messages):
            contents = "No content."
        elif all(message.content == first.content for message in rest):
            contents = f"Content: ```{first.content}```"
        elif sum(len(message.content) for message in messages) + 6 * len(messages) > 4000:
            contents = "Content too large to display."
        else:
            contents = "Content: " + ''.join(f"```{message.content}```" for message in messages if message.content != "")
        embed = error_embed(title="Messages deleted", description=f"{len(messages)} messages deleted.\n{contents}")

        # Attachments
        def has_same_filenames(message: discord.Message):
            return len(message.attachments) == len(first.attachments) and all(attachment.filename == first.attachments[i].filename for i, attachment in enumerate(message.attachments))

        if all(has_same_filenames(message) for message in messages):
            embed.add_field(name="Attachments", value=', '.join(attachment.filename for attachment in first.attachments), inline=False)

        # Channels
        if all(message.channel.id == first.channel.id for message in rest):
            channels = f"<#{first.channel.id}>"
        else:
            channels = ', '.join(f"<#{message.channel.id}>" for message in messages)
        embed.add_field(name="Channels", value=channels)

        # Users
        if all(message.author.id == first.author.id for message in rest):
            embed.set_author(name=f"{first.author} ({first.author.id})", icon_url=first.author.avatar.url if first.author.avatar else None)
        else:
            embed.add_field(name="Users", value=', '.join(message.author.mention for message in messages), inline=False)
        await self.bot.send_log(embed=embed)


    # TODO: add bot detection from reactions
