"""Publish approved-for-development literary manuscripts in existing reference threads."""
import json
from pathlib import Path
import discord
import redesign_noctavia as v2
import polish_lore
import rename_noctavia

VOLUMES=json.loads(Path(__file__).with_name("royal_volumes.json").read_text(encoding="utf-8"))
MARK="NOCTAVIA • Royal Library / "
DIV="────────── ❦ ──────────"
REASON="Publish expanded Noctavian literary volumes"
MENTIONS=discord.AllowedMentions.none()
ROMANS=["I","II","III","IV","V","VI","VII","VIII","IX","X","XI","XII"]
SOURCE={"culture":"society-and-everyday-life"}
REVIEW_ID=1583184323954344027
REVIEW_MARK=MARK+"worldbuilder-review"
REVIEW_BODY="""**Domestic proposals recorded in Volumes I, IV and VI**
Primal Concord; Baronial Tumults; Charter of Threefold Fealty; Cathedral of Saint Ordel; Crisis of the Veiled Sun; Synod of the Iron Chalice; Edict of Eightfold Equilibrium; War of the Broken Scepter; Council of Concord; Law of the Sacred Twelve as historical explanation of the already fixed roster; four Great Offices; Octagonal Synod and Eight Divine Colleges beneath the Supreme Hierophant; Diet of Peers; Royal Free Charters; Charter of the Hearth; Seven High Fellowships; Grammar Chantries and Collegiate Lyceums; Lucernarium; Solar and Midnight Nuptials; Nox Memoriae and Grand Mourning; Privilege of the Sacred Porch.

The literary volumes are development lore pending final owner/canon review. The six renamed houses retain their prior spheres of influence; genealogies and holdings are not assigned. Detailed succession, penalties, magical licensing, feeding laws, and exact legal terms remain unresolved. The specific royal characters remain open within the fixed twelve-slot registry.

**Shared-world boundaries**
No precise vampire physiology, lifespan, reproduction, feeding, transformations or vulnerabilities are established. No historical Erriad trade routes, treaties, border alignments, or shared royal ancestry are asserted. The full species guide, exact shared map, historical dates, and Erriad queen discrepancy require mutual clarification. The Veyrac is an approved name, not an established course or cross-border route. Saint Ordel is a local proposed name; no new divine authority is implied.

**Writer safeguards**
In-world obligations never override player consent. Major character consequences, extraordinary magic, and changes to canon require the relevant consent and staff approval. The published manuscripts intentionally omit OOC mechanics. Review and approve individual additions before treating them as settled canon."""

def valid_source(m,client):
    if not m.guild or m.guild.id!=v2.TARGET or m.author.id!=client.user.id or len(m.embeds)!=1:return None
    marker=m.embeds[0].footer.text or ""
    if not marker.startswith(MARK):return None
    tail=marker[len(MARK):]
    if tail=="worldbuilder-review" and m.channel.id==REVIEW_ID:return tail
    for key,volume in VOLUMES.items():
        if m.channel.id==int(volume["channel"]) and tail in {key+"/index",*(key+"/"+str(i) for i in range(1,len(volume["chapters"])+1))}:
            return tail
    return None

def chapter_embed(key,v,n,color):
    name,body=v["chapters"][n-1]
    # Keep language in-world; remove the remaining literal OOC term.
    body=body.replace("a character's profession","its holder's profession")
    e=discord.Embed(title="♛  "+v2.gothic("Chapter "+ROMANS[n-1])+" — "+name,
        description=DIV+"\n\n"+body+"\n\n"+DIV,color=color)
    e.set_footer(text=MARK+key+"/"+str(n))
    if len(e.description)>3900:raise RuntimeError("Chapter exceeds edit limit "+key)
    return e

def index_embed(key,v,color):
    body="*"+v["subtitle"]+"*\n\n"+DIV+"\n\n"
    body+="**VOLUME "+v["number"]+" · CONTENTS**\n\n"
    body+="\n".join("**"+ROMANS[i]+"** — "+ch[0] for i,ch in enumerate(v["chapters"]))
    body+="\n\n"+DIV+"\n\n*Read the chapters below in order.*"
    e=discord.Embed(title="♛  "+v2.gothic(v["title"]),description=body,color=color)
    e.set_footer(text=MARK+key+"/index")
    return e

def fingerprint(e):
    return (e.title,e.description,e.footer.text,e.colour.value)

