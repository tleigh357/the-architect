"""Remove obsolete bot-only forum placeholders from converted scene channels."""
import re
import discord
import scene_channels as sc
import redesign_noctavia as v2
import library_forum as lib
import server_language as lang

REASON="Remove obsolete forum setup placeholders from the active roleplay channels"
MENTIONS=discord.AllowedMentions.none()
GUIDE_FOOTER="In Tenebris, Aeternitas · Location Guide"
INSTRUCTION="This is a location or subject reference. Create a separate forum post for your scene, use the matching tag, and include participants, time and any consent requirements. Details not yet approved are provisional."
OLD_DISCUS="Use a separate post for discussion or roleplay."
NEW_DISCUS="Write in the channel or open a thread for a separate scene."
REFMARK=re.compile(r"(?:^|\n\n)-# "+re.escape(sc.MARK)+r" / source (\d+)\s*$")
REFLINE=re.compile(r"^• \[(.+?)\]\(https://discord.com/channels/(\d+)/(\d+)/(\d+)\)$")
DIV="────────── 𓏲ּ𝄢 ──────────"
GUIDE_TEXTS={lang.clean(group[3]+".",{}) for _,groups in v2.CATS for group in groups}
VOLUME={3:"V",4:"V",5:"III",6:"II",8:"III",9:"VIII"}

def candidate(m,client):
    if m.author.id!=client.user.id or m.attachments or m.stickers or m.components or m.webhook_id:return None
    match=REFMARK.search(m.content or "")
    if not match:return None
    body=m.content[:match.start()].strip()
    # A copied system heading contains no lore. Preserve anything else.
    if not m.embeds and re.fullmatch(r"❦ [^\n]{1,100}",body):
        return ("heading",body.removeprefix("❦ "))
    if body or len(m.embeds)!=1:return None
    e=m.embeds[0]
    if not (e.footer.text or "").startswith("NOCTAVIA  •  In Tenebris, Aeternitas  |  Noctavia v2 / "):return None
    d=e.to_dict()
    if any(k in d for k in ("fields","image","thumbnail","video","author","url")):return None
    description=e.description or ""
    match=re.fullmatch(re.escape(DIV)+r"\n\n\*\*(.+?)\*\*\n\n([^\n]+)\n\n"+re.escape(INSTRUCTION)+r"\n\n"+re.escape(DIV),description)
    if match and match.group(2) in GUIDE_TEXTS:return ("placeholder",match.group(1))
    # Strict template only: any unexpected prose is not deletable.
    return None

