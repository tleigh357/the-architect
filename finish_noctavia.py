"""Finish Noctavia: a read-only bot guide, private canon council, verified cleanup."""
import asyncio
import os
import sys
import discord
import redesign_noctavia as v2
import final_cleanup

REASON="Noctavia owner-requested bot guide and private canon review area"
MARK="NOCTAVIA • THE BOT COMPANIONS"
COUNCIL="〘 ᴛʜᴇ ᴄᴏᴜɴᴄɪʟ ᴏꜰ ᴄᴀɴᴏɴ 〙"
GUIDE="✧・the-bots"
GUIDE_TOPIC="Noctavia • Official bot guide / development status"
COUNCIL_TOPIC="Noctavia • Private administrative canon review"
GOLD=0xC7A66C
BURGUNDY=0x722638
VIOLET=0x625078
SAGE=0x87938A
DIVIDER="────────── ❦ ──────────"

def same(a,b):
    return {x.id:v.pair() for x,v in a.items()}=={x.id:v.pair() for x,v in b.items()}

def guide_embeds():
    specs=[
        ("The Keepers of Noctavia", GOLD,
         "**Three companions. One living world.**\n\n"
         "Noctavia's tools are designed to support our writers, preserve our stories, and keep the world's lore consistent. "
         "They assist human creativity; they do not replace it.\n\n"
         "The guide distinguishes present capabilities from planned features. Commands depend on which bots have been invited and configured."),
        ("The Architect",VIOLET,
         "*The keeper of structure.*\n\n"
         "Builds and organizes the Discord server: categories, channels, forums, roles, permissions, and visual presentation.\n\n"
         "**Currently used:** server construction, layout migration, and presentation.\n"
         "**Planned:** on-demand maintenance, private consultation ticket creation, and permission changes requested by authorized staff.\n\n"
         "The Architect does not decide what becomes canon."),
        ("The Chronicler",GOLD,
         "*The keeper of truth.*\n\n"
         "A literary continuity companion for character records, source-linked lore proposals, and manuscript review.\n\n"
         "**Existing features:** /chronicler, /importwriting, /checkwriting, and /review in configured installations. "
         "Writers review extracted records before accepting personal canon.\n\n"
         "**Planned for Noctavia:** opt-in scene observation, world lore recall, a shared world ledger, administrator approval, and private proposal consultations.\n\n"
         "A character's claim is not automatically a fact. Rumors, secrets, and established events must remain distinct."),
        ("The Archivist",SAGE,
         "*The keeper of stories.*\n\n"
         "Preserves collaborative writing as readable documents and literary archives, including roleplay transcripts and book-style exports where configured.\n\n"
         "**Planned integration:** preserve approved lore references and resolved consultations with their original access restrictions.\n\n"
         "An archive is a record of what was written, not automatic approval of its contents."),
        ("The Council of Canon",BURGUNDY,
         "**Your words. Your world. Human approval.**\n\n"
         "Proposed world lore will enter a private administrative review area. Staff may approve, revise, reject, or request a private consultation with the submitting writer. "
         "Personal character canon remains subject to the author's consent; cross-kingdom lore requires the appropriate shared-world approval.\n\n"
         "Future passive observation will be opt-in, scoped to authorized roleplay, and subject to participant consent. "
         "Private and restricted lore must not be published to unauthorized readers.\n\n"
         "**Development notice:** the live observation, inter-bot synchronization, and automated ticket workflow are not yet operational.")
    ]
    out=[]
    for title,color,body in specs:
        e=discord.Embed(title="♛  "+v2.gothic(title),description=DIVIDER+"\n\n"+body+"\n\n"+DIVIDER,color=color)
        e.set_footer(text=MARK+" | "+title)
        out.append(e)
    return out

async def ensure_message(ch,client,embeds,marker):
    matches=[]
    async for msg in ch.history(limit=None):
        if msg.author.id==client.user.id and msg.embeds and (msg.embeds[0].footer.text or "").startswith(marker):
            matches.append(msg)
    if len(matches)>1:raise RuntimeError("Multiple existing setup guide messages; preserving them")
    if matches:
        await matches[0].edit(embeds=embeds,allowed_mentions=discord.AllowedMentions.none())
        return matches[0]
    return await ch.send(embeds=embeds,allowed_mentions=discord.AllowedMentions.none())

