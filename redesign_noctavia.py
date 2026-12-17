"""Noctavia v2: additive forum migration, scoped to the existing Noctavia guild."""
import asyncio
import json
import os
from pathlib import Path
import discord

DATA=json.loads(Path(__file__).with_name("noctavia.json").read_text(encoding="utf-8"))
TARGET=1581471008999608504
REASON="Noctavia v2 aesthetic migration (no deletions)"
MARK="Noctavia v2"
GOLD=0xC7A66C
BURGUNDY=0x722638
AMETHYST=0x625078
SAGE=0x87938A
CATS=[
("Ⅰ ── THE GATES",[
 ("library", "visitor-information", ["questions-and-help"],"Questions and guidance",GOLD,False),
]),
("Ⅱ ── THE ROYAL LIBRARY",[
 ("forum","history-and-geography",["kingdom-overview","ancient-history","geography","foreign-relations"],"Chronicles & territories",GOLD,True),
 ("forum","religion-and-culture",["old-gods","sacred-doctrine","high-sanctum","marriage-and-betrothal","society-and-everyday-life"],"Faith, society & sacred unions",BURGUNDY,True),
 ("forum","laws-and-governance",["government-and-law"],"The law of Noctavia",GOLD,True),
 ("forum","species-and-magic",["magic-and-limitations","species-guide"],"The supernatural",AMETHYST,True),
]),
("Ⅲ ── THE WRITERS’ PARLOUR",[
 ("forum","character-dossiers",["character-template","approved-characters"],"Character records & template",GOLD,False),
 ("forum","character-applications",["character-submissions"],"Character submissions",GOLD,False),
 ("forum","plotting-and-connections",["plotting-and-partners"],"Plotting, partnerships & relationships",BURGUNDY,False),
 ("forum","worldbuilding",["worldbuilding-proposals","continuity-questions"],"Lore proposals & continuity",SAGE,False),
]),
("Ⅳ ── THE CROWNLANDS",[
 ("forum","the-capital",["capital-streets","grand-cathedral","grand-market","opera-house","public-gardens","inn-and-tavern","residential-district"],"Scenes in the royal capital",GOLD,False),
]),
("Ⅴ ── THE OUTLYING LANDS",[
 ("forum","the-everveil",["the-everveil"],"Scenes in the ancient woodland",SAGE,False),
 ("forum","the-lowlands",["valemere-lowlands"],"Scenes in the vineyards and estates",SAGE,False),
 ("forum","the-mountains",["vesperian-mountains"],"Scenes in the northern mountains",AMETHYST,False),
 ("forum","the-coast",["mourning-coast"],"Scenes along the coast",AMETHYST,False),
 ("forum","lake-asterelle",["lake-asterelle"],"Scenes on the shores of Asterelle",AMETHYST,False),
 ("forum","the-borderlands",["borderlands"],"Scenes at the kingdom's edges",SAGE,False),
]),
("Ⅵ ── THE SACRED CROWN",[
 ("forum","royal-court",["throne-room","royal-ballroom"],"Courtly scenes and occasions",GOLD,False),
 ("forum","royal-council",["council-chamber","royal-correspondence"],"Private royal governance",GOLD,False),
 ("forum","private-residences",["royal-residences"],"Royal family only",BURGUNDY,False),
 ("forum","diplomacy",["diplomatic-chambers"],"Royal diplomacy",GOLD,False),
]),
("Ⅶ ── THE HIGH SANCTUM",[
 ("forum","cathedral-and-temples",["sanctum-halls","sacred-archives"],"Clerical scenes and records",GOLD,False),
 ("forum","sacred-unions",["marriage-register"],"Sacred unions and registries",BURGUNDY,False),
 ("forum","clerical-affairs",["clerical-council","confessional-requests"],"Clerical affairs; do not post personal confidential information",GOLD,False),
 ("forum","the-inquisition",["inquisitorial-chambers"],"Inquisitors only",BURGUNDY,False),
]),
("Ⅷ ── THE ROYAL GUARD",[
 ("forum","guard-and-command",["guard-barracks","training-yard","military-council","investigations"],"Military scenes and records",AMETHYST,False),
]),
("Ⅸ ── THE ANCIENT HOUSES",[
 ("forum","noble-assembly",["hall-of-houses","noble-assembly"],"The houses and their assembly",GOLD,False),
 *[("forum",n,[n],"Private ancestral estate",BURGUNDY,False) for n in ["house-of-the-veil","house-of-the-chalice","house-of-the-thorn","house-of-the-gilded-rose","house-of-the-obsidian-quill","house-of-the-ivory-moon"]],
]),
("Ⅹ ── BEHIND THE VEIL",[
 ("forum","velvet-salons",["the-veiled-society","velvet-salons","midnight-masquerades"],"Invitation-only salons and masquerades",BURGUNDY,False),
 ("forum","the-whisper-market",["whisper-markets","unconsecrated"],"Secrets and dissent",AMETHYST,False),
 ("forum","sanguine-houses",["sanguine-houses"],"Age-restricted fictional roleplay",BURGUNDY,False),
]),
("Ⅺ ── THE LOREKEEPERS",[
 ("forum","canon-ledger",["canon-ledger","approved-events","house-records","treaties-and-continuity","pending-lore"],"Canon and continuity records",SAGE,False),
]),
("Ⅻ ── STAFF CHAMBERS",[
 ("forum","staff-records",["applications-review","reports-and-moderation","permissions-audit","erriad-coordination"],"Staff-only records",BURGUNDY,False),
])
]
# Same-name forum replacements need a distinct name until original text is archived.
# A forum and a text channel may share names; use type and category to distinguish.
KEEP={"welcome","rules-and-consent","announcements","introductions","out-of-character","role-requests","staff-discussion"}
TITLE={"kingdom-overview":"The Kingdom of Noctavia","ancient-history":"The History of Noctavia","old-gods":"The Eight Divine Authorities","sacred-doctrine":"The Doctrine of Sacred Order","high-sanctum":"The High Sanctum","marriage-and-betrothal":"Marriage & Sacred Union","magic-and-limitations":"Magic & Its Limitations","the-veiled-society":"The Veiled Society"}
def title(s): return TITLE.get(s,s.replace("-"," ").title())
SMALL=str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ","ᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘQʀꜱᴛᴜᴠᴡxʏᴢ")
def small(s): return s.upper().translate(SMALL)
def gothic(s):
    special={"C":"ℭ","H":"ℌ","I":"ℑ","R":"ℜ","Z":"ℨ"}
    return "".join(special.get(ch,chr(0x1D504+ord(ch)-65)) if "A"<=ch<="Z" else chr(0x1D51E+ord(ch)-97) if "a"<=ch<="z" else ch for ch in s)
