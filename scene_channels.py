"""Consolidate bot-only roleplay forums into ordinary scene channels, preserving ACLs."""
import discord
import redesign_noctavia as v2

MARK="NOCTAVIA • Scene channel v1"
ARCHIVE="〘 ᴀʀᴄʜɪᴠᴇᴅ ʀᴇꜰᴇʀᴇɴᴄᴇꜱ 〙"
REASON="Use text channels for roleplay spaces; retain original bot-created records"
MENTIONS=discord.AllowedMentions.none()
REVERSE_SMALL=str.maketrans({b.lower():a.lower() for a,b in zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ","ᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘQʀꜱᴛᴜᴠᴡxʏᴢ")})
def canonical(name):
    return name.removeprefix("✧・").removeprefix("✦・").lower().translate(REVERSE_SMALL)
def styled(name,prefix="✧・"):
    return prefix+v2.small(name).lower()
PLAN={
    3: {"the-capital":"The capital's neighborhoods, markets, gardens and public life."},
    4: {
        "forest-of-ostrahn":"Woodland trails, rural settlements and encounters in the ancient forest.",
        "vauclaire-basin":"Vineyards, fields, estates and market villages.",
        "lake-orsanne":"Lakeside roads, sanctuaries and waterside scenes.",
        "dravennic-range":"Mountain settlements, passes and highland strongholds.",
        "coast-of-merault":"Harbors, coastline and maritime scenes.",
        "the-borderlands":"Frontier settlements, journeys and outposts."
    },
    5: {"private-residences":"Private royal household and residential scenes."},
    6: {"cathedral-and-temples":"Worship, religious scholarship and scenes among the clergy.",
        "the-inquisition":"In-character investigations and inquisitorial activity."},
    8: {"noble-assembly":"Meetings, petitions and scenes among the nobility."},
    9: {"velvet-salons":"Private gatherings and masquerade scenes.",
        "the-whisper-market":"Clandestine encounters and unofficial trade.",
        "sanguine-houses":"Restricted in-character scenes within the Sanguine Houses."}
}

def acl(c):
    return tuple(sorted((r.id,o.pair()[0].value,o.pair()[1].value) for r,o in c.overwrites.items()))

async def get_threads(g,f):
    # Discord's guild-wide response can transiently contain orphaned thread or
    # member entries after a forum is deleted. Parse only this forum's threads.
    data=await g._state.http.get_active_threads(g.id)
    active={}
    for item in data.get("threads",[]):
        if str(item.get("parent_id"))!=str(f.id):continue
        if item.get("id") is None:raise RuntimeError("active thread has no ID")
        thread=discord.Thread(guild=g,state=g._state,data=item)
        active[thread.id]=thread
    async for t in f.archived_threads(limit=None):active[t.id]=t
    return sorted(active.values(),key=lambda t:t.id)

async def source_messages(g,client,f):
    """Never relocate or duplicate participant writing, uploaded files, or unknown records."""
    records=[]
    for t in await get_threads(g,f):
        async for m in t.history(limit=None,oldest_first=True):
            if m.author.id!=client.user.id or m.attachments or m.stickers or len(m.content or "")>1850:
                return None
            if m.content or m.embeds:
                records.append((t.name,m))
    return records

def copy_marker(mid):
    return f"{MARK} / source {mid}"

async def copy_reference(dest,record,client,view,recognize):
    name,m=record
    marker=copy_marker(m.id)
    found=[]
    async for existing in dest.history(limit=None):
        if existing.author.id==client.user.id and marker in existing.content:
            found.append(existing)
    if len(found)>1:raise RuntimeError("duplicate copied source "+str(m.id))
    if found:return found[0]
    content=((m.content or "")+"\n\n" if m.content else "")+f"-# {marker}"
    if len(content)>2000:raise RuntimeError("reference exceeds safe copied content size")
    kwargs={"content":content,"embeds":m.embeds,"allowed_mentions":MENTIONS}
    if recognize(m):kwargs["view"]=view
    new=await dest.send(**kwargs)
    check=await dest.fetch_message(new.id)
    if marker not in check.content or len(check.embeds)!=len(m.embeds):raise RuntimeError("reference copy readback failed")
    return check

async def guide(dest,client,description,rows):
    marker=MARK+" / guide"
    found=[]
    async for m in dest.history(limit=None):
        if m.author.id==client.user.id and len(m.embeds)==1 and m.embeds[0].footer.text==marker:found.append(m)
    if len(found)>1:raise RuntimeError("duplicate scene guide")
    body=description+"\n\nWrite directly here, or open a thread for a separate scene. Follow the server rules and respect other writers' character agency."
    if rows:
        body+="\n\n**Location references**\n"+"\n".join(f"• [{name.removeprefix('❦ ')}]({m.jump_url})" for name,m in rows)
    e=discord.Embed(title="♛  "+v2.gothic(canonical(dest.name).replace("-"," ").title()),description=body,color=v2.GOLD)
    e.set_footer(text=marker)
    if found:
        m=found[0]
        if m.embeds[0].to_dict()!=e.to_dict():await m.edit(embed=e,allowed_mentions=MENTIONS)
    else:m=await dest.send(embed=e,allowed_mentions=MENTIONS)
    if not m.pinned:await m.pin(reason=REASON)
    check=await dest.fetch_message(m.id)
    if not check.pinned or check.embeds[0].footer.text!=marker:raise RuntimeError("guide pin verification failed")
    return check

async def apply(g,client,view,recognize):
    if g.id!=v2.TARGET or not g.me.guild_permissions.administrator:raise RuntimeError("Wrong guild or privilege")
    roles=await g.fetch_roles()
    staff=next(r for r in roles if r.name=="Staff")
    accepted=next(r for r in roles if r.name=="Rules Accepted")
    archive_acl={g.default_role:discord.PermissionOverwrite(view_channel=False),
        staff:discord.PermissionOverwrite(view_channel=True,read_message_history=True,send_messages=True,send_messages_in_threads=True,manage_threads=True)}
    channels=await g.fetch_channels()
    categories=[c for c in channels if isinstance(c,discord.CategoryChannel)]
    archives=[c for c in categories if c.name==ARCHIVE]
    if len(archives)>1:raise RuntimeError("duplicate archive category")
    old_expected={v2.forum_style(n) for plans in PLAN.values() for n in plans}
    active_cats={c.id for c in categories if c.name in {v2.category_style(v2.CATS[i][0]) for i in PLAN}}
    if not any(isinstance(c,discord.ForumChannel) and c.category_id in active_cats and c.name in old_expected for c in channels):
        print("SCENE LAYOUT COMPLETE already migrated; no archive recreated",flush=True)
        return
    archive=archives[0] if archives else await g.create_category(name=ARCHIVE,overwrites=archive_acl,reason=REASON)
    if archive.permissions_for(g.default_role).view_channel or archive.permissions_for(accepted).view_channel:raise RuntimeError("archive category not private")
    counts={"converted":0,"already_text":0,"preserved":0,"failed":0}
    for cat_index,plans in PLAN.items():
        cat=next(c for c in categories if c.name==v2.category_style(v2.CATS[cat_index][0]))
        for name,description in plans.items():
            try:
                current=await g.fetch_channels()
                old=[c for c in current if isinstance(c,discord.ForumChannel) and c.category_id==cat.id and c.name==v2.forum_style(name)]
                target=[c for c in current if isinstance(c,discord.TextChannel) and c.category_id==cat.id and canonical(c.name)==name]
                if len(old)>1 or len(target)>1:raise RuntimeError("duplicate source or target channel")
                if not old:
                    if target:
                        counts["already_text"]+=1
                        print("SCENE TEXT VERIFIED existing",name,target[0].id,flush=True)
                    else:
                        counts["preserved"]+=1
                        print("SCENE PRESERVED missing known source",name,flush=True)
                    continue
                f=old[0]
                records=await source_messages(g,client,f)
                if records is None:
                    counts["preserved"]+=1
                    print("SCENE PRESERVED participant writing or attachment",name,f.id,flush=True)
                    continue
                topic=description+" | "+MARK+f" / original {f.id}"
                if target:
                    dest=target[0]
                    if dest.topic!=topic:raise RuntimeError("existing target not created by migration")
                else:
                    dest=await g.create_text_channel(name=styled(name),category=cat,topic=topic,overwrites=f.overwrites,nsfw=f.nsfw,slowmode_delay=f.slowmode_delay,reason=REASON)
                dest=await client.fetch_channel(dest.id)
                if dest.category_id!=cat.id or acl(dest)!=acl(f) or dest.nsfw!=f.nsfw:
                    raise RuntimeError("new channel access fingerprint differs")
                for role in roles:
                    prior=f.permissions_for(role);after=dest.permissions_for(role)
                    if (prior.view_channel,prior.send_messages,prior.send_messages_in_threads)!=(after.view_channel,after.send_messages,after.send_messages_in_threads):
                        raise RuntimeError("role visibility or message access differs")
                rows=[]
                for record in records:
                    copy=await copy_reference(dest,record,client,view,recognize)
                    # One link per original reference entry, including multi-message posts.
                    if not rows or rows[-1][0]!=record[0]:rows.append((record[0],copy))
                await guide(dest,client,description,rows)
                # Recheck source just before retirement. User activity never gets hidden.
                fresh=await source_messages(g,client,f)
                if fresh is None or [m.id for _,m in fresh]!=[m.id for _,m in records]:
                    counts["preserved"]+=1
                    print("SCENE PRESERVED source changed during copy",name,f.id,flush=True)
                    continue
                await f.edit(category=archive,overwrites=archive_acl,sync_permissions=False,reason=REASON)
                check=await client.fetch_channel(f.id)
                if check.category_id!=archive.id or check.permissions_for(g.default_role).view_channel or check.permissions_for(accepted).view_channel:
                    raise RuntimeError("original archive verification failed")
                counts["converted"]+=1
                print("SCENE TEXT VERIFIED converted",name,dest.id,"references",len(records),"archived",f.id,"nsfw",dest.nsfw,flush=True)
            except (discord.HTTPException,RuntimeError,ValueError) as e:
                counts["failed"]+=1
                print("SCENE FAILED",name,type(e).__name__,str(e),flush=True)
    # Unclutter staff chambers by moving the four already-private retired library forums.
    # They keep their exact access fingerprints and are not deleted.
    staff_cat=next(c for c in categories if c.name==v2.category_style(v2.CATS[11][0]))
    library_old={1583187142534766735,1583187126143680654,1583187110268248307,1583187100298248313}
    for c in await g.fetch_channels():
        if c.id not in library_old or c.category_id!=staff_cat.id or not isinstance(c,discord.ForumChannel):continue
        if c.permissions_for(g.default_role).view_channel or c.permissions_for(accepted).view_channel:continue
        before=acl(c)
        await c.edit(category=archive,sync_permissions=False,reason=REASON)
        check=await client.fetch_channel(c.id)
        if check.category_id!=archive.id or acl(check)!=before:raise RuntimeError("legacy library archive access changed")
        print("SCENE LIBRARY BACKUP MOVED",c.id,flush=True)
    print("SCENE LAYOUT COMPLETE",counts,"archive",archive.id,flush=True)

async def stylize(g,client):
    """Restore small-cap lettering on the 14 converted channels, in place."""
    channels=await g.fetch_channels()
    allowed={v2.category_style(v2.CATS[i][0]):set(plans) for i,plans in PLAN.items()}
    catnames={c.id:c.name for c in channels if isinstance(c,discord.CategoryChannel)}
    count=0
    for c in channels:
        if not isinstance(c,discord.TextChannel) or MARK not in (c.topic or ""):continue
        name=canonical(c.name)
        if name not in allowed.get(catnames.get(c.category_id),set()):continue
        before=(acl(c),c.category_id,c.nsfw)
        wanted=styled(name)
        if c.name!=wanted:
            await c.edit(name=wanted,reason="Restore Noctavia decorative lettering")
        check=await client.fetch_channel(c.id)
        if check.name!=wanted or (acl(check),check.category_id,check.nsfw)!=before:raise RuntimeError("stylized channel verification failed "+name)
        async for m in check.history(limit=None):
            if m.author.id==client.user.id and len(m.embeds)==1 and m.embeds[0].footer.text==MARK+" / guide":
                e=discord.Embed.from_dict(m.embeds[0].to_dict())
                e.title="♛  "+v2.gothic(name.replace("-"," ").title())
                if e.title!=m.embeds[0].title:await m.edit(embed=e,allowed_mentions=MENTIONS)
                break
        print("SCENE STYLE VERIFIED",name,c.id,check.name,flush=True)
        count+=1
    print("SCENE STYLE COMPLETE",count,flush=True)