async def clean_channel(c,client,index,library_links):
    before=(c.name,c.topic,c.category_id,c.nsfw,sc.acl(c))
    messages=[m async for m in c.history(limit=None)]
    guides=[m for m in messages if m.author.id==client.user.id and len(m.embeds)==1 and m.embeds[0].footer.text in (sc.MARK+" / guide",GUIDE_FOOTER)]
    if len(guides)!=1:raise RuntimeError("expected exactly one pinned location guide")
    guide=guides[0]
    if not guide.pinned:raise RuntimeError("location guide unexpectedly unpinned")
    # Keep any message which has participant replies or an attached thread.
    replied={m.reference.message_id for m in messages if m.reference and m.reference.message_id}
    thread_ids={t.id for t in c.threads}
    async for t in c.archived_threads(limit=None):thread_ids.add(t.id)
    # A starter-message thread uses its original message ID.
    deletions={}
    for m in messages:
        kind=candidate(m,client)
        if kind and m.id!=guide.id and m.id not in replied and m.id not in thread_ids and not m.pinned:
            deletions[m.id]=(m,kind)
    # Fix the guide before deleting any of its linked material. Keep distinct
    # local setting names from empty seed posts, while preserving actual lore links.
    e=discord.Embed.from_dict(guide.embeds[0].to_dict())
    body=e.description or ""
    heading="\n\n**Location references**\n"
    if heading in body:
        first,refs=body.split(heading,1)
        retained=[];settings=[]
        for line in refs.splitlines():
            match=REFLINE.fullmatch(line)
            if match and int(match.group(2))==c.guild.id and int(match.group(3))==c.id and int(match.group(4)) in deletions:
                title=match.group(1)
                if title.casefold()!=sc.canonical(c.name).replace("-"," ").casefold() and title not in settings:settings.append(title)
            else:retained.append(line)
        body=first
        if settings:
            body+="\n\n**Local settings**\n"+" · ".join(settings)
        if retained:body+=heading+"\n".join(retained)
    link=library_links[VOLUME[index]]
    library_line=f"\n\n[Read the relevant lore in the Royal Library]({link})"
    if library_line not in body:body+=library_line
    e.description=body
    e.set_footer(text=GUIDE_FOOTER)
    if e.to_dict()!=guide.embeds[0].to_dict():
        await guide.edit(embed=e,allowed_mentions=MENTIONS)
    fresh=await c.fetch_message(guide.id)
    if not fresh.pinned or fresh.embeds[0].description!=body:raise RuntimeError("guide readback differs")
    # Remove only positively identified, unreferenced boilerplate.
    removed=changed=0
    for mid,(m,kind) in deletions.items():
        fresh=await c.fetch_message(mid)
        if candidate(fresh,client)!=kind or fresh.pinned:raise RuntimeError("placeholder changed during cleanup")
        await fresh.delete()
        try:await c.fetch_message(mid)
        except discord.NotFound:removed+=1
        else:raise RuntimeError("placeholder still present")
    # Clean stale routing language in retained migration copies without stripping
    # their lore, attachments, staff editing buttons, or valid references.
    for m in messages:
        if m.id in deletions or m.id==guide.id or m.author.id!=client.user.id:continue
        if not REFMARK.search(m.content or ""):continue
        newcontent=REFMARK.sub("",m.content or "").strip()
        embeds=[]
        for old in m.embeds:
            copy=discord.Embed.from_dict(old.to_dict())
            if copy.description:
                copy.description=copy.description.replace(INSTRUCTION,NEW_DISCUS).replace(OLD_DISCUS,NEW_DISCUS)
            embeds.append(copy)
        if not newcontent and not embeds:continue
        if newcontent==m.content and all(a.to_dict()==b.to_dict() for a,b in zip(embeds,m.embeds)):continue
        kwargs={"allowed_mentions":MENTIONS}
        if newcontent!=m.content:kwargs["content"]=newcontent
        if any(a.to_dict()!=b.to_dict() for a,b in zip(embeds,m.embeds)):kwargs["embeds"]=embeds
        await m.edit(**kwargs)
        verified=await c.fetch_message(m.id)
        if verified.content!=newcontent or any(a.to_dict()!=b.to_dict() for a,b in zip(verified.embeds,embeds)):raise RuntimeError("retained reference readback differs")
        changed+=1
    after=await client.fetch_channel(c.id)
    if (after.name,after.topic,after.category_id,after.nsfw,sc.acl(after))!=before:raise RuntimeError("channel details changed")
    print("SCENE CLEANUP VERIFIED",sc.canonical(c.name),c.id,"redundant posts removed",removed,"references cleaned",changed,flush=True)
    return removed,changed

async def apply(g,client):
    if g.id!=v2.TARGET or not g.me.guild_permissions.administrator:raise RuntimeError("wrong guild or privilege")
    channels=await g.fetch_channels()
    cats={c.id:c.name for c in channels if isinstance(c,discord.CategoryChannel)}
    library=next(c for c in channels if isinstance(c,discord.ForumChannel) and lib.is_name(c.name))
    links={}
    for t in await lib.threads(library):
        m=await t.fetch_message(t.id)
        marker=lib.recognized(m,client)
        if not marker:continue
        key=marker.removeprefix(lib.MARK)
        links[key]=t.jump_url if hasattr(t,"jump_url") else f"https://discord.com/channels/{g.id}/{t.id}"
        # Volume V had an outdated instruction to use location forums.
        if key=="V":
            e=discord.Embed.from_dict(m.embeds[0].to_dict())
            new=(e.description or "").replace("Use the location forums to start scenes","Use the location channels to start scenes")
            if new!=e.description:
                if t.archived:await t.edit(archived=False,reason=REASON)
                e.description=new
                await m.edit(embed=e,allowed_mentions=MENTIONS)
                check=await t.fetch_message(m.id)
                if check.embeds[0].description!=new:raise RuntimeError("Atlas navigation wording readback differs")
    if not set(VOLUME.values()).issubset(links):raise RuntimeError("missing reference volumes")
    targets=[]
    for c in channels:
        if not isinstance(c,discord.TextChannel):continue
        for index,plan in sc.PLAN.items():
            if sc.canonical(c.name) in plan and cats.get(c.category_id)==v2.category_style(v2.CATS[index][0]):
                targets.append((c,index))
    if len(targets)!=sum(map(len,sc.PLAN.values())):raise RuntimeError("scene channel count differs")
    removed=changed=0;failed=[]
    for c,index in targets:
        try:
            a,b=await clean_channel(c,client,index,links);removed+=a;changed+=b
        except (discord.HTTPException,RuntimeError,ValueError) as ex:
            failed.append(sc.canonical(c.name))
            print("SCENE CLEANUP FAILED",sc.canonical(c.name),type(ex).__name__,str(ex),flush=True)
    print("SCENE CLEANUP COMPLETE","channels",len(targets),"removed",removed,"retained cleaned",changed,"failed",failed,flush=True)
