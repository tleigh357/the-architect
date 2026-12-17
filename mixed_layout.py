"""Noctavia V3: restore live text channels, retain useful forums, archive only unused replacements."""
import asyncio
import os
import discord
import redesign_noctavia as v2

REASON="Noctavia mixed text and forum layout; no deletion"
ARCHIVES={"ARCHIVE ── ORIGINAL 01","ARCHIVE ── ORIGINAL 02"}
FORUM_ARCHIVE="ARCHIVE ── UNUSED FORUMS"
CONVERT={
 "visitor-information":["questions-and-help"],
 "royal-court":["throne-room","royal-ballroom"],
 "royal-council":["council-chamber"],
 "diplomacy":["diplomatic-chambers"],
 "clerical-affairs":["clerical-council","confessional-requests"],
 "guard-and-command":["guard-barracks","military-council"],
 **{n:[n] for n in ["house-of-the-veil","house-of-the-chalice","house-of-the-thorn","house-of-the-gilded-rose","house-of-the-obsidian-quill","house-of-the-ivory-moon"]},
}
# Keep regional and scene forums, with a few regular RP / chat hubs beside them.
ADD={"the-capital":["capital-streets","inn-and-tavern"],"noble-assembly":["noble-assembly"],"velvet-salons":["velvet-salons"]}
NAMES={"noble-assembly":"noble-parlour","velvet-salons":"velvet-parlour"}
def same(a,b):return {x.id:v.pair() for x,v in a.items()}=={x.id:v.pair() for x,v in b.items()}

