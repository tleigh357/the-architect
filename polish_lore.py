"""One-time, compare-before-write polish of original Noctavia reference pages."""
import hashlib
import json
from pathlib import Path
import discord
import redesign_noctavia as v2

PAGES=json.loads(Path(__file__).with_name("polished_lore.json").read_text(encoding="utf-8"))
REASON="Noctavia literary polish; preserve staff revisions"
MENTIONS=discord.AllowedMentions.none()
DIV="────────── ❦ ──────────"

def candidate(m,client,src):
    return m.author.id==client.user.id and len(m.embeds)==1 and (m.embeds[0].footer.text or "")=="NOCTAVIA  •  In Tenebris, Aeternitas  |  "+v2.MARK+" / "+src

def fingerprint(e):return (e.title,e.description,e.footer.text)

def new_embed(src,body,color):
    e=v2.embed(src,body,color)
    e.description=DIV+"\n\n"+body+"\n\n"+DIV
    if len(e.description)>4000:raise ValueError("Lore exceeds editor limit: "+src)
    return e

async def apply(g,client,lore_view):
    if g.id!=v2.TARGET or not g.me.guild_permissions.administrator:raise RuntimeError("Wrong guild or missing administrator")
    counters={"updated":0,"already polished":0,"staff-edited preserved":0,"missing":0,"failed":0}
    async def update(ch,m,src,ro=True):
        if not candidate(m,client,src):raise ValueError("Unrecognized source message")
        oldbody=v2.DATA["lore"][src]+("" if ro else "\n\nUse a separate post for discussion or roleplay.")
        body=PAGES[src]+("" if ro else "\n\n*Use a separate post for discussion or roleplay.*")
        color=m.embeds[0].colour
        original=v2.embed(src,oldbody,color)
        desired=new_embed(src,body,color)
        if fingerprint(m.embeds[0])==fingerprint(desired):
            counters["already polished"]+=1;return
        if fingerprint(m.embeds[0])!=fingerprint(original):
            counters["staff-edited preserved"]+=1
            print("LORE PRESERVED",src,"existing content differs from original",flush=True)
            return
        # No changes to participant messages, role permissions, or thread lock state.
        if isinstance(ch,discord.Thread) and ch.archived:
            counters["failed"]+=1
            print("LORE DEFERRED",src,"archived thread; not reopening without approval",flush=True);return
        fresh=await ch.fetch_message(m.id)
        if not candidate(fresh,client,src) or fingerprint(fresh.embeds[0])!=fingerprint(original):
            counters["staff-edited preserved"]+=1;return
        await fresh.edit(embed=desired,view=lore_view,allowed_mentions=MENTIONS)
        check=await ch.fetch_message(m.id)
        if fingerprint(check.embeds[0])!=fingerprint(desired):raise RuntimeError("Verification failed")
        counters["updated"]+=1
        print("LORE POLISHED",src,ch.id,m.id,flush=True)
    seen=set()
    for _,(new,groups) in zip(v2.DATA["categories"],v2.CATS):
        cat=next((c for c in g.categories if c.name==v2.category_style(new)),None)
        if not cat:continue
        for _,name,sources,_,_,ro in groups:
            targets=[s for s in sources if s in PAGES]
            if not targets:continue
            f=next((c for c in cat.channels if isinstance(c,discord.ForumChannel) and c.name==v2.forum_style(name)),None)
            if f:
                wanted={v2.post_style(s)[:100]:s for s in targets}
                threads={t.id:t for t in f.threads if t.name in wanted}
                try:
                    async for t in f.archived_threads(limit=None):
                        if t.name in wanted:threads[t.id]=t
                except discord.HTTPException:
                    print("LORE ARCHIVE LOOKUP UNAVAILABLE",name,flush=True)
                for src in targets:
                    matches=[t for t in threads.values() if wanted[t.name]==src]
                    if len(matches)!=1:continue
                    t=matches[0];seen.add(src)
                    try:await update(t,await t.fetch_message(t.id),src,ro)
                    except (discord.HTTPException,ValueError,RuntimeError) as e:
                        counters["failed"]+=1;print("LORE FAILED",src,type(e).__name__,str(e),flush=True)
    # Kept text channels may retain an original seed, notably the pending ledger.
    for src in PAGES:
        if src in seen:continue
        matches=[ch for ch in g.text_channels if ch.name in (src,"✧・"+src)]
        if len(matches)!=1:continue
        ch=matches[0]
        try:
            seeds=[]
            async for m in ch.history(limit=None):
                if candidate(m,client,src):seeds.append((m,True));continue
                body=v2.DATA["lore"][src]
                digest=hashlib.sha256(body.encode()).hexdigest()[:12]
                if m.author.id==client.user.id and not m.embeds and m.content==f"{body}\n\n-# Noctavia setup • {src} • 1/1 • {digest}":
                    seeds.append((m,False))
            if len(seeds)!=1:continue
            seen.add(src);m,is_embed=seeds[0]
            if is_embed:
                await update(ch,m,src)
            else:
                e=new_embed(src,PAGES[src],v2.SAGE)
                fresh=await ch.fetch_message(m.id)
                if fresh.content!=m.content or fresh.embeds:
                    counters["staff-edited preserved"]+=1;continue
                await fresh.edit(content=None,embed=e,view=lore_view,allowed_mentions=MENTIONS)
                check=await ch.fetch_message(m.id)
                if not candidate(check,client,src) or fingerprint(check.embeds[0])!=fingerprint(e):raise RuntimeError("Verification failed")
                counters["updated"]+=1;print("LORE POLISHED",src,ch.id,m.id,flush=True)
        except (discord.HTTPException,ValueError,RuntimeError) as e:
            counters["failed"]+=1;print("LORE FAILED",src,type(e).__name__,str(e),flush=True)
    for src in PAGES:
        if src not in seen:
            counters["missing"]+=1;print("LORE NOT LOCATED",src,flush=True)
    print("LORE POLISH AUDIT",counters,flush=True)