def category_style(s):
    number,label=s.split(" ── ",1)
    return number+" ── 〘 "+small(label)+" 〙"
def forum_style(s): return "✦・"+s
def post_style(s): return "❦ "+title(s)

def access(cat,spec): return spec.get("access",cat["access"])
def split_text(body,limit=3500):
    parts=[]
    while len(body)>limit:
        i=body.rfind("\n",0,limit)
        if i<=0:i=limit
        parts.append(body[:i]);body=body[i:].lstrip("\n")
    if body:parts.append(body)
    return parts
def validate():
    assert len(CATS)==len(DATA["categories"])
    seen=set()
    for old,(new,groups) in zip(DATA["categories"],CATS):
        specs={s["name"]:s for s in old["channels"]}
        for _,name,sources,_,_,ro in groups:
            assert all(x in specs for x in sources),(name,sources)
            assert len({(tuple(sorted(access(old,specs[x]) or [])), access(old,specs[x]) is None,specs[x].get("age_restricted",False)) for x in sources})==1,(name,"permission mismatch")
            assert not (seen & set(sources)),name
            seen.update(sources)
    assert seen|KEEP=={s["name"] for c in DATA["categories"] for s in c["channels"]}
    print("Validated v2:",len(seen),"source channels consolidated;","new forums:",sum(len(g) for _,g in CATS),flush=True)

def embed(name,body,color):
    e=discord.Embed(title="♛  "+gothic(title(name)),description="────────── 𓏲ּ𝄢 ──────────\n\n"+body+"\n\n────────── 𓏲ּ𝄢 ──────────",color=color)
    e.set_footer(text="NOCTAVIA  •  In Tenebris, Aeternitas  |  "+MARK+" / "+name)
    return e

