"""Approved Noctavian nomenclature, migrated in place. Stable Discord IDs and ACLs."""
import discord
import redesign_noctavia as v2
import polish_lore

REASON="Owner-approved Noctavian linguistic revision"
MENTIONS=discord.AllowedMentions.none()
NAMES={
    "Vesperian Mountains":"Dravennic Range",
    "The Everveil":"The Forest of Ostrahn",
    "Valemere Lowlands":"Vauclaire Basin",
    "Lake Asterelle":"Lake Orsanne",
    "Mourning Coast":"Coast of Merault",
    "River Sere":"Veyrac",
    "Whispering Spires":"Cathedral of Saint Ordel",
    "House of the Veil":"House D'Auvren",
    "House of the Chalice":"House Vardonne",
    "House of the Thorn":"House Draust",
    "House of the Gilded Rose":"House Bellecour",
    "House of the Obsidian Quill":"House Mornavec",
    "House of the Ivory Moon":"House Ordelain"
}
REGIONS={
    "the-everveil":("forest-of-ostrahn","the-everveil","The Forest of Ostrahn"),
    "the-lowlands":("vauclaire-basin","valemere-lowlands","Vauclaire Basin"),
    "lake-asterelle":("lake-orsanne","lake-asterelle","Lake Orsanne"),
    "the-mountains":("dravennic-range","vesperian-mountains","Dravennic Range"),
    "the-coast":("coast-of-merault","mourning-coast","Coast of Merault")
}
HOUSES={
    "house-of-the-veil":"house-dauvren",
    "house-of-the-chalice":"house-vardonne",
    "house-of-the-thorn":"house-draust",
    "house-of-the-gilded-rose":"house-bellecour",
    "house-of-the-obsidian-quill":"house-mornavec",
    "house-of-the-ivory-moon":"house-ordelain"
}
CHANNELS={**{k:v[0] for k,v in REGIONS.items()},**HOUSES}
# Apply only explicit approved names; the unrelated secret society called the Veil
# and Erriad's names are deliberately untouched.
def replace_names(s):
    if s is None:return None
    for old,new in NAMES.items():
        s=s.replace(old,new)
    return s

def fp(ch):
    return (getattr(ch,"category_id",None),getattr(ch,"nsfw",False),
            tuple(sorted((x.id,o.pair()[0].value,o.pair()[1].value) for x,o in ch.overwrites.items())))
def rfp(r):
    return (r.permissions.value,r.colour.value,r.hoist,r.mentionable,r.managed)
def unique(old,new,items):
    matches=[x for x in items if x.name in (old,new)]
    if len(matches)!=1:raise RuntimeError("Expected exactly one object for "+old+" / "+new)
    return matches[0]

