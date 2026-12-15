import os
import sqlite3
import logging

import discord
from discord import app_commands
from discord.ext import commands, tasks

TOKEN = os.getenv("DISCORD_TOKEN", "").strip()
OWNER_IDS = {1426024743282147358, 1356498767788118099, 1129693551584882771}

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
logger = logging.getLogger("bot")

db = sqlite3.connect("voice_lock.sqlite3")
db.execute("""CREATE TABLE IF NOT EXISTS voice_lock (
    guild_id INTEGER PRIMARY KEY,
    channel_id INTEGER NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1)""")
db.commit()


class Bot(commands.Bot):
    def __init__(self):
        super().__init__(command_prefix=commands.when_mentioned, intents=discord.Intents.default())
        self.targets = dict(db.execute("SELECT guild_id, channel_id FROM voice_lock WHERE enabled = 1"))

    async def setup_hook(self):
        await self.tree.sync()
        self.voice_monitor.start()

    async def connect_voice(self, guild_id: int):
        guild = self.get_guild(guild_id)
        channel = guild and guild.get_channel(self.targets.get(guild_id))
        if not isinstance(channel, (discord.VoiceChannel, discord.StageChannel)):
            return
        client = guild.voice_client
        if client and client.is_connected():
            if client.channel.id != channel.id:
                await client.move_to(channel)
        else:
            await channel.connect(timeout=20, reconnect=True)

    @tasks.loop(seconds=10)
    async def voice_monitor(self):
        for guild_id in list(self.targets):
            try:
                await self.connect_voice(guild_id)
            except Exception:
                logger.exception("Không thể vào voice ở server %s", guild_id)

    @voice_monitor.before_loop
    async def before_voice_monitor(self):
        await self.wait_until_ready()


bot = Bot()


def owner_only():
    return app_commands.check(lambda i: i.user.id in OWNER_IDS)


@bot.tree.command(name="sen", description="Gửi tin nhắn vào kênh hiện tại.")
@owner_only()
async def sen(interaction: discord.Interaction, noi_dung: str):
    await interaction.response.defer(ephemeral=True)
    await interaction.channel.send(noi_dung, allowed_mentions=discord.AllowedMentions.none())
    await interaction.followup.send("✅ Đã gửi.")


@bot.tree.command(name="join", description="Khóa bot vào phòng voice của bạn.")
@app_commands.guild_only()
@owner_only()
async def join(interaction: discord.Interaction):
    if not interaction.user.voice:
        await interaction.response.send_message("Bạn cần vào phòng voice trước.", ephemeral=True)
        return
    await interaction.response.defer(ephemeral=True)
    channel = interaction.user.voice.channel
    bot.targets[interaction.guild_id] = channel.id
    db.execute("INSERT OR REPLACE INTO voice_lock VALUES (?, ?, 1)", (interaction.guild_id, channel.id))
    db.commit()
    await bot.connect_voice(interaction.guild_id)
    await interaction.followup.send(f"🔒 Đã khóa tại {channel.mention}.")


@bot.tree.command(name="leave", description="Tắt khóa và rời voice.")
@app_commands.guild_only()
@owner_only()
async def leave(interaction: discord.Interaction):
    await interaction.response.defer(ephemeral=True)
    bot.targets.pop(interaction.guild_id, None)
    db.execute("DELETE FROM voice_lock WHERE guild_id = ?", (interaction.guild_id,))
    db.commit()
    if interaction.guild.voice_client:
        await interaction.guild.voice_client.disconnect(force=True)
    await interaction.followup.send("🔓 Đã rời voice.")


@bot.tree.command(name="av", description="Đổi avatar của bot.")
@app_commands.describe(anh="Ảnh PNG, JPG hoặc GIF")
@owner_only()
async def av(interaction: discord.Interaction, anh: discord.Attachment):
    if anh.content_type not in ("image/png", "image/jpeg", "image/gif"):
        await interaction.response.send_message("Chỉ nhận ảnh PNG, JPG hoặc GIF.", ephemeral=True)
        return
    await interaction.response.defer(ephemeral=True)
    await bot.user.edit(avatar=await anh.read())
    await interaction.followup.send("✅ Đã đổi avatar.")


@bot.tree.command(name="cs", description="Sửa tin nhắn của bot trong kênh này.")
@app_commands.describe(id="ID tin nhắn cần sửa", noi_dung="Nội dung mới")
@owner_only()
async def cs(interaction: discord.Interaction, id: str, noi_dung: app_commands.Range[str, 1, 2000]):
    await interaction.response.defer(ephemeral=True)
    try:
        message = await interaction.channel.fetch_message(int(id.strip()))
    except (ValueError, discord.NotFound):
        await interaction.followup.send("❌ Không tìm thấy tin nhắn trong kênh này.")
        return
    if message.author.id != bot.user.id:
        await interaction.followup.send("❌ Bot chỉ sửa được tin nhắn do chính nó gửi.")
        return
    await message.edit(content=noi_dung, allowed_mentions=discord.AllowedMentions.none())
    await interaction.followup.send("✅ Đã sửa.")


@bot.tree.error
async def on_error(interaction: discord.Interaction, error: app_commands.AppCommandError):
    if isinstance(error, app_commands.CheckFailure):
        message = "⛔ Bạn không có quyền dùng lệnh này."
    else:
        logger.error("Lỗi lệnh", exc_info=error)
        message = "❌ Lệnh bị lỗi, xem log."
    if interaction.response.is_done():
        await interaction.followup.send(message, ephemeral=True)
    else:
        await interaction.response.send_message(message, ephemeral=True)


if not TOKEN:
    raise RuntimeError("Thiếu biến môi trường DISCORD_TOKEN.")
bot.run(TOKEN)