async def apply(g,client,view):
    if g.id!=v2.TARGET or not g.me.guild_permissions.administrator:raise RuntimeError("Wrong guild or bot permission")
    counts={"chapters_created":0,"chapters_existing":0,"indexes_updated":0,"indexes_existing":0,"staff_edits_preserved":0,"failed":0}
    for key,v in VOLUMES.items():
        t=None;archived=False;locked=False
        try:
            t=await client.fetch_channel(int(v["channel"]))
            if not isinstance(t,discord.Thread) or t.guild.id!=g.id or not isinstance(t.parent,discord.ForumChannel):raise RuntimeError("Wrong reference thread")
            src=SOURCE.get(key,key)
            expected_parent={"ancient-history":"history-and-geography","government-and-law":"laws-and-governance","culture":"religion-and-culture"}[key]
            if t.parent.name!=v2.forum_style(expected_parent) or t.parent.permissions_for(g.default_role).view_channel:raise RuntimeError("Unexpected library scope")
            starter=await t.fetch_message(t.id)
            is_old=polish_lore.candidate(starter,client,src)
            is_index=valid_source(starter,client)==key+"/index"
            if not is_old and not is_index:raise RuntimeError("Unrecognized starter")
            color=starter.embeds[0].colour.value
            previous=polish_lore.new_embed(src,rename_noctavia.replace_names(polish_lore.PAGES[src]),color)
            if is_old and fingerprint(starter.embeds[0])!=fingerprint(previous):
                counts["staff_edits_preserved"]+=1
                print("VOLUME SKIPPED staff-edited starter",key,flush=True)
                continue
            planned={key+"/"+str(i):chapter_embed(key,v,i,color) for i in range(1,len(v["chapters"])+1)}
            index=index_embed(key,v,color)
            existing={}
            async for m in t.history(limit=None,oldest_first=True):
                mark=valid_source(m,client)
                if mark in planned:
                    if mark in existing:raise RuntimeError("Duplicate chapter "+mark)
                    existing[mark]=m
            archived=t.archived;locked=t.locked
            if archived and (len(existing)!=len(planned) or not is_index):
                t=await t.edit(archived=False,reason=REASON)
            for marker,e in planned.items():
                if marker in existing:
                    counts["chapters_existing"]+=1
                    if fingerprint(existing[marker].embeds[0])!=fingerprint(e):
                        counts["staff_edits_preserved"]+=1
                    continue
                m=await t.send(embed=e,view=view,allowed_mentions=MENTIONS)
                check=await t.fetch_message(m.id)
                if valid_source(check,client)!=marker or fingerprint(check.embeds[0])!=fingerprint(e):raise RuntimeError("Chapter publication verification failed")
                existing[marker]=check
                counts["chapters_created"]+=1
                print("VOLUME CHAPTER VERIFIED",marker,t.id,m.id,flush=True)
            if not is_index:
                fresh=await t.fetch_message(t.id)
                if not polish_lore.candidate(fresh,client,src) or fingerprint(fresh.embeds[0])!=fingerprint(previous):
                    counts["staff_edits_preserved"]+=1
                    print("VOLUME INDEX PRESERVED",key,flush=True)
                else:
                    await fresh.edit(embed=index,view=view,allowed_mentions=MENTIONS)
                    check=await t.fetch_message(t.id)
                    if valid_source(check,client)!=key+"/index" or fingerprint(check.embeds[0])!=fingerprint(index):raise RuntimeError("Volume index verification failed")
                    counts["indexes_updated"]+=1
            else:counts["indexes_existing"]+=1
            print("VOLUME VERIFIED",key,"chapters",len(existing),"thread",t.id,flush=True)
        except (discord.HTTPException,RuntimeError,ValueError,KeyError) as e:
            counts["failed"]+=1;print("VOLUME FAILED",key,type(e).__name__,str(e),flush=True)
        finally:
            if t and archived and not t.archived:
                try:await t.edit(archived=True,locked=locked,reason=REASON)
                except discord.HTTPException:
                    counts["failed"]+=1;print("VOLUME ARCHIVE RESTORE FAILED",key,flush=True)
    try:
        ch=await client.fetch_channel(REVIEW_ID)
        r=next((r for r in g.roles if r.name=="Rules Accepted"),None)
        if ch.guild.id!=g.id or not r or ch.permissions_for(g.default_role).view_channel or ch.permissions_for(r).view_channel:raise RuntimeError("Review destination not restricted")
        found=[]
        async for m in ch.history(limit=None):
            if valid_source(m,client)=="worldbuilder-review":found.append(m)
        if len(found)>1:raise RuntimeError("Duplicate review appendices")
        if not found:
            e=discord.Embed(title="Royal Library · Worldbuilder's review",description=REVIEW_BODY,color=v2.SAGE)
            e.set_footer(text=REVIEW_MARK)
            m=await ch.send(embed=e,view=view,allowed_mentions=MENTIONS)
            if valid_source(await ch.fetch_message(m.id),client)!="worldbuilder-review":raise RuntimeError("Review appendix verification failed")
            print("VOLUME REVIEW VERIFIED",ch.id,m.id,flush=True)
        else:print("VOLUME REVIEW EXISTS",ch.id,found[0].id,flush=True)
    except (discord.HTTPException,RuntimeError,ValueError) as e:
        counts["failed"]+=1;print("VOLUME REVIEW FAILED",type(e).__name__,str(e),flush=True)
    print("VOLUME AUDIT COMPLETE",counts,flush=True)