async def apply(g,client,lore_view):
    if g.id!=v2.TARGET or not g.me.guild_permissions.administrator:raise RuntimeError("Wrong guild or missing administrator")
    original=await g.fetch_channels()
    roles=await g.fetch_roles()
    oldfp={c.id:fp(c) for c in original}
    oldroles={r.id:rfp(r) for r in roles}
    catnames={i:v2.category_style(v2.CATS[i][0]) for i in (4,8)}
    cats={i:unique(n,n,[c for c in original if isinstance(c,discord.CategoryChannel)]) for i,n in catnames.items()}
    role_plan=[(unique(old,new,roles),new) for old,new in NAMES.items() if old.startswith("House of the ")]
    region_plan=[]
    for old,(new,src,title) in REGIONS.items():
        f=unique(v2.forum_style(old),v2.forum_style(new),[c for c in original if isinstance(c,discord.ForumChannel) and c.category_id==cats[4].id])
        region_plan.append((f,old,new,src,title))
    house_plan=[(unique("✧・"+old,"✧・"+new,[c for c in original if isinstance(c,discord.TextChannel) and c.category_id==cats[8].id]),new) for old,new in HOUSES.items()]
    counts={"roles":0,"channels":0,"tags":0,"reference_posts":0,"lore_pages":0,"preserved":0,"failed":0}
    for r,name in role_plan:
        if r.name!=name:
            await r.edit(name=name,reason=REASON);counts["roles"]+=1
            print("NAMING ROLE",name,r.id,flush=True)
    for ch,name in house_plan:
        dest="✧・"+name
        if ch.name!=dest:
            await ch.edit(name=dest,reason=REASON);counts["channels"]+=1
            print("NAMING CHANNEL",dest,ch.id,flush=True)
    for f,old,new,src,title in region_plan:
        dest=v2.forum_style(new)
        oldtag=v2.title(src)[:20]
        newtag=title[:20]
        tags=f.available_tags
        tagged=False
        for tag in tags:
            if tag.name==oldtag:
                tag.name=newtag;tagged=True
        kwargs={}
        if f.name!=dest:kwargs["name"]=dest
        if tagged:kwargs["available_tags"]=tags
        if f.topic and replace_names(f.topic)!=f.topic:kwargs["topic"]=replace_names(f.topic)
        if kwargs:
            await f.edit(**kwargs,reason=REASON)
            if "name" in kwargs:counts["channels"]+=1
            if tagged:counts["tags"]+=1
        names={v2.post_style(src)[:100],"❦ "+title}
        threads={t.id:t for t in f.threads if t.name in names}
        async for t in f.archived_threads(limit=None):
            if t.name in names:threads[t.id]=t
        if len(threads)!=1:
            counts["failed"]+=1;print("NAMING REFERENCE NOT UNIQUE",src,flush=True);continue
        t=next(iter(threads.values()))
        try:
            m=await t.fetch_message(t.id)
            if not polish_lore.candidate(m,client,src):
                counts["preserved"]+=1;continue
            e=discord.Embed.from_dict(m.embeds[0].to_dict())
            # Match the specific source, including legacy title capitalization.
            old_title=v2.title(src)
            e.title="♛  "+v2.gothic(title) if e.title=="♛  "+v2.gothic(old_title) else e.title
            e.description=replace_names(e.description).replace(old_title,title)
            if t.archived:
                counts["preserved"]+=1;print("NAMING ARCHIVED REFERENCE PRESERVED",src,flush=True);continue
            if e.to_dict()!=m.embeds[0].to_dict():
                await m.edit(embed=e,allowed_mentions=MENTIONS);counts["reference_posts"]+=1
            if t.name!="❦ "+title:
                await t.edit(name="❦ "+title,reason=REASON)
            check=await t.fetch_message(m.id)
            if check.embeds[0].description!=e.description or check.embeds[0].title!=e.title:raise RuntimeError("Reference verification failed")
            print("NAMING REGION VERIFIED",title,f.id,t.id,flush=True)
        except (discord.HTTPException,RuntimeError,ValueError) as exc:
            counts["failed"]+=1;print("NAMING REGION FAILED",src,type(exc).__name__,str(exc),flush=True)
    # These IDs identify the bot-authored reference posts verified in the last
    # deployment. Edit only exact approved name occurrences; retain all other prose.
    refs={
      "kingdom-overview":(1583187101896417523,1583187101896417523),
      "ancient-history":(1583187104819708036,1583187104819708036),
      "geography":(1583187106593898620,1583187106593898620),
      "foreign-relations":(1583187108124823726,1583187108124823726),
      "old-gods":(1583187111727595562,1583187111727595562),
      "sacred-doctrine":(1583187113598394602,1583187113598394602),
      "high-sanctum":(1583187118686208111,1583187118686208111),
      "marriage-and-betrothal":(1583187120325918841,1583187120325918841),
      "society-and-everyday-life":(1583187123912183850,1583187123912183850),
      "government-and-law":(1583187139531903058,1583187139531903058),
      "magic-and-limitations":(1583187144699285617,1583187144699285617),
      "species-guide":(1583187149442908422,1583187149442908422),
      "character-template":(1583187153440215205,1583187153440215205),
      "hall-of-houses":(1583188360451727411,1583188360451727411),
      "the-veiled-society":(1583188397562921031,1583188397562921031),
      "permissions-audit":(1583188428411900036,1583188428411900036),
      "pending-lore":(1583184323954344027,1583184371614224417),
      "announcements":(1583184194182586469,1583184337220796467)
    }
    for src,(cid,mid) in refs.items():
        try:
            ch=await client.fetch_channel(cid)
            if ch.guild.id!=g.id:raise RuntimeError("Wrong scope")
            m=await ch.fetch_message(mid)
            if not polish_lore.candidate(m,client,src):
                counts["preserved"]+=1;continue
            e=discord.Embed.from_dict(m.embeds[0].to_dict())
            e.description=replace_names(e.description)
            if e.description==m.embeds[0].description:continue
            if isinstance(ch,discord.Thread) and ch.archived:
                counts["preserved"]+=1;continue
            await m.edit(embed=e,view=lore_view,allowed_mentions=MENTIONS)
            check=await ch.fetch_message(mid)
            if check.embeds[0].description!=e.description:raise RuntimeError("Lore verification failed")
            counts["lore_pages"]+=1;print("NAMING LORE VERIFIED",src,cid,mid,flush=True)
        except (discord.HTTPException,RuntimeError,ValueError) as exc:
            counts["failed"]+=1;print("NAMING LORE FAILED",src,type(exc).__name__,flush=True)
    current=await g.fetch_channels()
    current_roles=await g.fetch_roles()
    if any(c.id in oldfp and fp(c)!=oldfp[c.id] for c in current):raise RuntimeError("Channel permission/category fingerprint changed")
    if any(r.id in oldroles and rfp(r)!=oldroles[r.id] for r in current_roles):raise RuntimeError("Role permissions or styling changed")
    for r,name in role_plan:
        if not any(x.id==r.id and x.name==name for x in current_roles):raise RuntimeError("Role name verification failed")
    for c,name in house_plan:
        if not any(x.id==c.id and x.name=="✧・"+name for x in current):raise RuntimeError("House channel verification failed")
    for f,old,new,src,title in region_plan:
        if not any(x.id==f.id and x.name==v2.forum_style(new) for x in current):raise RuntimeError("Region channel verification failed")
    print("NAMING AUDIT COMPLETE",counts,"permissions and IDs preserved",flush=True)
