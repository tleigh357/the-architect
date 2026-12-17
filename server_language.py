"""Audit live Noctavia setup language and remove verified retired bot-only archives."""
import io
import json
import re
import discord
import redesign_noctavia as v2
import rename_noctavia
import scene_channels

REASON="Owner requested channel language cleanup and removal of retired archives"
REVIEW_ID=1583184323954344027
BACKUP="NOCTAVIA • Retired reference export v1"
MENTIONS=discord.AllowedMentions.none()
LEGACY={
1583187142534766735:"library",1583187126143680654:"library",1583187110268248307:"library",1583187100298248313:"library",
1583187182430982154:"the-capital",1583187204832895076:"forest-of-ostrahn",1583187208834130044:"vauclaire-basin",1583187229528817915:"lake-orsanne",1583187213959827528:"dravennic-range",1583187217495625769:"coast-of-merault",1583187233715003602:"the-borderlands",1583187248453783682:"private-residences",1583187260248162364:"cathedral-and-temples",1583187281693515796:"the-inquisition",1583188359088439398:"noble-assembly",1583188396170416200:"velvet-salons",1583188402252288121:"the-whisper-market",1583188409823002647:"sanguine-houses"}
LEGACY_VOLS={1583187104819708036:1583224963492483208,1583187139531903058:1583224969641599018,1583187123912183850:1583224975307833347}
TOPICS={
"welcome":"Begin here; read the entry covenant before joining the realm.",
"rules-and-consent":"Community rules and explicit acceptance.",
"announcements":"Official announcements, changes and community notices.",
"the-bots":"The server's bot guides and commands.",
"introductions":"Introduce yourself and meet fellow writers.",
"questions-and-help":"Ask questions, request assistance and find your way.",
"out-of-character":"Day-to-day conversation between writers.",
"role-requests":"Request character affiliations or restricted roles from staff.",
"capital-streets":"In-character scenes in the streets of the royal capital.",
"inn-and-tavern":"In-character conversation, meetings and tavern scenes.",
"throne-room":"Royal audiences and formal court scenes.",
"royal-ballroom":"Balls, receptions and social scenes at court.",
"council-chamber":"Private royal council deliberations.",
"diplomatic-chambers":"Diplomatic correspondence and meetings.",
"clerical-council":"Clerical council discussions and decisions.",
"confessional-requests":"Request fictional confessional scenes; do not share confidential personal information.",
"guard-barracks":"In-character guard life, training and camaraderie.",
"military-council":"Private in-character military planning.",
"noble-parlour":"Social conversation and encounters among noble characters.",
"velvet-parlour":"Private social and in-character conversation.",
"canon-ledger":"Approved canon and continuity records.",
"approved-events":"Approved events and their continuity outcomes.",
"house-records":"Approved house histories, records and affiliations.",
"treaties-and-continuity":"Ratified treaties and cross-realm continuity records.",
"pending-lore":"Unapproved lore and staff review.",
"staff-discussion":"Private staff coordination.",
"council-discussion":"Private discussion of pending canon."
}
# Explicitly approved names and safe corrections; do not rename the Veil itself,
# divine names, registered user characters, or invent new shared-world lore.
REPLACEMENTS=dict(rename_noctavia.NAMES)
REPLACEMENTS.update({"House Sanguis-Vane":"House Sanguis-Vane", # unidentified draft lineage: leave unchanged
    "house names and genealogies":"house genealogies and holdings",
    "house names and lineages":"house lineages and holdings",
    "final community rules and age policy":"age-access policy and future rules revisions",
    "Vesperian Mountain":"Dravennic Range",
    "Whispering Spire":"Cathedral of Saint Ordel",
    "vesperian-mountains":"dravennic-range",
    "valemere-lowlands":"vauclaire-basin",
    "lake-asterelle":"lake-orsanne",
    "mourning-coast":"coast-of-merault",
    "the-everveil":"forest-of-ostrahn",
    "house-of-the-veil":"house-dauvren",
    "house-of-the-chalice":"house-vardonne",
    "house-of-the-thorn":"house-draust",
    "house-of-the-gilded-rose":"house-bellecour",
    "house-of-the-obsidian-quill":"house-mornavec",
    "house-of-the-ivory-moon":"house-ordelain"})
def clean(s,redirects):
    if not s:return s
    for old,new in sorted(REPLACEMENTS.items(),key=lambda v:-len(v[0])):
        if old==new:continue
        s=re.sub(r"(?<![\w-])"+re.escape(old)+r"(?![\w-])",lambda _:new,s,flags=re.I)
    s=s.replace("Cathedral-Sanctum of the Cathedral of Saint Ordel","Cathedral of Saint Ordel").replace("Cathedral of the Cathedral of Saint Ordel","Cathedral of Saint Ordel")
    pattern=rf"https?://(?:www\.)?discord(?:app)?\.com/channels/{v2.TARGET}/(\d+)(?:/\d+)?"
    s=re.sub(pattern,lambda m:f"https://discord.com/channels/{v2.TARGET}/{redirects[int(m.group(1))]}" if int(m.group(1)) in redirects else m.group(0),s)
    s=re.sub(r"<#(\d+)>",lambda m:f"<#{redirects[int(m.group(1))]}>" if int(m.group(1)) in redirects else m.group(0),s)
    return s