async def migrate(guild,client):
    if guild.id!=v2.TARGET or not guild.me or not guild.me.guild_permissions.administrator:raise RuntimeError("Target or permissions invalid")
    roles={}
    for n in v2.DATA["roles"]:
        matches=[r for r in guild.roles if r.name==n]
        if len(matches)!=1:raise RuntimeError("Role missing or ambiguous: "+n)
        roles[n]=matches[0]
    def ow(allow,ro=False,forum=False):
        common=discord.PermissionOverwrite(view_channel=True,read_message_history=True,send_messages=not ro)
        if forum:common.send_messages_in_threads=not ro
        out={guild.default_role:common if allow is None else discord.PermissionOverwrite(view_channel=False)}
        if allow is not None:out.update({roles[n]:common for n in allow})
        st=discord.PermissionOverwrite(view_channel=True,read_message_history=True,send_messages=True,send_messages_in_threads=True)
        bot=discord.PermissionOverwrite(view_channel=True,read_message_history=True,send_messages=True)
        if forum:st.manage_threads=True;bot.manage_threads=True;bot.send_messages_in_threads=True
        else:st.create_public_threads=True;st.create_private_threads=True
        out[roles["Staff"]]=st;out[guild.me]=bot
        return out
    archive_ow=ow(["Staff"],forum=True)
    cats=await guild.fetch_channels()
    archive_matches=[c for c in cats if isinstance(c,discord.CategoryChannel) and c.name==FORUM_ARCHIVE]
    if len(archive_matches)>1:raise RuntimeError("Ambiguous forum archive")
    archive=archive_matches[0] if archive_matches else None
    if archive and not same(archive.overwrites,archive_ow):raise RuntimeError("Forum archive permissions changed")
    async def inactive(f,srcs,guide,color,ro):
        active=await guild.active_threads()
        threads={t.id:t for t in active if t.parent_id==f.id}
        async for t in f.archived_threads(limit=None):threads[t.id]=t
        names={v2.post_style(src):src for src in srcs}
        if len(threads)!=len(srcs):return False
        for t in threads.values():
            src=names.get(t.name)
            if src is None or src in v2.DATA["lore"]:return False
            body=f"**{v2.title(src)}**\n\n{guide}.\n\nThis is a location or subject reference. Create a separate forum post for your scene, use the matching tag, and include participants, time and any consent requirements. Details not yet approved are provisional."
            expected=v2.embed(src,body,color)
            m=await t.fetch_message(t.id)
            if m.author.id!=client.user.id or m.content or m.attachments or m.reactions or len(m.embeds)!=1:return False
            e=m.embeds[0]
            if e.title!=expected.title or e.description!=expected.description or e.footer.text!=expected.footer.text or e.colour!=expected.colour:return False
            async for other in t.history(limit=None):
                if other.id!=m.id:return False
        return True
    restored=0;retired=0
    for old,(new,groups) in zip(v2.DATA["categories"],v2.CATS):
        specs={s["name"]:s for s in old["channels"]}
        matches=[c for c in guild.categories if c.name==v2.category_style(new)]
        if len(matches)!=1:raise RuntimeError("Missing or ambiguous category "+new)
        cat=matches[0]
        for _,name,srcs,guide,color,ro in groups:
            if name not in CONVERT and name not in ADD:continue
            allow=v2.access(old,specs[srcs[0]])
            expected=ow(allow,ro,forum=True)
            fs=[f for f in cat.channels if isinstance(f,discord.ForumChannel) and f.name==v2.forum_style(name)]
            if not fs:
                print("Preserved / already moved forum:",name,flush=True);continue
            if len(fs)!=1 or not same(fs[0].overwrites,expected) or fs[0].nsfw!=specs[srcs[0]].get("age_restricted",False):
                print("Preserved customized forum:",name,flush=True);continue
            f=fs[0]
            restored_all=True
            for src in (CONVERT.get(name) or ADD[name]):
                final_name="✧・"+NAMES.get(src,src)
                source=[ch for ch in guild.text_channels if ch.name in (src,final_name)]
                if len(source)!=1:print("Missing or ambiguous source:",src,flush=True);restored_all=False;continue
                ch=source[0]
                s=specs[src];target_ow=ow(v2.access(old,s),s.get("read_only",False))
                if ch.category_id==cat.id and same(ch.overwrites,target_ow):
                    continue
                if not ch.category or ch.category.name not in ARCHIVES or not same(ch.overwrites,archive_ow) or ch.is_nsfw()!=s.get("age_restricted",False):
                    print("Preserved customized source:",src,flush=True);restored_all=False;continue
                # Only restore unused original text channels. No archived conversations are exposed.
                if any(t.parent_id==ch.id for t in await guild.active_threads()):
                    restored_all=False;continue
                occupied=False
                async for m in ch.history(limit=1):occupied=True
                for private in (False,True):
                    async for t in ch.archived_threads(limit=1,private=private):occupied=True
                if occupied:print("Preserved original with content:",src,flush=True);restored_all=False;continue
                await ch.edit(name=final_name,category=cat,overwrites=target_ow,sync_permissions=False,reason=REASON)
                restored+=1
                print("Restored live text:",final_name,flush=True)
            if name in CONVERT and restored_all and await inactive(f,srcs,guide,color,ro):
                if archive is None:
                    archive=await guild.create_category(FORUM_ARCHIVE,overwrites=archive_ow,reason=REASON)
                # Recheck immediately before hiding the redundant setup-only forum.
                if await inactive(f,srcs,guide,color,ro):
                    await f.edit(category=archive,sync_permissions=True,reason=REASON)
                    retired+=1
                    print("Archived unused forum:",name,flush=True)
            elif name in CONVERT:
                print("Retained forum with activity or unverified replacement:",name,flush=True)
    print("NOCTAVIA MIXED LAYOUT COMPLETE | text restored:",restored,"| forums archived:",retired,"| no deletion",flush=True)

async def run():
    if os.getenv("NOCTAVIA_GUILD_ID")!=str(v2.TARGET):raise RuntimeError("Wrong guild")
    client=discord.Client(intents=discord.Intents.default(),allowed_mentions=discord.AllowedMentions.none())
    started=False;failure=None
    @client.event
    async def on_ready():
        nonlocal started,failure
        if started:return
        started=True
        try:
            guild=client.get_guild(v2.TARGET)
            if guild is None:raise RuntimeError("Bot not present")
            await migrate(guild,client)
        except Exception as e:failure=e
        finally:await client.close()
    async with client:await client.start(os.environ["DISCORD_BOT_TOKEN"])
    if failure:raise failure
if __name__=="__main__":asyncio.run(run())