async def finish(guild,client):
    if guild.id!=v2.TARGET or not guild.me.guild_permissions.administrator:
        raise RuntimeError("Wrong target or missing temporary administrator")
    staff=[r for r in guild.roles if r.name=="Staff"]
    if len(staff)!=1:raise RuntimeError("Missing or ambiguous Staff role")
    staff=staff[0]
    gates=[c for c in guild.categories if c.name==v2.category_style(v2.CATS[0][0])]
    if len(gates)!=1:raise RuntimeError("Cannot identify the Gates category")
    gates=gates[0]
    staffperm=discord.PermissionOverwrite(view_channel=True,read_message_history=True,send_messages=True,send_messages_in_threads=True,create_public_threads=True,create_private_threads=True,manage_threads=True)
    botperm=discord.PermissionOverwrite(view_channel=True,read_message_history=True,send_messages=True,send_messages_in_threads=True,manage_threads=True)
    page_ow={
        guild.default_role:discord.PermissionOverwrite(view_channel=True,read_message_history=True,send_messages=False,send_messages_in_threads=False,create_public_threads=False,create_private_threads=False),
        staff:staffperm,guild.me:botperm}
    existing=[c for c in guild.text_channels if c.name==GUIDE]
    if existing:
        if len(existing)!=1 or existing[0].category_id!=gates.id or existing[0].topic!=GUIDE_TOPIC or not same(existing[0].overwrites,page_ow):
            raise RuntimeError("Bot guide conflicts with an existing channel")
        page=existing[0]
    else:
        page=await guild.create_text_channel(GUIDE,category=gates,topic=GUIDE_TOPIC,overwrites=page_ow,reason=REASON)
    msg=await ensure_message(page,client,guide_embeds(),MARK)
    print("BOT GUIDE READY:",page.id,"message:",msg.id,flush=True)

    private_ow={guild.default_role:discord.PermissionOverwrite(view_channel=False),staff:staffperm,guild.me:botperm}
    categories=[c for c in guild.categories if c.name==COUNCIL]
    if categories:
        if len(categories)!=1 or not same(categories[0].overwrites,private_ow):raise RuntimeError("Council permissions conflict")
        council=categories[0]
    else:
        council=await guild.create_category(COUNCIL,overwrites=private_ow,reason=REASON)
    discussions=[c for c in council.channels if c.name=="✧・council-discussion"]
    if discussions:
        if len(discussions)!=1 or not isinstance(discussions[0],discord.TextChannel) or not same(discussions[0].overwrites,private_ow):raise RuntimeError("Council discussion conflict")
        discussion=discussions[0]
    else:
        discussion=await guild.create_text_channel("✧・council-discussion",category=council,topic=COUNCIL_TOPIC,overwrites=private_ow,reason=REASON)
    e=discord.Embed(title="♛  "+v2.gothic("The Council of Canon"),color=GOLD,description=(
        DIVIDER+"\n\n**Private administrative review**\n"
        "Use the pending-canon forum for proposed world lore, with one post per proposal and links to authorized source material. "
        "Track its status with tags and retain the decision and rationale. Obtain the character owner's consent when personal canon is affected.\n\n"
        "**Consultations:** when a proposal needs discussion, staff may arrange a private, explicitly permissioned channel for the submitter and authorized reviewers. "
        "Do not add submitters to this staff category or expose unrelated proposals. Automated ticket creation and canon synchronization are planned, not enabled.\n\n"
        "Do not publish restricted material to public channels. No proposal becomes official automatically.\n\n"+DIVIDER))
    e.set_footer(text="NOCTAVIA • COUNCIL REVIEW GUIDE")
    await ensure_message(discussion,client,[e],"NOCTAVIA • COUNCIL REVIEW GUIDE")
    forums=[c for c in council.channels if c.name=="✦・pending-canon"]
    forum_topic="Private administrative world-lore proposals. One post per proposal; use review-status tags. No automatic approval."
    if forums:
        if len(forums)!=1 or not isinstance(forums[0],discord.ForumChannel) or not same(forums[0].overwrites,private_ow) or forums[0].topic!=forum_topic:raise RuntimeError("Pending canon forum conflict")
        forum=forums[0]
    else:
        forum=await guild.create_forum("✦・pending-canon",category=council,topic=forum_topic,overwrites=private_ow,available_tags=[discord.ForumTag(name=n) for n in ["Pending","Needs discussion","Needs revision","Approved","Rejected","Continuity conflict"]],default_layout=discord.ForumLayoutType.list_view,reason=REASON)
    print("PRIVATE COUNCIL READY:",council.id,"discussion:",discussion.id,"review forum:",forum.id,flush=True)
    if "--cleanup" in sys.argv:
        await final_cleanup.cleanup(guild,client)
    print("NOCTAVIA FINISH COMPLETE",flush=True)

async def run():
    if os.getenv("NOCTAVIA_GUILD_ID")!=str(v2.TARGET):raise RuntimeError("Guild ID mismatch")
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
            if guild is None:raise RuntimeError("Bot is not in Noctavia")
            await finish(guild,client)
        except Exception as e:failure=e
        finally:await client.close()
    async with client:await client.start(os.environ["DISCORD_BOT_TOKEN"])
    if failure:raise failure

if __name__=="__main__":
    if "--apply" in sys.argv:asyncio.run(run())
    else:
        print("DRY RUN: guide embeds",len(guide_embeds()),"; private council and verified cleanup require --apply.",flush=True)