def embed_clean(e,redirects):
    d=e.to_dict()
    for k in ("title","description","url"):
        if k in d:d[k]=clean(d[k],redirects)
    for f in d.get("fields",[]):
        for k in ("name","value"):
            if k in f:f[k]=clean(f[k],redirects)
    # Footer marker and components are preserved: they identify staff-editable pages.
    return discord.Embed.from_dict(d)
def fp(c):
    return (getattr(c,"category_id",None),getattr(c,"nsfw",False),scene_channels.acl(c))
async def retired(g,client,channels,archive):
    """Inspect all retired threads first. Build redirects and a private export;
    never delete a forum that has user writing or attachments."""
    active={scene_channels.canonical(c.name):c for c in channels
            if isinstance(c,discord.TextChannel) and c.category_id!=archive.id}
    lib=next((c for c in channels if isinstance(c,discord.ForumChannel) and scene_channels.canonical(c.name)=="royal-library"),None)
    if not lib:raise RuntimeError("live royal library unavailable")
    redirects=dict(LEGACY_VOLS);safe={}
    for c in channels:
        if c.id not in LEGACY or c.category_id!=archive.id or not isinstance(c,discord.ForumChannel):continue
        key=LEGACY[c.id]
        target=lib if key=="library" else active.get(key)
        if not target:
            print("LANGUAGE ARCHIVE PRESERVED missing live replacement",c.id,flush=True);continue
        if c.permissions_for(g.default_role).view_channel:raise RuntimeError("retired forum unexpectedly public")
        redirects[c.id]=target.id
        records=[];ok=True
        for t in await scene_channels.get_threads(g,c):
            redirects[t.id]=LEGACY_VOLS.get(t.id,target.id)
            messages=[]
            async for m in t.history(limit=None,oldest_first=True):
                if m.author.id!=client.user.id or m.attachments or m.stickers:
                    ok=False;break
                messages.append({"id":m.id,"content":m.content,"embeds":[e.to_dict() for e in m.embeds],"created":m.created_at.isoformat()})
            if not ok:break
            records.append({"id":t.id,"name":t.name,"messages":messages})
        if ok:safe[c.id]={"name":c.name,"id":c.id,"threads":records}
        else:print("LANGUAGE ARCHIVE PRESERVED participant content",c.id,flush=True)
    return redirects,safe
async def audit_channel(c,client,redirects,active_threads):
    topic_changes=messages_changed=bot_messages=0
    before=fp(c)
    if isinstance(c,(discord.TextChannel,discord.ForumChannel)):
        topic=c.topic
        new=clean(topic,redirects)
        key=scene_channels.canonical(c.name)
        if topic in ("Noctavia • Development lore / notices","Noctavia • Roleplay and worldbuilding") and key in TOPICS:
            new="Noctavia • "+TOPICS[key]
        # Migration-owned scene topics and operational role/registry topics stay intact.
        if scene_channels.MARK not in (topic or "") and new!=topic:
            await c.edit(topic=new,reason=REASON)
            after=await client.fetch_channel(c.id)
            if fp(after)!=before or after.topic!=new:raise RuntimeError("topic readback differs")
            topic_changes+=1
    surfaces=[]
    if isinstance(c,discord.TextChannel):
        surfaces=[c]
    elif isinstance(c,discord.ForumChannel):
        surfaces=await scene_channels.get_threads(c.guild,c)
    for surface in surfaces:
        # Only known bot-authored messages; do not rewrite player submissions or RP.
        changes=[]
        async for m in surface.history(limit=None):
            if m.author.id!=client.user.id:continue
            bot_messages+=1
            content=clean(m.content,redirects)
            embeds=[embed_clean(e,redirects) for e in m.embeds]
            # Preserve attachments, components and immutable staff controls.
            if content!=m.content or any(a.to_dict()!=b.to_dict() for a,b in zip(embeds,m.embeds)):
                if len(content)>2000 or any(len(e)>6000 or len(e.description or "")>4096 or len(e.title or "")>256 for e in embeds) or sum(len(e) for e in embeds)>6000:
                    print("LANGUAGE REVIEW oversized proposed edit",c.id,m.id,flush=True);continue
                changes.append((m,content,embeds))
        was_archived=isinstance(surface,discord.Thread) and surface.archived
        was_locked=isinstance(surface,discord.Thread) and surface.locked
        if changes and was_archived:await surface.edit(archived=False,reason=REASON)
        try:
            for m,content,embeds in changes:
                kwargs={"allowed_mentions":MENTIONS}
                if content!=m.content:kwargs["content"]=content
                if any(a.to_dict()!=b.to_dict() for a,b in zip(embeds,m.embeds)):kwargs["embeds"]=embeds
                check=await m.edit(**kwargs)
                if check.content!=content or len(check.embeds)!=len(embeds):raise RuntimeError("message readback failed")
                messages_changed+=1
        finally:
            if changes and was_archived:await surface.edit(archived=True,locked=was_locked,reason=REASON)
    print("LANGUAGE CHANNEL VERIFIED",c.id,c.name,"bot messages",bot_messages,"updates",messages_changed,"topics",topic_changes,flush=True)
    return messages_changed,topic_changes

