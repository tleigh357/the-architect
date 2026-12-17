"""Single Noctavian library forum. Publish quick references and separate draft texts.
No token, manuscript, player message, or private appendix is included in source.
"""
import base64
import gzip
import hashlib
import io
import os
import discord
import redesign_noctavia as v2
import scene_channels

MARK = "NOCTAVIA • Library guide v1 / "
FILE_MARK = "NOCTAVIA • Library manuscript v1 / "
NAV_MARK = "NOCTAVIA • Library navigation v1"
REASON = "Consolidate Noctavia's reference library without deleting prior records"
NAME = scene_channels.styled("royal-library",prefix="✦・")
def is_name(name):return scene_channels.canonical(name)=="royal-library"
REVIEW_ID = 1583184323954344027
MENTIONS = discord.AllowedMentions.none()
PUBLIC_SOURCE = "https://type.ai/published/noTPAZGFJr"
VOLUMES = {
"I": ("History", "Annales Regni Noctaviana", """Noctavia is an ancient, independent kingdom of many peoples. Its long-lived vampiric aristocracy shares government with the Sacred Crown, the High Sanctum and the Ancient Houses.

• **Origins:** the ancestral concord joined landholders and their communities in reciprocal obligations of protection and service.
• **Major turning points:** the Baronial Tumults, the Charter of Threefold Fealty, the religious crisis and the succession crisis are the framework of Noctavian historical tradition.
• **Relationship with Erriad:** the two kingdoms share the Eight Old Gods, but their histories and religious institutions diverged. Erriad is ruled by King Malrec Nyscoria.
• **Continuity:** precise dates, foreign treaties, borders and Erriad's disputed queen remain unsettled. Noctavian history does not determine Erriad's canon.

Use this volume for historical inspiration; current titles, laws and powers are governed by the approved registers.""", ("IV","II","V"), ("questions-and-help","worldbuilding")),
"II": ("Religion", "Codex Sacrorum", """The High Sanctum preserves the faith of the Eight Old Gods. Its Supreme Hierophant and Octagonal Synod oversee the Eight Divine Colleges.

• **Aeternus:** creation and order (Noctavian religious belief).
• **Helion:** the sun; **Asteria:** the moon and stars.
• **Silvanus:** the wilderness; **Neritha:** waters and seas; **Petraeus:** stone and mountains.
• **Vitaria:** life and healing; **Anubaris:** death and the passage.
• **Five virtues:** devotion, temperance, legacy, obedience and sacrifice.

Noctavia honors all eight, not an exclusive cult of darkness. Local rites, saints, ecclesiastical offices and calendar details beyond established canon require staff confirmation. Saint Ordel is a proposed mortal figure, not a ninth god.""", ("VI","VII","IV"), ("cathedral-and-temples","sacred-unions")),
"III": ("Bloodlines and Noble Houses", "Liber Sanguinis", """Royal dignity and ordinary nobility are distinct. Long-lived houses hold considerable influence, but they are bound by the Crown, the Sanctum and the law.

**The Sacred Twelve — exactly twelve playable royal seats**
• One King and one Queen; three Princesses and two Princes.
• One Queen Dowager; one Royal Duke and one Royal Duchess; one Royal Lord and one Royal Lady.
• A designated heir occupies one of the existing seats. Staff maintain the live registry; no extra royal claimants may be created.

**Ancient Houses**
D’Auvren · intelligence and foreign affairs
Vardonne · religion
Draust · defense
Bellecour · trade and arts
Mornavec · scholarship
Ordelain · medicine, diplomacy and ceremony

House histories, family trees, heraldry, landholdings and occupations in the manuscript remain proposals until approved. Characters cannot assign themselves another writer's relatives or titles without agreement.""", ("I","IV","VI"), ("royal-registry","character-applications","noble-assembly")),
"IV": ("Government and Law", "Lex Noctaviana · De Triplici Potestate", """The Three Estates share authority; no institution governs without constitutional constraints.

• **Sacred Crown:** high justice, diplomacy, defense and administration through its Chancellery, High Justiciar, Exchequer and High Marshalcy.
• **High Sanctum:** canon law, spiritual oversight and regulation of innate magic.
• **Ancient Houses:** hereditary estates, local courts, obligations to their people and representation in the Diet of Peers.
• **Rights:** noble titles cannot be confiscated arbitrarily; a formal trial and Sanctum concurrence are required. Local judgments can be appealed under the realm's established legal framework.

Detailed punishments, tax rates, inheritance rules and procedural thresholds in the manuscript are draft proposals. In-character authority never removes player agency or OOC consent.""", ("III","II","X"), ("royal-registry","rules-and-consent","worldbuilding")),
"V": ("Geography and Places", "Atlas Noctavianus", """Noctavia has ordinary day and night, fertile valleys, extensive woodlands, high mountains and coastal settlements.

• **Crownlands:** the seat of the Crown and its central institutions.
• **Dravennic Range:** mountain strongholds and mining country.
• **Forest of Ostrahn:** ancient woodland and rural frontier.
• **Vauclaire Basin:** agrarian communities and vineyards.
• **Lake Orsanne:** inland waters and contemplative traditions.
• **Coast of Merault:** maritime commerce and coastal life.
• **River Veyrac:** the approved river name; precise course remains under review.

Individual provincial boundaries, new settlements, routes and any shared Erriad border are not final. Use the location forums to start scenes without assuming unapproved geography.""", ("I","VI","IX"), ("the-capital","forest-of-ostrahn","vauclaire-basin","lake-orsanne","dravennic-range","coast-of-merault","the-borderlands")),
"VI": ("Daily Life and Culture", "Consuetudines et Vita Noctaviana", """Noctavia is a living society, not a land of perpetual darkness. Common work flourishes by daylight while many aristocratic and scholarly affairs take place after dusk.

• **Ordinary life:** farming, trade, craft guilds, education, medicine, civic justice and household service.
• **Lucernarium:** evening lamp-lighting marks the passage between the day's labors and evening observance.
• **Cultural institutions:** Grammar Chantries, Collegiate Lyceums and the Seven High Fellowships.
• **Ceremonies:** Solar and Midnight Nuptials; Nox Memoriae and Grand Mourning.

Rural tenants, townsfolk, nobles, clergy, merchants and travelers all have meaningful roles. Detailed social obligations and numerical levies are not settled by the manuscript. OOC consent always takes precedence.""", ("II","III","IX"), ("character-dossiers","plotting-and-connections","capital-streets","inn-and-tavern")),
"VII": ("Magic and Species", "Arcanum Noctis", """**Magic is innate, finite and subject to limitations.** Training refines an existing gift; it does not grant one to an ungifted person.

• Exertion costs energy; magic is not limitless. Species-specific limits still apply.
• Magical potions and enchantments require appropriate gifted practitioners.
• Healing cannot restore the dead.
• Necromancy is an innate discipline with limited contact with the departed or manipulation of remains. Noctavia regulates its use.
• True resurrection is extraordinary and requires staff approval; it is not an ordinary spell.

Exact vampire feeding, origins, lifespan, reproduction, vulnerabilities and transformation remain undecided in shared canon. The full species guide, compulsory testing ages, specific spell effects and penalties require further review.""", ("II","IV","III"), ("character-applications","worldbuilding","questions-and-help")),
"VIII": ("Underground Society", "Sub Velo", """Beneath public courtly life are private circles, clandestine trade, dissent and political intrigue.

• The **Veil** is a collective description, not a single controlling organization.
• Velvet Salons, Midnight Masquerades, Sanguine Houses, Whisper Markets and the Unconsecrated are established creative concepts.
• Secret connections, disputed loyalties and unofficial patronage provide opportunities for plots.

Knowledge of secret activities is not automatically available to characters. Membership, location access, secrets, criminal consequences and intimacy require appropriate approvals and consent. New factions or identities in the manuscript are proposals, not automatic character entitlements.""", ("III","IV","VI"), ("plotting-and-connections","worldbuilding","rules-and-consent")),
"IX": ("Commerce and Economy", "De Nummis et Mercatura Noctaviana", """Trade, agriculture, guild craftsmanship and extractive work sustain the realm.

• The Vauclaire Basin supports agriculture and viticulture; the Dravennic Range is associated with stone and metals; Ostrahn with woodland resources; Merault with maritime activity.
• The Seven High Fellowships cover stone and architecture, iron and steel, vine and grain, glass and alchemy, river and tide, thread and loom, and ink and seal.
• Guilds, chartered towns, estates and the Crown have distinct interests and responsibilities.

Currency denominations, exact taxes, prices, banking rules, tariffs, foreign trade agreements and industrial technology remain proposed details. Do not treat them as binding without approval.""", ("V","VI","IV"), ("capital-streets","inn-and-tavern","worldbuilding")),
"X": ("Military and Defense", "Ordo Militum", """The Crown's High Marshalcy oversees defense, royal garrisons and coordination of the noble levies.

• The frontier includes watch posts, garrisons and ranger-warden traditions.
• Noble retainers and common soldiers serve in a realm where armed authority is subject to law.
• Military service is open to many backgrounds; royal command is not automatically granted by birth.

No unapproved technology, military ranks, weapon standards or foreign rules of engagement are canon. Gunpowder and artillery references in the draft require explicit review. Combat outcomes, deaths and lasting injuries require player agreement and appropriate staff oversight.""", ("IV","V","III"), ("guard-barracks","military-council","character-applications")),
}

