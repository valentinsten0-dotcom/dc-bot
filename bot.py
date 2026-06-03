import discord
from discord.ext import commands
import os
import json
import asyncio
import time
import math
from datetime import timedelta

GUILD_ID = 1477409235385057363
BOOST_CHANNEL_NAME = "rich"

intents = discord.Intents.default()
intents.members = True
intents.guilds = True
intents.message_content = True

bot = commands.Bot(command_prefix=";", intents=intents, help_command=None)


# ── Startup ──────────────────────────────────────────────────────────────────

@bot.event
async def on_ready():
    print(f"Logged in as {bot.user} (ID: {bot.user.id})")
    bot.add_view(RulesView())
    print("Bot is ready.")


# ── Boost notification ────────────────────────────────────────────────────────

@bot.event
async def on_member_update(before: discord.Member, after: discord.Member):
    if before.guild.id != GUILD_ID:
        return
    if before.premium_since is None and after.premium_since is not None:
        guild = after.guild
        channel = discord.utils.get(guild.text_channels, name=BOOST_CHANNEL_NAME)
        if channel is None:
            print(f'Channel "{BOOST_CHANNEL_NAME}" not found.')
            return
        embed = discord.Embed(
            title="ty for boosting!",
            description=(
                "**you have..**\n"
                "voice perms\n"
                "pic perms\n"
                "jail access\n"
                "custom booster role"
            ),
            color=0x000000,
        )
        embed.set_thumbnail(url=after.display_avatar.url)
        embed.set_footer(text="have fun on /yeagerist")
        await channel.send(content=after.mention, embed=embed)


# ── Leveling system ──────────────────────────────────────────────────────────

XP_FILE = "xp_data.json"
XP_COOLDOWN = 60        # seconds between XP gains per user
XP_PER_MESSAGE = 15     # XP awarded each time

_xp_cooldowns: dict[int, float] = {}

def load_xp() -> dict:
    if os.path.exists(XP_FILE):
        with open(XP_FILE) as f:
            return json.load(f)
    return {}

def save_xp(data: dict):
    with open(XP_FILE, "w") as f:
        json.dump(data, f, indent=2)

def xp_for_level(level: int) -> int:
    return math.floor(100 * (level ** 1.5))

def get_level(xp: int) -> int:
    level = 0
    while xp >= xp_for_level(level + 1):
        level += 1
    return level

@bot.event
async def on_message(message: discord.Message):
    if message.author.bot or not message.guild:
        await bot.process_commands(message)
        return
    if message.guild.id != GUILD_ID:
        await bot.process_commands(message)
        return

    uid = message.author.id
    now = time.time()

    if now - _xp_cooldowns.get(uid, 0) >= XP_COOLDOWN:
        _xp_cooldowns[uid] = now
        data = load_xp()
        user_str = str(uid)
        old_xp = data.get(user_str, 0)
        new_xp = old_xp + XP_PER_MESSAGE
        old_level = get_level(old_xp)
        new_level = get_level(new_xp)
        data[user_str] = new_xp
        save_xp(data)

        if new_level > old_level:
            levels_channel = discord.utils.get(message.guild.text_channels, name="levels")
            if levels_channel:
                needed = xp_for_level(new_level + 1)
                embed = discord.Embed(
                    title="level up! 🎉",
                    description=f"**{message.author.display_name}** ist auf **level {new_level}** aufgestiegen!",
                    color=0x000000,
                )
                embed.set_thumbnail(url=message.author.display_avatar.url)
                embed.add_field(name="level", value=str(new_level), inline=True)
                embed.add_field(name="xp", value=f"{new_xp} / {needed}", inline=True)
                embed.set_footer(text="yeagerist • leveling system")
                await levels_channel.send(content=message.author.mention, embed=embed)

    await bot.process_commands(message)


# ── Verification — rules embed + button ──────────────────────────────────────

class RulesView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(emoji="✅", custom_id="rules_accept", style=discord.ButtonStyle.secondary)
    async def accept(self, interaction: discord.Interaction, button: discord.ui.Button):
        guild = interaction.guild
        role = guild.get_role(1477409235464618124)
        if role is None:
            await interaction.response.send_message(
                "❌ Role not found. Contact an admin.", ephemeral=True
            )
            return
        if role in interaction.user.roles:
            await interaction.response.send_message("You already have access!", ephemeral=True)
            return
        await interaction.user.add_roles(role, reason="Accepted rules")
        await interaction.response.send_message(
            "freut uns dass du da bist! viel spaß im server.", ephemeral=True
        )