async def remove_retired(g,client,archive,safe):
    if not safe:return 0
    review=await client.fetch_channel(REVIEW_ID)
    accepted=next(r for r in g.roles if r.name=="Rules Accepted")
    if review.guild.id!=g.id or review.permissions_for(g.default_role).view_channel or review.permissions_for(accepted).view_channel:
        raise RuntimeError("staff export destination not private")
    data=json.dumps({"purpose":"Before deletion: bot-generated reference records only","forums":list(safe.values())},ensure_ascii=False,indent=2).encode()
    # Export one compact staff-only receipt before deleting channel objects.
    previous=[]
    async for m in review.history(limit=None):
        if m.author.id==client.user.id and BACKUP in m.content:previous.append(m)
    if not previous:
        m=await review.send(content="**Retired reference export** · original bot-generated records, retained in one file instead of sidebar archives.\n-# "+BACKUP,file=discord.File(io.BytesIO(data),filename="Noctavia-Retired-References.json"),allowed_mentions=MENTIONS)
        check=await review.fetch_message(m.id)
        if len(check.attachments)!=1 or check.attachments[0].size!=len(data):raise RuntimeError("retired backup verification failed")
    else:
        # Never delete an unexported forum when retrying a partially completed run.
        check=previous[0]
        if len(check.attachments)!=1:raise RuntimeError("invalid archived reference export")
        saved=json.loads(await check.attachments[0].read())
        saved_ids={v["id"] for v in saved["forums"]}
        if not set(safe).issubset(saved_ids):raise RuntimeError("archive export does not cover every forum")
    deleted=0
    for cid,record in safe.items():
        c=await client.fetch_channel(cid)
        if c.category_id!=archive.id or cid not in LEGACY:raise RuntimeError("retired source moved")
        fresh=set()
        safe_now=True
        for t in await scene_channels.get_threads(g,c):
            async for m in t.history(limit=None):
                if m.author.id!=client.user.id or m.attachments or m.stickers:
                    safe_now=False
                    break
                fresh.add(m.id)
            if not safe_now:break
        expected={m["id"] for t in record["threads"] for m in t["messages"]}
        if not safe_now or fresh!=expected:
            print("LANGUAGE ARCHIVE PRESERVED changed since export",cid,flush=True);continue
        await c.delete(reason=REASON)
        deleted+=1
        print("LANGUAGE ARCHIVE DELETED",cid,flush=True)
    current=await g.fetch_channels()
    if not any(c.category_id==archive.id for c in current if not isinstance(c,discord.CategoryChannel)):
        await archive.delete(reason=REASON)
        print("LANGUAGE EMPTY ARCHIVE CATEGORY DELETED",archive.id,flush=True)
    return deleted

async def apply(g,client):
    if g.id!=v2.TARGET or not g.me.guild_permissions.administrator:raise RuntimeError("Wrong guild or privilege")
    all_channels=await g.fetch_channels()
    archives=[c for c in all_channels if isinstance(c,discord.CategoryChannel) and c.name==scene_channels.ARCHIVE]
    if len(archives)>1:raise RuntimeError("multiple retired archive categories")
    archive=archives[0] if archives else None
    redirects,safe=await retired(g,client,all_channels,archive) if archive else ({}, {})
    total=messages=topics=failed=0
    for c in all_channels:
        if isinstance(c,discord.CategoryChannel) or (archive and c.category_id==archive.id):continue
        total+=1
        if not isinstance(c,(discord.TextChannel,discord.ForumChannel)):
            print("LANGUAGE CHANNEL VERIFIED",c.id,c.name,"non-text channel",flush=True);continue
        try:
            a,b=await audit_channel(c,client,redirects,None);messages+=a;topics+=b
        except (discord.HTTPException,RuntimeError,ValueError) as e:
            failed+=1;print("LANGUAGE CHANNEL FAILED",c.id,c.name,type(e).__name__,str(e),flush=True)
    print("LANGUAGE ACTIVE AUDIT VERIFIED","channels",total,"message updates",messages,"topic updates",topics,"failures",failed,flush=True)
    deleted=0
    if archive and not failed:
        deleted=await remove_retired(g,client,archive,safe)
    print("LANGUAGE AUDIT COMPLETE","channels",total,"message updates",messages,"topic updates",topics,"failures",failed,"archives deleted",deleted,flush=True)