def plain(name):
    return scene_channels.canonical(name)
def url(g, channel):
    return f"https://discord.com/channels/{g.id}/{channel.id}"
def embed(key):
    if key=="INDEX":
        e=discord.Embed(title="The Royal Library of Noctavia", description="*In Tenebris, Aeternitas*\n\nBegin with the quick reference in any volume. Read the complete manuscript attached beneath it when you need more detail.\n\n**Canon:** the quick references reflect the established framework; new material in manuscript drafts is not automatically approved. Staff review controls are available on the reference posts.\n\nUse the links below to navigate without searching the whole server.",color=v2.GOLD)
    else:
        subject,title,summary,_,_=VOLUMES[key]
        e=discord.Embed(title=f"{key} · {subject}",description=f"*{title}*\n\n**Read this first**\n{summary}\n\n**Full manuscript**\nThe complete literary draft is attached in the next message. Its proposed details do not override approved canon or the live character registers.",color=v2.GOLD if key in ("I","III","IV","IX") else v2.BURGUNDY)
    e.set_footer(text=MARK+key)
    return e

def recognized(message,client):
    parent=getattr(message.channel,"parent",None)
    if not message.guild or message.guild.id!=v2.TARGET or message.author.id!=client.user.id or len(message.embeds)!=1 or not isinstance(parent,discord.ForumChannel) or not is_name(parent.name):
        return None
    footer=message.embeds[0].footer.text or ""
    key=footer.removeprefix(MARK)
    return footer if footer.startswith(MARK) and key in (*VOLUMES,"INDEX") and message.id==message.channel.id else None

