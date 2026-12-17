"""Install the fixed royal claim registry, without changing canon outside its scope."""
import asyncio
import os
import sys
import discord
import redesign_noctavia as v2

REASON="Owner-approved fixed royal roster"
NAME="✧・royal-registry"
TOPIC="Noctavia • Twelve royal character positions; staff-controlled claims"
MARK="NOCTAVIA • SACRED CROWN REGISTRY"
SLOTS=["King","Queen","First Princess","Second Princess","Third Princess","First Prince","Second Prince","Queen Dowager","Royal Duke","Royal Duchess","Royal Lord — cousin","Royal Lady — cousin"]
def same(a,b):
    return {x.id:v.pair() for x,v in a.items()}=={x.id:v.pair() for x,v in b.items()}

def embeds():
    out=[]
    e=discord.Embed(title="♛  "+v2.gothic("The Sacred Crown"),color=0xC7A66C,description=(
        "*Blood bestows privilege. Duty demands its price.*\n\n"
        "────────── ❦ ──────────\n\n"
        "The royal family of Noctavia is limited to **twelve playable positions**, seven within the reigning family and five within the extended dynasty. "
        "A royal title is an obligation to the kingdom, not merely an ornament of rank.\n\n"
        "Once a position is claimed and approved, it is closed to further applicants. Once all twelve are occupied, royal applications close. "
        "One of the five princes or princesses shall be designated heir; this is not a thirteenth position.\n\n"
        "**Dynasty and succession:** the family surname, individual names, ancestry, exact relationships and succession law remain to be established."))
    e.set_footer(text=MARK+" | charter")
    out.append(e)
    for title,slots,color in [("The Reigning Family",SLOTS[:7],0xC7A66C),("The Royal Bloodline",SLOTS[7:],0x722638)]:
        e=discord.Embed(title="❦  "+v2.gothic(title),description=(
            "\n".join("**"+s+"** — Available" for s in slots)+"\n\n"
            "Claims are confirmed by staff only. This is a manually maintained registry."),color=color)
        e.set_footer(text=MARK+" | "+title)
        out.append(e)
    e=discord.Embed(title="♛  "+v2.gothic("The Law of Royal Claims"),color=0x625078,description=(
        "• Submit a character application and identify one available position. Staff must approve the character and claim before it is considered occupied.\n"
        "• No additional playable royal positions may be created through marriage, adoption, illegitimate birth, undiscovered ancestry or other means.\n"
        "• Vacated positions reopen only at staff discretion. Unapproved claims confer no title, role, access or authority.\n"
        "• Royal characters must honor approved family history and agreed relationships. In-character obligations do not override writer consent.\n"
        "• Royalty does not automatically confer magical ability or power beyond shared species and magic rules.\n"
        "• Ordinary noble titles are separate from royal positions. The royal duke and duchess are extended dynastic roles, not every duke or duchess in Noctavia.\n\n"
        "Please apply through the character application area. Staff will maintain the roster and resolve competing claims privately."))
    e.set_footer(text=MARK+" | claims policy")
    out.append(e)
    return out

async def install(guild,client):
    if guild.id!=v2.TARGET or not guild.me.guild_permissions.administrator:raise RuntimeError("Wrong guild or missing administrator")
    roles=[r for r in guild.roles if r.name=="Staff"]
    if len(roles)!=1:raise RuntimeError("Ambiguous staff role")
    staff=roles[0]
    # Public reference belongs with character applications, not the restricted royal court.
    cats=[c for c in guild.categories if c.name==v2.category_style(v2.CATS[2][0])]
    if len(cats)!=1:raise RuntimeError("Cannot locate Writers' Parlour")
    cat=cats[0]
    perms={guild.default_role:discord.PermissionOverwrite(view_channel=True,read_message_history=True,send_messages=False,send_messages_in_threads=False,create_public_threads=False,create_private_threads=False),
           staff:discord.PermissionOverwrite(view_channel=True,read_message_history=True,send_messages=True,send_messages_in_threads=True,manage_threads=True),
           guild.me:discord.PermissionOverwrite(view_channel=True,read_message_history=True,send_messages=True,embed_links=True)}
    # The entry gate migrates previously public pages to the Rules Accepted role.
    # Accept that exact migration as well as the original installer permissions.
    gate_roles=[r for r in guild.roles if r.name=="Rules Accepted"]
    gated=None
    if len(gate_roles)==1:
        r=gate_roles[0]
        if not r.managed and r.permissions.value==0 and not r.mentionable and r<guild.me.top_role:
            gated=dict(perms)
            gated[r]=discord.PermissionOverwrite.from_pair(*perms[guild.default_role].pair())
            gated[guild.default_role]=discord.PermissionOverwrite.from_pair(*perms[guild.default_role].pair())
            gated[guild.default_role].view_channel=False
    matches=[c for c in guild.channels if c.name==NAME]
    if matches:
        if len(matches)!=1 or not isinstance(matches[0],discord.TextChannel) or matches[0].topic!=TOPIC or matches[0].category_id!=cat.id or not (same(matches[0].overwrites,perms) or (gated is not None and same(matches[0].overwrites,gated))):
            raise RuntimeError("Registry channel conflicts with existing content or permissions")
        ch=matches[0]
    else:
        ch=await guild.create_text_channel(NAME,category=cat,topic=TOPIC,overwrites=perms,reason=REASON)
    existing=[]
    async for m in ch.history(limit=None):
        if m.author.id==client.user.id and m.embeds and (m.embeds[0].footer.text or "").startswith(MARK):existing.append(m)
    if existing:
        if len(existing)!=1:raise RuntimeError("Multiple registry messages; no changes made")
        # Never reset a previously published claim roster.
        print("ROYAL REGISTRY ALREADY EXISTS; preserved claims:",ch.id,"message:",existing[0].id,flush=True)
        return
    msg=await ch.send(embeds=embeds(),allowed_mentions=discord.AllowedMentions.none())
    print("ROYAL REGISTRY READY:",ch.id,"message:",msg.id,"slots:",len(SLOTS),flush=True)

async def run():
    if os.getenv("NOCTAVIA_GUILD_ID")!=str(v2.TARGET):raise RuntimeError("Guild mismatch")
    client=discord.Client(intents=discord.Intents.default(),allowed_mentions=discord.AllowedMentions.none())
    started=False
    failure=None
    @client.event
    async def on_ready():
        nonlocal started,failure
        if started:return
        started=True
        try:
            guild=client.get_guild(v2.TARGET)
            if guild is None:raise RuntimeError("Bot not in Noctavia")
            await install(guild,client)
        except Exception as e:failure=e
        finally:await client.close()
    async with client:await client.start(os.environ["DISCORD_BOT_TOKEN"])
    if failure:raise failure

if __name__=="__main__":
    if "--apply" in sys.argv:asyncio.run(run())
    else:print("DRY RUN: royal registry, twelve slots; --apply to publish",flush=True)
