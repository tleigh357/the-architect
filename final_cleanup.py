"""Remove ONLY verified redundant archived setup channels. Dry run by default."""
import asyncio
import hashlib
import os
import sys
import discord
import redesign_noctavia as v2
from setup_noctavia import chunks
import mixed_layout as v3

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
    forum_archives=[c for c in guild.categories if c.name==v3.FORUM_ARCHIVE]
    if len(forum_archives)>1:fail("Ambiguous unused forum archive")
    for a in forum_archives:
        if not same(a.overwrites,ow(["Staff"])):fail("Forum archive permissions changed")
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
    deleted_threads=set()
    async def active_for(parent_id):
        # Discord may temporarily return orphaned thread rows after a forum is deleted.
        # Resolve unknown parents directly; never treat an unresolved row as empty.
        raw=await guild._state.http.get_active_threads(guild.id)
        result=[]
        for row in raw.get("threads",[]):
            tid=int(row["id"])
            pid=row.get("parent_id")
            if pid is None:
                if tid in deleted_threads:continue
                try:
                    fresh=await guild._state.http.get_channel(tid)
                except discord.NotFound:
                    continue
                pid=fresh.get("parent_id")
                if pid is None:raise ValueError("Unresolved active thread parent")
                row=fresh
            if int(pid)==parent_id:
                result.append(discord.Thread(guild=guild,state=guild._state,data=row))
        return result
    async def safe_source(ch):
        if ch.id in protected or ch.name not in mapping or ch.category is None or ch.category.name not in ARCHIVES:return False
        if not same(ch.overwrites,ow(["Staff"])):return False
        if ch.topic not in ("Noctavia • Development lore / notices","Noctavia • Roleplay and worldbuilding"):return False
        if await active_for(ch.id):return False
        for private in (False,True):
            async for _ in ch.archived_threads(limit=1,private=private):return False
        actual=[]
        async for m in ch.history(limit=None):
            if m.author.id!=client.user.id or m.attachments or m.embeds or m.reactions or m.pinned:return False
            actual.append(m.content)
        return sorted(actual)==expected_seeds(ch.name)
    async def live_text_replacement(new,name,allow,nsfw):
        cats=[c for c in guild.categories if c.name==v2.category_style(new)]
        if len(cats)!=1 or name not in v3.CONVERT:return False
        expected=ow(allow)
        expected[roles["Staff"]]=discord.PermissionOverwrite(view_channel=True,read_message_history=True,send_messages=True,send_messages_in_threads=True,create_public_threads=True,create_private_threads=True)
        expected[guild.me]=discord.PermissionOverwrite(view_channel=True,read_message_history=True,send_messages=True)
        common=discord.PermissionOverwrite(view_channel=True,read_message_history=True,send_messages=True)
        if allow is None:expected[guild.default_role]=common
        else:
            for n in allow:
                if n!="Staff":expected[roles[n]]=common
        for src in v3.CONVERT[name]:
            dest="✧・"+v3.NAMES.get(src,src)
            ts=[t for t in cats[0].channels if isinstance(t,discord.TextChannel) and t.name==dest]
            if len(ts)!=1 or not same(ts[0].overwrites,expected) or ts[0].is_nsfw()!=nsfw:return False
        return True
    async def replacement(ch):
        new,name,guide,color,ro,allow,nsfw=mapping[ch.name]
        cats=[c for c in guild.categories if c.name==v2.category_style(new)]
        if len(cats)!=1:return False
        fs=[x for x in cats[0].channels if isinstance(x,discord.ForumChannel) and x.name==v2.forum_style(name)]
        if not fs and ch.name not in v2.DATA["lore"]:
            return await live_text_replacement(new,name,allow,nsfw)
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
            except (discord.HTTPException, ValueError, TypeError) as e:print("Preserved; verification unavailable:",ch.name,type(e).__name__,flush=True)
    print("Verified cleanup candidates:",len(candidates),flush=True)
    if not APPLY:return
    removed=0
    for ch in candidates:
        try:
            if await safe_source(ch) and await replacement(ch):
                await ch.delete(reason=REASON);removed+=1
                print("Removed redundant setup channel:",ch.name,flush=True)
            else:print("Preserved after recheck:",ch.name,flush=True)
        except (discord.HTTPException, ValueError, TypeError) as e:print("Could not remove safely:",ch.name,type(e).__name__,flush=True)
    async def unused_forum(f):
        if not same(f.overwrites,ow(["Staff"])) or f.category is None or f.category.name!=v3.FORUM_ARCHIVE:return False
        matches=[(old,new,group) for old,(new,groups) in zip(v2.DATA["categories"],v2.CATS) for group in groups if v2.forum_style(group[1])==f.name and group[1] in v3.CONVERT]
        if len(matches)!=1:return False
        old,new,(_,name,sources,guide,color,ro)=matches[0]
        specs={s["name"]:s for s in old["channels"]}
        allow=v2.access(old,specs[sources[0]])
        nsfw=specs[sources[0]].get("age_restricted",False)
        if f.nsfw!=nsfw or not await live_text_replacement(new,name,allow,nsfw):return False
        if any(src in v2.DATA["lore"] for src in sources):return False
        threads={t.id:t for t in await active_for(f.id)}
        async for t in f.archived_threads(limit=None):threads[t.id]=t
        if len(threads)!=len(sources):return False
        names={v2.post_style(src):src for src in sources}
        for t in threads.values():
            src=names.get(t.name)
            if src is None:return False
            body=f"**{v2.title(src)}**\n\n{guide}.\n\nThis is a location or subject reference. Create a separate forum post for your scene, use the matching tag, and include participants, time and any consent requirements. Details not yet approved are provisional."
            expected=v2.embed(src,body,color)
            m=await t.fetch_message(t.id)
            if m.author.id!=client.user.id or m.content or m.attachments or m.reactions or m.pinned or len(m.embeds)!=1:return False
            e=m.embeds[0]
            if e.title!=expected.title or e.description!=expected.description or e.footer.text!=expected.footer.text or e.colour!=expected.colour:return False
            async for other in t.history(limit=None):
                if other.id!=m.id:return False
        return set(threads)
    forums_removed=0
    for a in forum_archives:
        for f in a.channels:
            if not isinstance(f,discord.ForumChannel):continue
            try:
                verified=await unused_forum(f)
                if verified:
                    await f.delete(reason=REASON);forums_removed+=1
                    deleted_threads.update(verified)
                    print("Removed redundant setup-only forum:",f.name,flush=True)
                else:print("Preserved unverified forum:",f.name,flush=True)
            except (discord.HTTPException, ValueError, TypeError) as e:print("Preserved forum; verification unavailable:",f.name,type(e).__name__,flush=True)
    current=await guild.fetch_channels()
    for a in archives+forum_archives:
        if not any(getattr(c,"category_id",None)==a.id for c in current):
            await a.delete(reason=REASON)
            print("Removed empty original archive:",a.name,flush=True)
    print("NOCTAVIA CLEANUP COMPLETE; redundant text channels removed:",removed,"unused forums removed:",forums_removed,flush=True)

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