def fingerprint(e):
    return (e.title,e.description,e.footer.text,e.colour.value,tuple((f.name,f.value,f.inline) for f in e.fields))
def payload(key):
    prefix=f"NOCTAVIA_LIBRARY_{key}_"
    count=int(os.getenv(prefix+"COUNT","0") or "0")
    if not count:return None
    return gzip.decompress(base64.b64decode("".join(os.environ[prefix+str(i)] for i in range(count)),validate=True))

async def threads(f):
    out={t.id:t for t in f.threads}
    async for t in f.archived_threads(limit=None):
        out[t.id]=t
    return list(out.values())

async def attachment(channel,client,key):
    filename="Noctavia-Staff-Development-Notes.txt" if key=="REVIEW" else f"Noctavia-Volume-{key}-Full-Manuscript.txt"
    found=[]
    async for m in channel.history(limit=None,oldest_first=True):
        if m.author.id==client.user.id and FILE_MARK+key+" / " in m.content:
            found.append(m)
    if len(found)>1:raise RuntimeError("duplicate manuscript marker "+key)
    data=payload(key)
    if found:
        m=found[0]
        if len(m.attachments)!=1 or m.attachments[0].filename!=filename or not m.attachments[0].size:
            raise RuntimeError("invalid existing attachment "+key)
        if data and (m.attachments[0].size!=len(data) or hashlib.sha256(data).hexdigest() not in m.content):
            raise RuntimeError("existing manuscript differs; staff review required "+key)
        print("LIBRARY FILE VERIFIED",key,channel.id,m.id,m.attachments[0].size,flush=True)
        return m
    if not data:raise RuntimeError("missing manuscript payload "+key)
    digest=hashlib.sha256(data).hexdigest()
    if isinstance(channel,discord.Thread) and channel.archived:
        await channel.edit(archived=False,reason=REASON)
    m=await channel.send(content=("**Private development notes — review before approval.**" if key=="REVIEW" else "**Full literary manuscript** · development draft, not ratified canon.")+f"\n-# {FILE_MARK}{key} / {digest}",file=discord.File(io.BytesIO(data),filename=filename),allowed_mentions=MENTIONS)
    check=await channel.fetch_message(m.id)
    if len(check.attachments)!=1 or check.attachments[0].size!=len(data):raise RuntimeError("attachment readback failed "+key)
    print("LIBRARY FILE VERIFIED",key,channel.id,m.id,len(data),flush=True)
    return check

