"""Remove ONLY verified redundant archived setup channels. Dry run by default."""
import asyncio
import hashlib
import os
import sys
import discord
import redesign_noctavia as v2
from setup_noctavia import chunks

APPLY="--apply" in sys.argv
REASON="Noctavia: owner-approved cleanup of verified redundant setup channels"
ARCHIVES={"ARCHIVE ── ORIGINAL 01","ARCHIVE ── ORIGINAL 02"}
def fail(msg): raise RuntimeError(msg)
def same(a,b):return {x.id:v.pair() for x,v in a.items()}=={x.id:v.pair() for x,v in b.items()}

async def cleanup(guild,client):
    if guild.id!=v2.TARGET or not guild.me.guild_permissions.administrator:fail("Wrong guild or missing administrator")
    roles={}
    for name in v2.DATA["roles"]:
        matches=[r for r in guild.roles if r.name==name]
        if len(matches)!=1:fail("Ambiguous role: "+name)
        roles[name]=matches[0]
    def ow(allow,ro=False):
        common=discord.PermissionOverwrite(view_channel=True,read_message_history=True,send_messages=not ro,send_messages_in_threads=not ro)
        out={guild.default_role:common if allow is None else discord.PermissionOverwrite(view_channel=False)}
        if allow is not None:out.update({roles[n]:common for n in allow})
        out[roles["Staff"]]=discord.PermissionOverwrite(view_channel=True,read_message_history=True,send_messages=True,send_messages_in_threads=True,manage_threads=True)
        out[guild.me]=discord.PermissionOverwrite(view_channel=True,read_message_history=True,send_messages=True,send_messages_in_threads=True,manage_threads=True)
        return out
    archives=[c for c in guild.categories if c.name in ARCHIVES]
    if not archives:fail("Migration archives not present; nothing removed")
    for a in archives:
        if not same(a.overwrites,ow(["Staff"])):fail("Archive permissions changed")
    mapping={}
    for old,(new,groups) in zip(v2.DATA["categories"],v2.CATS):
        specs={s["name"]:s for s in old["channels"]}
        for _,name,sources,guide,color,ro in groups:
            for src in sources:mapping[src]=(new,name,guide,color,ro,v2.access(old,specs[src]),specs[src].get("age_restricted",False))
    protected={getattr(guild,k,None) for k in ["rules_channel_id","public_updates_channel_id","system_channel_id","safety_alerts_channel_id","afk_channel_id"]}
    def expected_seeds(src):
        body=v2.DATA["lore"].get(src)
        if body is None:return []
        parts=chunks(body)
        return sorted(f"{p}\n\n-# Noctavia setup • {src} • {i}/{len(parts)} • {hashlib.sha256(p.encode()).hexdigest()[:12]}" for i,p in enumerate(parts,1))
    async def safe_source(ch):
        if ch.id in protected or ch.name not in mapping or ch.category is None or ch.category.name not in ARCHIVES:return False
        if not same(ch.overwrites,ow(["Staff"])):return False
        if ch.topic not in ("Noctavia • Development lore / notices","Noctavia • Roleplay and worldbuilding"):return False
        if any(t.parent_id==ch.id for t in await guild.active_threads()):return False
        for private in (False,True):
            async for _ in ch.archived_threads(limit=1,private=private):return False
        actual=[]
        async for m in ch.history(limit=None):
            if m.author.id!=client.user.id or m.attachments or m.embeds or m.reactions or m.pinned:return False
            actual.append(m.content)
        return sorted(actual)==expected_seeds(ch.name)
    async def replacement(ch):
        new,name,guide,color,ro,allow,nsfw=mapping[ch.name]
        cats=[c for c in guild.categories if c.name==v2.category_style(new)]
        if len(cats)!=1:return False
        fs=[x for x in cats[0].channels if isinstance(x,discord.ForumChannel) and x.name==v2.forum_style(name)]
        if len(fs)!=1:return False
        f=fs[0]
        if not same(f.overwrites,ow(allow,ro)) or f.nsfw!=nsfw:return False
        postname=v2.post_style(ch.name)[:100]
        posts={t.id:t for t in f.threads if t.name==postname}
        async for t in f.archived_threads(limit=None):
            if t.name==postname:posts[t.id]=t
        if len(posts)!=1:return False
        t=next(iter(posts.values()))
        m=await t.fetch_message(t.id)
        if m.author.id!=client.user.id:return False
        src=ch.name
        if src in v2.DATA["lore"]:body=v2.DATA["lore"][src]
        else:body=f"**{v2.title(src)}**\n\n{guide}.\n\nThis is a location or subject reference. Create a separate forum post for your scene, use the matching tag, and include participants, time and any consent requirements. Details not yet approved are provisional."
        if not ro and src in v2.DATA["lore"]:body+="\n\nUse a separate post for discussion or roleplay."
        expected=[v2.embed(src,p,color) for p in v2.split_text(body)][:10]
        return len(m.embeds)==len(expected) and all(a.title==b.title and a.description==b.description and a.footer.text==b.footer.text and a.colour==b.colour for a,b in zip(m.embeds,expected))
    candidates=[]
    for category in archives:
        for ch in category.channels:
            if not isinstance(ch,discord.TextChannel):continue
            try:
                if await safe_source(ch) and await replacement(ch):
                    candidates.append(ch)
                    print("Verified redundant:",ch.name,flush=True)
                else:print("Preserved:",ch.name,flush=True)
            except discord.HTTPException as e:print("Preserved; verification unavailable:",ch.name,type(e).__name__,flush=True)
    print("Verified cleanup candidates:",len(candidates),flush=True)
    if not APPLY:return
    removed=0
    for ch in candidates:
        try:
            if await safe_source(ch) and await replacement(ch):
                await ch.delete(reason=REASON);removed+=1
                print("Removed redundant setup channel:",ch.name,flush=True)
            else:print("Preserved after recheck:",ch.name,flush=True)
        except discord.HTTPException as e:print("Could not remove safely:",ch.name,type(e).__name__,flush=True)
    current=await guild.fetch_channels()
    for a in archives:
        if not any(getattr(c,"category_id",None)==a.id for c in current):
            await a.delete(reason=REASON)
            print("Removed empty original archive:",a.name,flush=True)
    print("NOCTAVIA CLEANUP COMPLETE; redundant channels removed:",removed,flush=True)

async def run():
    if os.getenv("NOCTAVIA_GUILD_ID")!=str(v2.TARGET):fail("Target mismatch")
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
            if guild is None:fail("Bot not in Noctavia")
            await cleanup(guild,client)
        except Exception as e:failure=e
        finally:await client.close()
    async with client:await client.start(os.environ["DISCORD_BOT_TOKEN"])
    if failure:raise failure

if __name__=="__main__":asyncio.run(run())