@bot.command(name="rules")
@commands.has_permissions(administrator=True)
async def send_rules(ctx):
    """Send the rules embed into #rules."""
    guild = ctx.guild
    channel = discord.utils.get(guild.text_channels, name="rules") or \
              discord.utils.get(guild.text_channels, name="regeln")
    if channel is None:
        await ctx.send("❌ No channel named #rules or #regeln found.")
        return

    embed = discord.Embed(
        title="**regeln**",
        description=(
            "1. keine leaks/doxxen\n"
            "2. respektvoll sein\n"
            "3. keinen bedrohen\n"
            "4. keine scams\n"
            "5. keine werbung/dm werbung"
        ),
        color=0x000000,
    )
    if guild.icon:
        embed.set_thumbnail(url=guild.icon.url)

    await channel.send(embed=embed, view=RulesView())
    await ctx.message.delete()
    print(f"Rules embed sent to #{channel.name}")


# ── ;setup — snapshot & full restore ─────────────────────────────────────────

def serialize_overwrites(overwrites: dict) -> dict:
    result = {}
    for target, overwrite in overwrites.items():
        allow, deny = overwrite.pair()
        result[str(target.id)] = {
            "type": "role" if isinstance(target, discord.Role) else "member",
            "allow": allow.value,
            "deny": deny.value,
        }
    return result


async def snapshot_guild(guild: discord.Guild) -> dict:
    data = {"roles": [], "categories": [], "channels": []}

    for role in guild.roles:
        data["roles"].append({
            "id": role.id,
            "name": role.name,
            "permissions": role.permissions.value,
            "color": role.color.value,
            "hoist": role.hoist,
            "mentionable": role.mentionable,
            "position": role.position,
            "is_everyone": role.is_default(),
            "managed": role.managed,
        })

    for cat in guild.categories:
        data["categories"].append({
            "id": cat.id,
            "name": cat.name,
            "position": cat.position,
            "overwrites": serialize_overwrites(cat.overwrites),
        })

    for ch in guild.channels:
        if not isinstance(ch, (discord.TextChannel, discord.VoiceChannel, discord.StageChannel)):
            continue
        entry = {
            "id": ch.id,
            "name": ch.name,
            "type": ch.type.value,
            "position": ch.position,
            "overwrites": serialize_overwrites(ch.overwrites),
            "category_id": ch.category_id,
        }
        if isinstance(ch, discord.TextChannel):
            entry["topic"] = ch.topic
            entry["slowmode_delay"] = ch.slowmode_delay
            entry["nsfw"] = ch.nsfw
        if isinstance(ch, discord.VoiceChannel):
            entry["bitrate"] = ch.bitrate
            entry["user_limit"] = ch.user_limit
        data["channels"].append(entry)

    return data


def build_overwrites(raw: dict, guild: discord.Guild, role_id_map: dict) -> dict:
    overwrites = {}
    for target_id_str, data in raw.items():
        old_id = int(target_id_str)
        if data["type"] == "role":
            target = role_id_map.get(old_id) or guild.get_role(old_id)
        else:
            target = guild.get_member(old_id)
        if target is None:
            continue
        allow = discord.Permissions(data["allow"])
        deny = discord.Permissions(data["deny"])
        overwrites[target] = discord.PermissionOverwrite.from_pair(allow, deny)
    return overwrites