async def apply(g,client,view):
    if g.id!=v2.TARGET or not g.me.guild_permissions.administrator:raise RuntimeError("Wrong guild or privileges")
    accepted=next(r for r in g.roles if r.name=="Rules Accepted")
    staff=next(r for r in g.roles if r.name=="Staff")
    channels=await g.fetch_channels()
    cat=next(c for c in channels if isinstance(c,discord.CategoryChannel) and c.name==v2.category_style(v2.CATS[1][0]))
    old_names={v2.forum_style(x[1]) for x in v2.CATS[1][1]}
    old=[c for c in channels if isinstance(c,discord.ForumChannel) and c.category_id==cat.id and c.name in old_names]
    matches=[c for c in channels if isinstance(c,discord.ForumChannel) and c.category_id==cat.id and is_name(c.name)]
    if len(matches)>1:raise RuntimeError("ambiguous library forum")
    perms={g.default_role:discord.PermissionOverwrite(view_channel=False),
        accepted:discord.PermissionOverwrite(view_channel=True,read_message_history=True,send_messages=False,send_messages_in_threads=False,create_public_threads=False,create_private_threads=False),
        staff:discord.PermissionOverwrite(view_channel=True,read_message_history=True,send_messages=True,send_messages_in_threads=True,manage_threads=True)}
    forum=matches[0] if matches else await g.create_forum(name=NAME,category=cat,topic="Read the quick reference in each volume; the complete literary draft follows. Begin with the library index. New proposals require staff approval.",overwrites=perms,reason=REASON)
    forum=await client.fetch_channel(forum.id)
    if forum.name!=NAME:
        await forum.edit(name=NAME,reason="Restore Noctavia decorative lettering")
        forum=await client.fetch_channel(forum.id)
    if forum.name!=NAME:raise RuntimeError("library styling failed")
    if forum.permissions_for(g.default_role).view_channel or not forum.permissions_for(accepted).view_channel or not forum.permissions_for(staff).view_channel or forum.permissions_for(accepted).send_messages_in_threads or forum.permissions_for(accepted).send_messages:
        raise RuntimeError("library permission audit failed")
    print("LIBRARY FORUM VERIFIED",forum.id,flush=True)
    records={}
    for t in await threads(forum):
        m=await t.fetch_message(t.id)
        marker=recognized(m,client)
        if not marker:continue
        key=marker.removeprefix(MARK)
        if key in records:raise RuntimeError("duplicate library volume "+key)
        records[key]=(t,m)
    for key in ("INDEX",*VOLUMES):
        if key in records:continue
        title="Start here · Library index" if key=="INDEX" else f"{key} · {VOLUMES[key][0]}"
        result=await forum.create_thread(name=title,embed=embed(key),view=view,allowed_mentions=MENTIONS,auto_archive_duration=10080,reason=REASON)
        t=result.thread
        records[key]=(t,await t.fetch_message(t.id))
    readable={plain(c.name):c for c in channels if not isinstance(c,discord.CategoryChannel) and c.permissions_for(accepted).view_channel}
    global_names=("choose-your-roles","royal-registry","character-applications","worldbuilding","questions-and-help")
    # Link to known in-world locations and faction channels even when a selectable
    # role is required. Links never grant access; private archive channels are excluded.
    live_categories={c.id for c in channels if isinstance(c,discord.CategoryChannel) and c.name in {v2.category_style(n) for n,_ in v2.CATS[:10]}}
    linkable={plain(c.name):c for c in channels if isinstance(c,(discord.TextChannel,discord.ForumChannel)) and c.category_id in live_categories}
    linkable.update(readable)
    def channel_links(names):
        return " · ".join(f"[{n.replace('-',' ').title()}]({url(g,linkable[n])})"+(" (role access)" if n not in readable else "") for n in names if n in linkable)
    for key,(t,m) in records.items():
        if t.archived:
            t=await t.edit(archived=False,reason=REASON)
        e=discord.Embed.from_dict(m.embeds[0].to_dict())
        for i in reversed(range(len(e.fields))):
            if e.fields[i].name in ("Explore the ten volumes","Related reading","Server navigation"):e.remove_field(i)
        if key=="INDEX":
            links="\n".join(f"**{k}** · [{VOLUMES[k][0]}]({url(g,records[k][0])})" for k in VOLUMES)
            e.add_field(name="Explore the ten volumes",value=links,inline=False)
            if channel_links(global_names):e.add_field(name="Server navigation",value=channel_links(global_names),inline=False)
        else:
            related=VOLUMES[key][3]
            links=f"[Library index]({url(g,records['INDEX'][0])}) · "+" · ".join(f"[{k} — {VOLUMES[k][0]}]({url(g,records[k][0])})" for k in related)
            e.add_field(name="Related reading",value=links,inline=False)
            if channel_links(VOLUMES[key][4]):e.add_field(name="Server navigation",value=channel_links(VOLUMES[key][4]),inline=False)
        # Preserve staff-customized titles; stylize only the installer title.
        if e.title==embed(key).title:
            e.title=("♛  "+v2.gothic("The Royal Library of Noctavia")) if key=="INDEX" else key+" · "+v2.small(VOLUMES[key][0])
        if fingerprint(e)!=fingerprint(m.embeds[0]) or not m.components:
            await m.edit(embed=e,view=view,allowed_mentions=MENTIONS)
        fresh=await t.fetch_message(t.id)
        if not recognized(fresh,client) or fingerprint(e)!=fingerprint(fresh.embeds[0]):
            print("LIBRARY STARTER DETAIL",key,"expected fields",[(f.name,len(f.value)) for f in e.fields],"received fields",[(f.name,len(f.value)) for f in fresh.embeds[0].fields],flush=True)
            raise RuntimeError("starter readback failed "+key)
        if key!="INDEX":await attachment(t,client,key)
        print("LIBRARY POST VERIFIED",key,t.id,flush=True)
    review=await client.fetch_channel(REVIEW_ID)
    if review.guild.id!=g.id or review.permissions_for(g.default_role).view_channel or review.permissions_for(accepted).view_channel:
        raise RuntimeError("staff appendix destination not private")
    await attachment(review,client,"REVIEW")
    # Back up reference-only forums in the existing staff category. Never hide any
    # player-authored thread or reply, and never delete a channel or message.
    archive=next(c for c in channels if isinstance(c,discord.CategoryChannel) and c.name==v2.category_style(v2.CATS[11][0]))
    acl={g.default_role:discord.PermissionOverwrite(view_channel=False),staff:discord.PermissionOverwrite(view_channel=True,read_message_history=True,send_messages=True,send_messages_in_threads=True,manage_threads=True)}
    archived=[]
    for previous in old:
        safe=True
        for t in await threads(previous):
            async for m in t.history(limit=None):
                if m.author.id!=client.user.id:
                    safe=False
                    break
            if not safe:break
        if not safe:
            print("LIBRARY LEGACY FORUM PRESERVED player content",previous.id,flush=True)
            continue
        await previous.edit(category=archive,overwrites=acl,sync_permissions=False,reason=REASON)
        check=await client.fetch_channel(previous.id)
        if check.category_id!=archive.id or check.permissions_for(accepted).view_channel or check.permissions_for(g.default_role).view_channel:
            raise RuntimeError("legacy archive readback failed "+previous.name)
        archived.append(previous.id)
        print("LIBRARY LEGACY FORUM ARCHIVED",previous.id,flush=True)
    # Add a single wayfinding message next to the live self-serve role menu.
    role_page=readable.get("choose-your-roles")
    if isinstance(role_page,discord.TextChannel):
        found=[]
        async for m in role_page.history(limit=None):
            if m.author.id==client.user.id and len(m.embeds)==1 and m.embeds[0].footer.text==NAV_MARK:found.append(m)
        if len(found)>1:raise RuntimeError("duplicate navigation message")
        e=discord.Embed(title="Find your way around Noctavia",description=f"[Royal Library]({url(g,forum)}) · [Volume index]({url(g,records['INDEX'][0])})\n\n"+channel_links(global_names[1:]),color=v2.GOLD)
        e.set_footer(text=NAV_MARK)
        if not found:
            m=await role_page.send(embed=e,allowed_mentions=MENTIONS)
        else:m=found[0]
        check=await role_page.fetch_message(m.id)
        if check.embeds[0].footer.text!=NAV_MARK:raise RuntimeError("navigation message readback failed")
        print("LIBRARY SERVER NAVIGATION VERIFIED",role_page.id,m.id,flush=True)
    print("LIBRARY CONSOLIDATION COMPLETE",forum.id,"volumes",len(VOLUMES),"legacy archived",len(archived),flush=True)