async def migrate(guild,client):
    if guild.id!=TARGET or str(os.getenv("NOCTAVIA_GUILD_ID"))!=str(TARGET):raise RuntimeError("Wrong guild")
    if not guild.me or not guild.me.guild_permissions.administrator:raise RuntimeError("Installer needs its temporary Administrator permission.")
    roles={}
    for n in DATA["roles"]:
        matches=[r for r in guild.roles if r.name==n]
        if len(matches)!=1:raise RuntimeError("Missing or ambiguous role "+n)
        roles[n]=matches[0]
    originals={}
    for c in DATA["categories"]:
        for s in c["channels"]:
            matches=[x for x in guild.text_channels if x.name==s["name"]]
            if len(matches)!=1:raise RuntimeError("Missing or ambiguous original channel "+s["name"])
            originals[s["name"]]=matches[0]
    # Community is required for forums; never turn on discovery.
    if "COMMUNITY" not in guild.features:
        level=guild.verification_level
        if level.value<discord.VerificationLevel.low.value:level=discord.VerificationLevel.low
        await guild.edit(community=True,rules_channel=originals["rules-and-consent"],public_updates_channel=originals["staff-discussion"],verification_level=level,explicit_content_filter=discord.ContentFilter.all_members,reason=REASON)
        print("Community enabled; verified email minimum, all-member media filter; no discovery requested",flush=True)
    def overwrites(allow,ro=False):
        common=discord.PermissionOverwrite(view_channel=True,read_message_history=True,send_messages=not ro,send_messages_in_threads=not ro)
        out={guild.default_role:common if allow is None else discord.PermissionOverwrite(view_channel=False)}
        if allow is not None:
            out.update({roles[n]:common for n in allow})
        out[roles["Staff"]]=discord.PermissionOverwrite(view_channel=True,read_message_history=True,send_messages=True,send_messages_in_threads=True,manage_threads=True)
        out[guild.me]=discord.PermissionOverwrite(view_channel=True,read_message_history=True,send_messages=True,send_messages_in_threads=True,manage_threads=True)
        return out
    # Do not move a source if its live permissions were customized.
    def original_expected(allow,ro):
        common=discord.PermissionOverwrite(view_channel=True,read_message_history=True,send_messages=not ro)
        if ro:
            common.create_public_threads=False;common.create_private_threads=False;common.send_messages_in_threads=False
        out={guild.default_role:common if allow is None else discord.PermissionOverwrite(view_channel=False)}
        if allow is not None:out.update({roles[n]:common for n in allow})
        out[roles["Staff"]]=discord.PermissionOverwrite(view_channel=True,send_messages=True,read_message_history=True,create_public_threads=True,create_private_threads=True,send_messages_in_threads=True)
        out[guild.me]=discord.PermissionOverwrite(view_channel=True,send_messages=True,read_message_history=True)
        return out
    def eq(a,b):return {x.id:v.pair() for x,v in a.items()}=={x.id:v.pair() for x,v in b.items()}
    categories=[]
    for old,(new,groups) in zip(DATA["categories"],CATS):
        matches=[c for c in guild.categories if c.name in (old["name"],new,category_style(new))]
        if len(matches)!=1:raise RuntimeError("Missing or ambiguous category "+old["name"])
        categories.append(matches[0])
    # Preserve any source whose permissions no longer match the original blueprint.
    mismatched=set()
    for old in DATA["categories"]:
        for s in old["channels"]:
            ch=originals[s["name"]]
            if ch.category and ch.category.name.startswith("ARCHIVE ── "):continue
            if not eq(ch.overwrites,original_expected(access(old,s),s.get("read_only",False))) or ch.is_nsfw()!=s.get("age_restricted",False):
                mismatched.add(ch.name)
                print("Preserving customized original:",ch.name,flush=True)
    migrated=[]
    for old,(new,groups),cat in zip(DATA["categories"],CATS,categories):
        specs={s["name"]:s for s in old["channels"]}
        for _,name,sources,guide,color,ro in groups:
            if mismatched.intersection(sources):
                print("Skipped forum to preserve original access:",name,flush=True)
                continue
            name=forum_style(name)
            allow=access(old,specs[sources[0]])
            nsfw=specs[sources[0]].get("age_restricted",False)
            expected=overwrites(allow,ro)
            topic=f"{MARK} • {guide}. "+("Reference posts; staff maintain canon." if ro else "Create one post per scene or subject; choose a location or topic tag.")
            tags=[discord.ForumTag(name=title(x)[:20]) for x in sources]
            existing=[c for c in cat.channels if isinstance(c,discord.ForumChannel) and c.name==name]
            if existing:
                if len(existing)!=1 or existing[0].topic!=topic or not eq(existing[0].overwrites,expected) or existing[0].nsfw!=nsfw:
                    raise RuntimeError("Unexpected forum already exists: "+name)
                forum=existing[0]
            else:
                forum=await guild.create_forum(name,category=cat,topic=topic,overwrites=expected,nsfw=nsfw,available_tags=tags,default_layout=discord.ForumLayoutType.list_view,reason=REASON)
                print("Created forum:",name,flush=True)
            # Existing public and archived posts, to make interrupted runs safe.
            posts={t.name:t for t in forum.threads}
            async for t in forum.archived_threads(limit=None):posts[t.name]=t
            for src in sources:
                # Read-only lore remains an immutable reference; interactive locations get a starter guide.
                if src in DATA["lore"]:
                    body=DATA["lore"][src]
                else:
                    body=f"**{title(src)}**\n\n{guide}.\n\nThis is a location or subject reference. Create a separate forum post for your scene, use the matching tag, and include participants, time and any consent requirements. Details not yet approved are provisional."
                if not ro and src in DATA["lore"]:
                    body+="\n\nUse a separate post for discussion or roleplay."
                post_title=post_style(src)[:100]
                if post_title in posts:
                    thread=posts[post_title]
                    msg=await thread.fetch_message(thread.id)
                    if msg.author.id!=client.user.id or not any(MARK+" / "+src in (e.footer.text or "") for e in msg.embeds):
                        raise RuntimeError("Existing post conflicts with reference "+post_title)
                else:
                    tag=next((t for t in forum.available_tags if t.name==title(src)[:20]),None)
                    result=await forum.create_thread(name=post_title,embeds=[embed(src,p,color) for p in split_text(body)][:10],applied_tags=[tag] if tag else [],allowed_mentions=discord.AllowedMentions.none(),reason=REASON)
                    thread=result.thread
                    print("Seeded forum reference:",name,"/",src,flush=True)
                if not thread.locked:
                    await thread.edit(locked=True,reason=REASON)
                migrated.append(src)
        if cat.name!=category_style(new):await cat.edit(name=category_style(new),reason=REASON)
    # Keep text channels that are naturally chat or announcement channels.
    # Style the existing bot's seed messages rather than add duplicate lore.
    for src in ("welcome","rules-and-consent","announcements"):
        ch=originals[src]
        async for m in ch.history(limit=1000):
            if m.author.id==client.user.id and f"Noctavia setup • {src} •" in m.content:
                body=m.content.rsplit("\n\n-# Noctavia setup",1)[0]
                await m.edit(content=None,embed=embed(src,body,GOLD if src!="rules-and-consent" else BURGUNDY),allowed_mentions=discord.AllowedMentions.none())
        print("Styled text channel:",src,flush=True)
    active=await guild.active_threads()
    active_parents={t.parent_id for t in active}
    protected={getattr(guild,"rules_channel_id",None),getattr(guild,"public_updates_channel_id",None),getattr(guild,"system_channel_id",None),originals["rules-and-consent"].id,originals["staff-discussion"].id}
    archive_ow=overwrites(["Staff"])
    archive_categories=[]
    for index in (1,2):
        n=f"ARCHIVE ── ORIGINAL {index:02}"
        matches=[c for c in guild.categories if c.name==n]
        if matches:
            if len(matches)!=1 or not eq(matches[0].overwrites,archive_ow):raise RuntimeError("Archive permission conflict")
            archive_categories.append(matches[0])
        else:
            archive_categories.append(await guild.create_category(n,overwrites=archive_ow,reason=REASON))
    counts=[len(c.channels) for c in archive_categories]
    archived=0
    preserved=[]
    for src in migrated:
        ch=originals[src]
        if ch.category_id in {c.id for c in archive_categories}:continue
        if ch.id in protected or ch.id in active_parents:
            preserved.append(src);continue
        # Preserve channels containing member messages, attachments, or any thread.
        human=False
        async for m in ch.history(limit=None):
            if m.author.id!=client.user.id or m.attachments or f"Noctavia setup • {src} •" not in m.content:
                human=True;break
        if not human:
            try:
                for private in (False,True):
                    async for t in ch.archived_threads(limit=1,private=private):
                        human=True;break
                    if human:break
            except discord.HTTPException:
                human=True
        if human:
            preserved.append(src);continue
        idx=0 if counts[0]<48 else 1
        if counts[idx]>=48:raise RuntimeError("Archive full")
        await ch.edit(category=archive_categories[idx],sync_permissions=True,reason=REASON)
        counts[idx]+=1;archived+=1
        print("Archived original:",src,flush=True)
    print("NOCTAVIA V2 COMPLETE | archived:",archived,"| originals retained:",preserved,"| no channels or messages deleted",flush=True)

async def run():
    validate()
    if os.getenv("NOCTAVIA_GUILD_ID")!=str(TARGET):raise RuntimeError("Target guild ID does not match Noctavia")
    token=os.environ["DISCORD_BOT_TOKEN"]
    client=discord.Client(intents=discord.Intents.default(),allowed_mentions=discord.AllowedMentions.none())
    started=False
    failure=None
    @client.event
    async def on_ready():
        nonlocal started,failure
        if started:return
        started=True
        try:
            guild=client.get_guild(TARGET)
            if guild is None:raise RuntimeError("Bot not in Noctavia")
            await migrate(guild,client)
        except Exception as e:
            failure=e
        finally:await client.close()
    async with client:await client.start(token)
    if failure:raise failure

if __name__=="__main__":
    import sys
    if "--apply" in sys.argv:asyncio.run(run())
    else:validate()
