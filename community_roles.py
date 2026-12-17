"""Self-serve community roles, separate from character and staff permissions."""
import asyncio
import discord
import entry_gate
import redesign_noctavia as v2

NAME="✧・choose-your-roles"
TOPIC="Noctavia • Optional community roles; character ranks require approval"
MARK="NOCTAVIA • THE BOOK OF AFFILIATIONS"
REASON="Owner-approved self-service community roles"
MENTIONS=discord.AllowedMentions.none()
# Deliberately no existing faction, citizenship, age, character or staff roles.
OPTIONS={
    "rp":"Seeking Roleplay",
    "plot":"Open to Plotting",
    "events":"Event Notices",
    "lore":"Lore Updates",
    "announcements":"Community Notices",
}
COLORS={"rp":0x87938A,"plot":0x8B81AB,"events":0xC7A66C,"lore":0x625078,"announcements":0x96918B}
LOCKS={}

def eligible(r,g,channels):
    return (not r.managed and not r.mentionable and r.permissions.value==0
            and r<g.me.top_role and all(r.id not in {x.id for x in ch.overwrites} for ch in channels))

async def resolve(g,create=False):
    channels=await g.fetch_channels()
    out={}
    for key,name in OPTIONS.items():
        roles=[r for r in g.roles if r.name==name]
        if not roles and create:
            r=await g.create_role(name=name,permissions=discord.Permissions.none(),colour=discord.Colour(COLORS[key]),mentionable=False,hoist=False,reason=REASON)
        elif len(roles)==1:r=roles[0]
        else:raise RuntimeError("Missing or ambiguous community role: "+name)
        if not eligible(r,g,channels):raise RuntimeError("Unsafe community role: "+name)
        out[key]=r
    return out

def official(m,client):
    return bool(m and m.guild and m.guild.id==v2.TARGET and m.author.id==client.user.id
        and m.channel.name==NAME and getattr(m.channel,"topic",None)==TOPIC and m.embeds
        and (m.embeds[0].footer.text or "")==MARK)

class RolesSelect(discord.ui.Select):
    def __init__(self):
        super().__init__(custom_id="noctavia:community-roles:toggle:v1",placeholder="Select roles to add or remove",min_values=1,max_values=len(OPTIONS),
            options=[discord.SelectOption(label=name,value=key) for key,name in OPTIONS.items()])
    async def callback(self,i):
        await i.response.defer(ephemeral=True)
        async def reply(s):await i.followup.send(s,ephemeral=True,allowed_mentions=MENTIONS)
        try:
            if i.guild_id!=v2.TARGET or not official(i.message,i.client):return await reply("Use the official Noctavia role page.")
            g=i.guild
            async with LOCKS.setdefault(i.user.id,asyncio.Lock()):
                member=await g.fetch_member(i.user.id)
                if member.bot or member.pending or entry_gate.find_role(g) not in member.roles:return await reply("Accept the rules before choosing community roles.")
                roles=await resolve(g)
                selected=[roles[k] for k in self.values]
                added=[r for r in selected if r not in member.roles]
                removed=[r for r in selected if r in member.roles]
                if added:await member.add_roles(*added,reason=REASON)
                if removed:await member.remove_roles(*removed,reason=REASON)
                check=await g.fetch_member(member.id)
                if any(r not in check.roles for r in added) or any(r in check.roles for r in removed):
                    return await reply("Some changes could not be verified. Check your current roles and try again.")
                await reply("**Your roles have been updated.**\n"+("\n".join("+ "+r.name for r in added)+"\n" if added else "")+("\n".join("− "+r.name for r in removed) if removed else "")+"\n\nCurrent community roles: "+(", ".join(r.name for r in roles.values() if r in check.roles) or "None"))
        except (discord.HTTPException,RuntimeError,KeyError):
            await reply("Role changes could not be completed safely. Please contact staff.")

class RolesView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        self.add_item(RolesSelect())