@bot.command(name="setup")
@commands.has_permissions(administrator=True)
async def setup(ctx):
    guild = ctx.guild
    if guild.id != GUILD_ID:
        return

    status = await ctx.send("📸 Taking a full server snapshot…")

    snapshot = await snapshot_guild(guild)
    with open("server_snapshot.json", "w") as f:
        json.dump(snapshot, f, indent=2)

    await status.edit(content="🗑️ Deleting all channels…")
    for ch in list(guild.channels):
        try:
            await ch.delete(reason=";setup restore")
        except Exception as e:
            print(f"Could not delete channel {ch.name}: {e}")
        await asyncio.sleep(0.3)

    await asyncio.sleep(1)

    await guild.system_channel  # no-op, just ensures cache

    # Delete non-managed, non-everyone roles
    for role in reversed(guild.roles):
        if role.is_default() or role.managed or role >= guild.me.top_role:
            continue
        try:
            await role.delete(reason=";setup restore")
        except Exception as e:
            print(f"Could not delete role {role.name}: {e}")
        await asyncio.sleep(0.3)

    await asyncio.sleep(1)

    # Recreate roles (ascending by position)
    role_id_map: dict[int, discord.Role] = {}
    roles_sorted = sorted(snapshot["roles"], key=lambda r: r["position"])

    for r in roles_sorted:
        if r["is_everyone"]:
            try:
                await guild.default_role.edit(
                    permissions=discord.Permissions(r["permissions"]),
                    reason=";setup restore",
                )
                role_id_map[r["id"]] = guild.default_role
            except Exception as e:
                print(f"Could not edit @everyone: {e}")
            continue

        if r["managed"]:
            continue

        try:
            new_role = await guild.create_role(
                name=r["name"],
                permissions=discord.Permissions(r["permissions"]),
                color=discord.Color(r["color"]),
                hoist=r["hoist"],
                mentionable=r["mentionable"],
                reason=";setup restore",
            )
            role_id_map[r["id"]] = new_role
            await asyncio.sleep(0.3)
        except Exception as e:
            print(f"Could not create role {r['name']}: {e}")

    # Recreate categories
    cat_id_map: dict[int, discord.CategoryChannel] = {}
    cats_sorted = sorted(snapshot["categories"], key=lambda c: c["position"])

    for cat in cats_sorted:
        try:
            new_cat = await guild.create_category(
                name=cat["name"],
                overwrites=build_overwrites(cat["overwrites"], guild, role_id_map),
                reason=";setup restore",
            )
            cat_id_map[cat["id"]] = new_cat
            await asyncio.sleep(0.3)
        except Exception as e:
            print(f"Could not create category {cat['name']}: {e}")

    # Recreate channels
    chs_sorted = sorted(snapshot["channels"], key=lambda c: c["position"])

    for ch in chs_sorted:
        category = cat_id_map.get(ch.get("category_id"))
        overwrites = build_overwrites(ch["overwrites"], guild, role_id_map)
        try:
            if ch["type"] == discord.ChannelType.text.value:
                new_ch = await guild.create_text_channel(
                    name=ch["name"],
                    category=category,
                    overwrites=overwrites,
                    topic=ch.get("topic") or "",
                    slowmode_delay=ch.get("slowmode_delay", 0),
                    nsfw=ch.get("nsfw", False),
                    reason=";setup restore",
                )
            elif ch["type"] == discord.ChannelType.voice.value:
                new_ch = await guild.create_voice_channel(
                    name=ch["name"],
                    category=category,
                    overwrites=overwrites,
                    bitrate=min(ch.get("bitrate", 64000), guild.bitrate_limit),
                    user_limit=ch.get("user_limit", 0),
                    reason=";setup restore",
                )
            else:
                continue
            await asyncio.sleep(0.3)
        except Exception as e:
            print(f"Could not create channel {ch['name']}: {e}")

    # Confirm in first available text channel
    for ch in guild.text_channels:
        try:
            await ch.send("✅ Server fully restored from snapshot!")
            break
        except Exception:
            continue


# ── Rank command ─────────────────────────────────────────────────────────────

@bot.command(name="rank")
async def rank(ctx, member: discord.Member = None):
    member = member or ctx.author
    data = load_xp()
    xp = data.get(str(member.id), 0)
    level = get_level(xp)
    needed = xp_for_level(level + 1)

    embed = discord.Embed(
        title=f"rank — {member.display_name}",
        color=0x000000,
    )
    embed.set_thumbnail(url=member.display_avatar.url)
    embed.add_field(name="level", value=str(level), inline=True)
    embed.add_field(name="xp", value=f"{xp} / {needed}", inline=True)
    embed.set_footer(text="yeagerist • leveling system")
    await ctx.send(embed=embed)
    await ctx.message.delete()


# ── Staff check ───────────────────────────────────────────────────────────────

def has_staff():
    async def predicate(ctx):
        role = discord.utils.get(ctx.guild.roles, name="staff") or \
               discord.utils.get(ctx.guild.roles, name="Staff")
        return role in ctx.author.roles
    return commands.check(predicate)


# ── Moderation commands ───────────────────────────────────────────────────────

@bot.command(name="ban")
@has_staff()
async def ban(ctx, member: discord.Member, *, reason: str = "kein grund angegeben"):
    await member.ban(reason=reason)
    embed = discord.Embed(
        title="gebannt",
        description=f"{member.mention} wurde gebannt.\n**grund:** {reason}",
        color=0x000000,
    )
    await ctx.send(embed=embed)
    await ctx.message.delete()


@bot.command(name="kick")
@has_staff()
async def kick(ctx, member: discord.Member, *, reason: str = "kein grund angegeben"):
    await member.kick(reason=reason)
    embed = discord.Embed(
        title="gekickt",
        description=f"{member.mention} wurde gekickt.\n**grund:** {reason}",
        color=0x000000,
    )
    await ctx.send(embed=embed)
    await ctx.message.delete()


