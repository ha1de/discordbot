import discord
from discord.ext import commands
from dotenv import load_dotenv
import os
import re
from datetime import datetime

load_dotenv()
token = os.getenv('DISCORD_TOKEN')

intents = discord.Intents.default()
intents.message_content = True
intents.reactions = True
bot = commands.Bot(command_prefix="!", intents=intents)

POINTS_CHANNEL_NAME = "player-points"

last_bot_message = None  # Track the last bot status message


async def calculate_points(channel: discord.TextChannel):
    """Scan full history and calculate points."""
    points = {}  # {user_id: {"daily": int, "total": int}}
    today = datetime.utcnow().date()

    async for msg in channel.history(limit=None, oldest_first=True):
        if msg.author.bot:
            continue

        mentions = re.findall(r"<@!?(\d+)>", msg.content)
        amount_match = re.search(r"\+(\d+)\s*Point", msg.content, re.IGNORECASE)

        if not mentions or not amount_match:
            continue

        amount = int(amount_match.group(1))

        for uid in mentions:
            uid = int(uid)
            if uid not in points:
                points[uid] = {"daily": 0, "total": 0}

            points[uid]["total"] += amount
            if msg.created_at.date() == today:
                points[uid]["daily"] += amount

    return points


@bot.event
async def on_ready():
    print(f"Bot connected as {bot.user}")


@bot.event
async def on_message(message: discord.Message):
    global last_bot_message

    if message.author.bot:
        return

    if message.channel.name == POINTS_CHANNEL_NAME:
        mentions = re.findall(r"<@!?(\d+)>", message.content)
        amount_match = re.search(r"\+(\d+)\s*Point", message.content, re.IGNORECASE)

        if mentions and amount_match:
            amount = int(amount_match.group(1))
            points = await calculate_points(message.channel)

            for uid in mentions:
                uid = int(uid)
                user_points = points.get(uid, {"daily": 0, "total": 0})

                if user_points["daily"] >= 5:
                    # Delete previous bot status
                    if last_bot_message:
                        try:
                            await last_bot_message.delete()
                        except discord.NotFound:
                            pass

                    # Post choice message under the awarding post
                    choice_msg = await message.channel.send(
                        f"⚠️ <@{uid}> already has 5/5 daily points.\n"
                        f"{message.author.mention}, react with ✅ to **keep** this extra point "
                        f"(total only), or ❌ to **delete** your awarding message."
                    )

                    await choice_msg.add_reaction("✅")
                    await choice_msg.add_reaction("❌")

                    def check(reaction, reactor):
                        return (
                            reactor == message.author  # only the giver
                            and str(reaction.emoji) in ["✅", "❌"]
                            and reaction.message.id == choice_msg.id
                        )

                    try:
                        reaction, reactor = await bot.wait_for("reaction_add", check=check, timeout=60.0)

                        if str(reaction.emoji) == "✅":
                            # Keep: add to total only
                            user_points["total"] += amount
                            await choice_msg.edit(
                                content=f"<@{uid}> 5/5 daily points, {user_points['total']} points in total (extra point kept)."
                            )
                        else:  # ❌ delete
                            await message.delete()
                            await choice_msg.edit(
                                content=f"<@{uid}> already has max daily points. Awarding message deleted."
                            )

                        # Clean up reactions
                        await choice_msg.clear_reactions()

                    except Exception:
                        await choice_msg.edit(
                            content=f"{message.author.mention}, no reaction received. Extra point not applied."
                        )
                        await choice_msg.clear_reactions()

                    return

                # Normal case
                if last_bot_message:
                    try:
                        await last_bot_message.delete()
                    except discord.NotFound:
                        pass

                last_bot_message = await message.channel.send(
                    f"<@{uid}> {user_points['daily']}/5 daily points, {user_points['total']} points in total"
                )

    await bot.process_commands(message)


@bot.command(name="points")
async def points_command(ctx, member: discord.Member = None):
    """Check a user’s points (works in any channel)."""
    channel = discord.utils.get(ctx.guild.text_channels, name=POINTS_CHANNEL_NAME)

    if not channel:
        await ctx.send(f"Channel **{POINTS_CHANNEL_NAME}** not found.")
        return

    points = await calculate_points(channel)

    target = member or ctx.author
    user_points = points.get(target.id, {"daily": 0, "total": 0})

    await ctx.send(
        f"<@{target.id}> has {user_points['daily']}/5 daily points, {user_points['total']} points in total."
    )


@bot.command(name="leaderboard")
async def leaderboard_command(ctx, top: int = 10):
    """Show the top users by total points."""
    channel = discord.utils.get(ctx.guild.text_channels, name=POINTS_CHANNEL_NAME)

    if not channel:
        await ctx.send(f"Channel **{POINTS_CHANNEL_NAME}** not found.")
        return

    points = await calculate_points(channel)

    if not points:
        await ctx.send("No points have been awarded yet.")
        return

    # Sort users by total points descending
    sorted_users = sorted(points.items(), key=lambda x: x[1]["total"], reverse=True)

    leaderboard_msg = "**🏆 Leaderboard 🏆**\n"
    for i, (user_id, data) in enumerate(sorted_users[:top], start=1):
        user = ctx.guild.get_member(user_id)
        name = user.display_name if user else f"<@{user_id}>"
        leaderboard_msg += f"{i}. {name} — {data['total']} points\n"

    await ctx.send(leaderboard_msg)


bot.run(token)