async def install(g,client):
    if g.id!=v2.TARGET or not g.me.guild_permissions.administrator:raise RuntimeError("Wrong guild or missing administrator")
    accepted=entry_gate.find_role(g)
    staff=[r for r in g.roles if r.name=="Staff"]
    if len(staff)!=1:raise RuntimeError("Ambiguous staff role")
    roles=await resolve(g,create=True)
    cats=[c for c in g.categories if c.name==v2.category_style(v2.CATS[0][0])]
    if len(cats)!=1:raise RuntimeError("Gates category missing")
    cat=cats[0]
    perms={g.default_role:discord.PermissionOverwrite(view_channel=False),
           accepted:discord.PermissionOverwrite(view_channel=True,read_message_history=True,send_messages=False,send_messages_in_threads=False,create_public_threads=False,create_private_threads=False),
           staff[0]:discord.PermissionOverwrite(view_channel=True,read_message_history=True,send_messages=True),
           g.me:discord.PermissionOverwrite(view_channel=True,read_message_history=True,send_messages=True,embed_links=True)}
    matches=[c for c in g.channels if c.name==NAME]
    if matches:
        if len(matches)!=1 or not isinstance(matches[0],discord.TextChannel) or matches[0].category_id!=cat.id or matches[0].topic!=TOPIC or not entry_gate.same(matches[0].overwrites,perms):raise RuntimeError("Role page conflicts with an existing channel")
        ch=matches[0]
    else:ch=await g.create_text_channel(NAME,category=cat,topic=TOPIC,overwrites=perms,reason=REASON)
    matches=[]
    async for m in ch.history(limit=None):
        if official(m,client):matches.append(m)
    if len(matches)>1:raise RuntimeError("Duplicate role page messages")
    req=next((c for c in g.text_channels if c.name=="✧・role-requests"),None)
    request_link=req.mention if req else "the role-requests channel"
    if matches:
        m=matches[0]
        await m.edit(view=RolesView(),allowed_mentions=MENTIONS)
    else:
        e=discord.Embed(title="♛  "+v2.gothic("The Book of Affiliations"),color=0xC7A66C,description=(
            "*Every writer finds a place among these halls.*\n\n────────── ❦ ──────────\n\n"
            "**Ⅰ ── ᴛʜᴇ ᴡʀɪᴛᴇʀ’ꜱ ᴅᴇꜱᴋ**\n"
            "**Seeking Roleplay** — Let others know you are looking for scenes.\n"
            "**Open to Plotting** — Welcome invitations to plan stories and connections.\n\n"
            "**Ⅱ ── ᴛʜᴇ ʜᴇʀᴀʟᴅ’ꜱ ᴄᴀʟʟ**\n"
            "**Event Notices** — Opt into event announcements.\n"
            "**Lore Updates** — Opt into news of approved lore changes.\n"
            "**Community Notices** — Opt into general community updates.\n\n"
            "Select any roles below to toggle them on or off. You can return and change your selections at any time. Notification roles are opt-in labels; staff can use them for relevant notices.\n\n"
            "**Ⅲ ── ᴛɪᴛʟᴇꜱ & ᴏʙʟɪɢᴀᴛɪᴏɴꜱ**\n"
            "Citizenship, visiting characters, royal titles, noble houses, clergy, guard, diplomatic and restricted faction roles require character or staff approval. Request them through "+request_link+". No self-service role grants access to restricted roleplay or administrative spaces.\n\n"
            "────────── ❦ ──────────"))
        e.set_footer(text=MARK)
        m=await ch.send(embed=e,view=RolesView(),allowed_mentions=MENTIONS)
    ch=await g.fetch_channel(ch.id)
    m=await ch.fetch_message(m.id)
    if ch.permissions_for(g.default_role).view_channel or not ch.permissions_for(accepted).view_channel or ch.permissions_for(accepted).send_messages or not official(m,client) or not any(getattr(c,"custom_id",None)=="noctavia:community-roles:toggle:v1" for row in m.components for c in row.children):
        raise RuntimeError("Role page verification failed")
    print("ROLE PAGE VERIFIED:",ch.id,"message:",m.id,"safe self-assign roles:",len(roles),flush=True)