@bot.command(name="purge")
@has_staff()
async def purge(ctx, amount: int):
    if amount < 1:
        await ctx.send("❌ Mindestens 1 Nachricht.", delete_after=4)
        return
    if amount > 250:
        await ctx.send("❌ Maximum ist 250 Nachrichten.", delete_after=4)
        return
    await ctx.message.delete()
    deleted = await ctx.channel.purge(limit=amount)
    confirm = await ctx.send(f"🗑️ {len(deleted)} Nachrichten gelöscht.")
    await asyncio.sleep(4)
    await confirm.delete()


@bot.command(name="jail")
@has_staff()
async def jail(ctx, member: discord.Member, duration: str = "0", *, reason: str = "kein grund angegeben"):
    guild = ctx.guild
    jailed_role = discord.utils.get(guild.roles, name="jailed") or \
                  discord.utils.get(guild.roles, name="Jailed")
    if jailed_role is None:
        await ctx.send("❌ Keine Rolle namens 'jailed' gefunden.")
        return

    await member.add_roles(jailed_role, reason=reason)

    # Parse duration: e.g. "10m", "2h", "1d", "0" = permanent
    seconds = 0
    if duration != "0":
        unit = duration[-1].lower()
        try:
            value = int(duration[:-1])
            if unit == "m":
                seconds = value * 60
            elif unit == "h":
                seconds = value * 3600
            elif unit == "d":
                seconds = value * 86400
        except ValueError:
            pass

    dur_text = "permanent" if seconds == 0 else duration
    embed = discord.Embed(
        title="gejailed",
        description=f"{member.mention} wurde gejailed.\n**dauer:** {dur_text}\n**grund:** {reason}",
        color=0x000000,
    )
    await ctx.send(embed=embed)
    await ctx.message.delete()

    if seconds > 0:
        await asyncio.sleep(seconds)
        if jailed_role in member.roles:
            await member.remove_roles(jailed_role, reason="Jail-Zeit abgelaufen")


@bot.command(name="mute")
@has_staff()
async def mute(ctx, member: discord.Member, duration: str = "10m", *, reason: str = "kein grund angegeben"):
    unit = duration[-1].lower()
    try:
        value = int(duration[:-1])
    except ValueError:
        await ctx.send("❌ Ungültige Dauer. Beispiel: `10m`, `2h`, `1d`")
        return

    if unit == "m":
        delta = timedelta(minutes=value)
    elif unit == "h":
        delta = timedelta(hours=value)
    elif unit == "d":
        delta = timedelta(days=value)
    else:
        await ctx.send("❌ Einheit muss m, h oder d sein.")
        return

    if delta > timedelta(days=28):
        await ctx.send("❌ Maximum ist 28 Tage (Discord-Limit).")
        return

    await member.timeout(delta, reason=reason)
    embed = discord.Embed(
        title="gemutet",
        description=f"{member.mention} wurde gemutet.\n**dauer:** {duration}\n**grund:** {reason}",
        color=0x000000,
    )
    await ctx.send(embed=embed)
    await ctx.message.delete()


# ── Help command ──────────────────────────────────────────────────────────────

@bot.command(name="help")
@has_staff()
async def help_command(ctx):
    embed = discord.Embed(title="commands", color=0x000000)
    embed.add_field(name=";ban @user [grund]",
                    value="bannt einen user vom server.",
                    inline=False)
    embed.add_field(name=";kick @user [grund]",
                    value="kickt einen user vom server.",
                    inline=False)
    embed.add_field(name=";purge [anzahl]",
                    value="löscht bis zu 250 nachrichten im channel.",
                    inline=False)
    embed.add_field(name=";jail @user [dauer: 10m/2h/1d] [grund]",
                    value="gibt dem user die jailed-rolle. dauer ist optional (0 = permanent).",
                    inline=False)
    embed.add_field(name=";mute @user [dauer: 10m/2h/1d] [grund]",
                    value="mutet den user per discord timeout. max 28 tage.",
                    inline=False)
    embed.add_field(name=";rules",
                    value="sendet das regeln-embed mit ✅ button in #rules. (nur admins)",
                    inline=False)
    embed.add_field(name=";setup",
                    value="macht einen vollständigen server-snapshot und stellt alles wieder her. (nur admins)",
                    inline=False)
    embed.add_field(name=";help",
                    value="zeigt alle commands an. (nur @staff)",
                    inline=False)
    await ctx.send(embed=embed)
    await ctx.message.delete()


# ── Run ───────────────────────────────────────────────────────────────────────

token = os.environ.get("DISCORD_BOT_TOKEN")
if not token:
    raise RuntimeError("DISCORD_BOT_TOKEN environment variable is not set.")

bot.run(token)
