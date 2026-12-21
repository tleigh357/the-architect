"""Explicit approved additive import by Erriad owner or named moderator roles. Never invoked at startup."""
import asyncio
import hashlib
import hmac
import io
import json
import os
import re
import discord
from discord import app_commands
import expansion_policy as P
import erriad_expansion as A
import library_forum as lib
import royal_registry as royal
import redesign_noctavia as v2
from bestiary_catalog import entry_text

DEST=P.DESTINATION
TARGET=discord.Object(id=DEST)
MENTIONS=discord.AllowedMentions.none()
REASON="Erriad approved Noctavia expansion; new resources only"
CONTROL_NAME="✧・ᴇxᴘᴀɴꜱɪᴏɴ-ᴄᴏɴᴛʀᴏʟ"
FILENAME="Noctavia-Expansion-Registry.json"
CONTROL_MARK="Noctavia protected registry • "
CLARET=0x722638
CRIMSON=0xA3354C
BLACK_WINE=0x2B1421
CHARCOAL=0x211C23
ROSE=0x9D596B
DIV="────────── ❦ ──────────"
VOLUME_COLORS=(CLARET,BLACK_WINE,CRIMSON,CLARET,CHARCOAL,ROSE,BLACK_WINE,CRIMSON,CLARET,CHARCOAL)

LOCK=asyncio.Lock()

def secret():
    token=os.environ.get("DISCORD_BOT_TOKEN")
    if not token:raise P.ProtectedResource("signing key unavailable")
    return hashlib.sha256(("architect-erriad-registry-v1:"+token).encode()).digest()

async def raw_snapshot(g):
    if g.id!=DEST:raise P.ProtectedResource("wrong guild")
    return A.snapshot_channels(await g._state.http.get_all_guild_channels(g.id),await g.fetch_roles())

def protected_only(snapshot,owned):
    return {"channels":{k:v for k,v in snapshot["channels"].items() if int(k) not in owned},
        "roles":{k:v for k,v in snapshot["roles"].items() if int(k) not in owned},
        "order":{k:[i for i in order if i not in owned] for k,order in snapshot["order"].items()}}

def pack(registry,baseline,control,role_ids,channel_ids,plan_hash):
    data={"registry":registry.signed(secret()),"baseline":baseline,"control":control,
          "role_ids":role_ids,"channel_ids":channel_ids,"plan":plan_hash}
    return P.canonical({"data":data,"mac":hmac.new(secret(),P.canonical(data),hashlib.sha256).hexdigest()})

def unpack(raw,*,require_complete=True):
    doc=json.loads(raw)
    data=doc["data"]
    if not hmac.compare_digest(doc["mac"],hmac.new(secret(),P.canonical(data),hashlib.sha256).hexdigest()):
        raise P.ProtectedResource("registry authentication failed")
    r=P.Ownership.from_signed(data["registry"],secret())
    if require_complete and not r.complete:raise P.ProtectedResource("partial import; manual review required")
    return r,data

class Writer:
    """Only methods below can perform writes. No delete, role changes, or moves."""
    def __init__(self,g,client,baseline,plan,moderators=()):
        if g.id!=DEST or plan["destination"]!=DEST or plan["source"]!=P.SOURCE:
            raise P.ProtectedResource("wrong scope")
        if plan["blockers"] or P.digest(baseline)!=plan["baseline_digest"]:
            raise P.ProtectedResource("preview blocked or stale")
        self.g=g;self.client=client;self.baseline=baseline;self.plan=plan
        self.r=P.Ownership(g.id,frozenset(int(x) for section in ("channels","roles") for x in baseline[section]))
        self.control=None;self.roles={};self.channels={};self.categories={}
        self.moderators=tuple(moderators)
        if {r.id for r in self.moderators}!={r["id"] for r in plan.get("moderators",[])}:
            raise P.ProtectedResource("moderator access differs from preview")
        self.plan_hash=P.digest(plan)
    async def verify(self):
        P.verify_protected(self.baseline,await raw_snapshot(self.g))
    def own(self,obj,kind,parent=None):
        g=getattr(obj,"guild",None)
        if g is None or g.id!=DEST:raise P.ProtectedResource("creation response scope differs")
        if kind in ("channel","forum") and obj.category_id!=parent:raise P.ProtectedResource("creation response parent differs")
        if kind=="thread" and obj.parent_id!=parent:raise P.ProtectedResource("creation response parent differs")
        if kind=="message" and (obj.channel.id!=parent or obj.author.id!=self.client.user.id):
            raise P.ProtectedResource("creation response author/parent differs")
        self.r.record_created(DEST,obj.id,kind,parent)
    async def receipt(self):
        if self.control is None:return
        self.r.authorize(DEST,"create",kind="message",parent=self.control.id)
        raw=pack(self.r,self.baseline,self.control.id,{k:v.id for k,v in self.roles.items()},
                 {k:v.id for k,v in self.channels.items()},self.plan_hash)
        m=await self.control.send(content=CONTROL_MARK+("complete" if self.r.complete else "pending"),
                       file=discord.File(io.BytesIO(raw),filename=FILENAME),allowed_mentions=MENTIONS)
        check=await self.control.fetch_message(m.id)
        if check.author.id!=self.client.user.id or len(check.attachments)!=1 or await check.attachments[0].read()!=raw:
            raise P.ProtectedResource("durable receipt readback failed")
    def perms(self,access=None,*,moderators=True):
        permission={self.g.default_role:discord.PermissionOverwrite(view_channel=False),
                    self.g.me:discord.PermissionOverwrite(view_channel=True,read_message_history=True,send_messages=True,
                         send_messages_in_threads=True,embed_links=True,attach_files=True,create_public_threads=True,manage_threads=True)}
        # Existing moderator roles are used solely in explicit overwrites on
        # newly created resources. We never edit the role object or assign it.
        # Administrators already bypass Discord channel overwrites.
        if moderators:
            for r in self.moderators:
                if not r.permissions.administrator:
                    permission[r]=discord.PermissionOverwrite(view_channel=True,read_message_history=True,
                        send_messages=True,send_messages_in_threads=True,create_public_threads=True)
        for name,flags in (access or {}).items():
            role=self.roles.get(name)
            if role is None or role.id not in self.r.owned:raise P.ProtectedResource("role not created by expansion")
            permission[role]=discord.PermissionOverwrite(**flags)
        return permission
    def verify_overwrites(self,c,expected):
        def fp(ow):
            return {r.id:(p.pair()[0].value,p.pair()[1].value) for r,p in ow.items()}
        if fp(c.overwrites)!=fp(expected) or c.permissions_for(self.g.default_role).view_channel:
            raise P.ProtectedResource("new resource permission readback differs")
    async def category(self,name,access=None):
        await self.verify()
        self.r.authorize(DEST,"create",kind="category")
        # Specify the bottom rather than inserting amongst the existing areas.
        raw=await self.g._state.http.get_all_guild_channels(DEST)
        if any(str(x.get("name","")).casefold()==name.casefold() for x in raw):
            raise P.ProtectedResource("category name collision; not adopting existing data")
        pos=max((int(c.get("position",0)) for c in raw if c.get("type")==4),default=-1)+1
        expected=self.perms(access)
        c=await self.g.create_category(name=name,overwrites=expected,position=pos,reason=REASON)
        self.own(c,"category")
        self.categories[name]=c.id
        self.verify_overwrites(await self.client.fetch_channel(c.id),expected)
        await self.verify();await self.receipt()
        return c
    async def finalize_category_order(self):
        await self.verify()
        ids=[self.categories[row["name"]] for row in self.plan["categories"]]
        if len(ids)!=len(set(ids)):raise P.ProtectedResource("ambiguous category order")
        for cid in ids:self.r.authorize(DEST,"edit",rid=cid,kind="category")
        raw=await self.g._state.http.get_all_guild_channels(DEST)
        existing=[x for x in raw if x["type"]==4 and int(x["id"]) not in ids]
        start=max((int(x["position"]) for x in existing),default=-1)+1
        payload=[{"id":cid,"position":start+i} for i,cid in enumerate(ids)]
        # ONLY new owned category IDs are ever submitted. Never reorder the
        # original server categories, nor submit a full channel position list.
        await self.g._state.http.bulk_channel_update(DEST,payload,reason=REASON)
        await self.verify()
        fresh=await self.g._state.http.get_all_guild_channels(DEST)
        ordered=[int(x["id"]) for x in sorted((x for x in fresh if x["type"]==4),key=lambda x:(int(x["position"]),int(x["id"])))]
        if ordered[-len(ids):]!=ids:raise P.ProtectedResource("new category order readback differs")
    async def channel(self,category,spec,access=None):
        await self.verify()
        kind="forum" if spec["type"]=="forum" else "channel"
        self.r.authorize(DEST,"create",kind=kind,parent=category.id)
        raw=await self.g._state.http.get_all_guild_channels(DEST)
        if any(str(x.get("parent_id"))==str(category.id) and str(x.get("name","")).casefold()==spec["name"].casefold() for x in raw):
            raise P.ProtectedResource("channel name collision; not adopting an existing channel")
        expected=self.perms(access,moderators=spec["key"]!="expansion-control")
        kw=dict(name=spec["name"],category=category,overwrites=expected,reason=REASON,
                topic=spec.get("topic") or "",nsfw=bool(spec.get("nsfw",False)))
        if kind=="forum":
            c=await self.g.create_forum(**kw,default_layout=discord.ForumLayoutType.list_view)
        else:c=await self.g.create_text_channel(**kw)
        self.own(c,kind,category.id)
        fresh=await self.client.fetch_channel(c.id)
        if fresh.category_id!=category.id or fresh.nsfw!=bool(spec.get("nsfw",False)) or (fresh.topic or "")!=(spec.get("topic") or ""):
            raise P.ProtectedResource("new channel topic/age/parent readback differs")
        self.verify_overwrites(fresh,expected)
        self.channels[spec["key"]]=c
        await self.verify();await self.receipt()
        return c
    async def role(self,spec):
        await self.verify()
        self.r.authorize(DEST,"create",kind="role")
        if any(r.name.casefold()==spec["name"].casefold() for r in await self.g.fetch_roles()):
            raise P.ProtectedResource("role name collision")
        role=await self.g.create_role(name=spec["name"],permissions=discord.Permissions.none(),
            colour=discord.Colour(spec["color"]),hoist=False,mentionable=False,reason=REASON)
        self.own(role,"role")
        if role.permissions.value:raise P.ProtectedResource("new role unexpectedly privileged")
        self.roles[spec["name"]]=role
        await self.verify();await self.receipt()
        return role
    async def message(self,c,**kwargs):
        self.r.authorize(DEST,"create",kind="message",parent=c.id)
        m=await c.send(allowed_mentions=MENTIONS,**kwargs)
        self.own(m,"message",c.id)
        await self.receipt()
        return m
    async def post(self,forum,name,embed):
        self.r.authorize(DEST,"create",kind="thread",parent=forum.id)
        result=await forum.create_thread(name=name,embed=embed,allowed_mentions=MENTIONS,reason=REASON,
                                          auto_archive_duration=10080)
        thread=result.thread
        self.own(thread,"thread",forum.id)
        # Discord's forum starter message has the thread ID. Do not record it twice.
        m=await thread.fetch_message(thread.id)
        if m.author.id!=self.client.user.id or m.channel.id!=thread.id:
            raise P.ProtectedResource("forum starter authorship differs")
        await self.receipt()
        return thread

def resource_access(spec,roles):
    staff={"view_channel":True,"read_message_history":True,"send_messages":True,
           "send_messages_in_threads":True,"create_public_threads":True}
    readonly={"view_channel":True,"read_message_history":True,"send_messages":False,
              "send_messages_in_threads":False,"create_public_threads":False,"create_private_threads":False}
    if spec.get("policy")=="staff":
        access={}
    elif spec.get("policy")=="member-post":
        access={name:dict(staff,create_private_threads=False) for name in roles}
    elif spec.get("policy")=="reference" or spec["type"]=="forum":
        access={name:dict(readonly) for name in roles}
    else:
        access=dict(spec.get("access",{}))
    access["Noctavia · Staff"]=staff
    return access

def guide_embed(title,description,color=CLARET):
    e=discord.Embed(title=title,description=DIV+"\n\n"+description,color=color)
    e.set_footer(text="In Tenebris, Aeternitas · Noctavia")
    return e

async def seed_writer_resources(w,volumes):
    link=lambda key:f"<#{w.channels[key].id}>"
    volume=lambda key:f"[{lib.VOLUMES[key][0]}](https://discord.com/channels/{DEST}/{volumes[key].id})"
    await w.message(w.channels["character-guide"],embed=guide_embed(
        "♛  "+v2.gothic("The Character Register"),
        "*Every name has a place within the history of the realm.*\n\n"
        "**Create your character**\nChoose a home, species, occupation and social standing; read the relevant lore before claiming titles or magic. "
        "Noctavia is an independent kingdom on a separate continent from Erriad. Foreign travel and newly proposed species require review.\n\n"
        "**Application**\nPost a sheet in "+link("character-applications")+". Staff review the character before the dossier is published. "
        "Do not share sensitive real-life information in the public-to-members forum. Discuss private boundaries directly with staff.\n\n"
        "**The Sacred Twelve**\nRoyal positions are capped at exactly twelve. Check "+link("royal-registry")+" before requesting a seat; only staff can confirm it. "
        "Noble relatives and relationships require the other writers' agreement.\n\n"
        "**Know the world**\n"+volume("III")+" · "+volume("VII")+" · "+link("bestiary-field-guide")+"\n\n"
        "**After approval**\n"+link("character-dossiers")+" · "+link("plotting-and-connections")))
    await w.post(w.channels["character-applications"],"Start here · Character application template",
        guide_embed("❦  Character Application",
        "Copy the template into a new forum post titled with your character's name. Staff will review it; submission does not confer approval.\n\n"
        "**Name / aliases:**\n**Age / apparent age:**\n**Species:**\n**Pronouns:**\n**Place of origin and current residence:**\n"
        "**Occupation, social estate and affiliation:**\n**Titles or royal seat requested (if any):**\n"
        "**Appearance:**\n**Temperament, motivations and flaws:**\n**History:**\n**Innate magic, limits and costs (if any):**\n"
        "**Relationships and plot hooks:**\n**Unconfirmed lore requiring review:**\n**Optional portrait / credit:**\n\n"
        "Do not invent vampiric biological rules, unlimited magic or extra royal seats. Keep private OOC details out of the application. "
        "Other characters' choices and relationships require consent. See "+link("character-guide")+".",ROSE))
    await w.post(w.channels["character-dossiers"],"Start here · Approved character dossiers",
        guide_embed("❦  The Registry of Names",
        "This archive holds reviewed character sheets. Staff post approved entries using the character's name, current status, species, affiliations, and approved sheet. "
        "Changes to royal positions, consequential powers or shared canon require review.\n\nApplications belong in "+link("character-applications")+
        "; seek writing partners in "+link("plotting-and-connections")+".",BLACK_WINE))
    await w.message(w.channels["plotting-and-connections"],embed=guide_embed("❦  The Writing Parlour",
        "Introduce an approved character, propose a connection, or invite writers to a scene. "
        "Include the character name, desired setting and the kind of story you hope to write. Use threads when a discussion needs its own space. "
        "No relationship, outcome or involvement is assumed without the writer's agreement.",ROSE))

    await w.message(w.channels["field-observations"],embed=guide_embed("❦  The Naturalist's Notebook",
        "Share observations or propose a creature native to Noctavia's continent. Provide a name, habitat, appearance, behavior, diet, signs of its presence, "
        "encounter guidance, proposed abilities and any supporting scene or lore reference. Art is welcome with appropriate credit. "
        "Staff consider proposals before placing confirmed entries in "+link("bestiary-field-guide")+". "
        "Record rumor, direct observation and verified knowledge separately; no unapproved trait becomes shared canon.",ROSE))
    field=w.channels["bestiary-field-guide"]
    for name,place,body in [
        ("Forest of Ostrahn · Woodland fauna","forest-of-ostrahn",
         "**Manuscript reference**\nThe ancient woodland is associated with wolves, wild deer and forest game. Silvanus's wardens oversee the woods and seasonal hunts. "
         "Travelers may encounter tracks, distant calls and signs of foraging; no supernatural pack behavior is established."),
        ("Dravennic Range · Highland fauna","dravennic-range",
         "**Manuscript reference**\nMountain wolves feature in the realm's historical and frontier accounts. The high passes are a harsh, rocky habitat; "
         "a writer should distinguish ordinary animal behavior from rumors of unusual mountain beasts."),
        ("Vauclaire Basin · Hearth and pasture","vauclaire-basin",
         "**Manuscript reference**\nOxen, sheep, cattle, horses and hunting hounds belong to the working landscape described in accounts of everyday life. "
         "Domestic animals serve transport, farming and household livelihoods; uncommon breeds require review."),
        ("Lake Orsanne · Freshwater life","lake-orsanne",
         "**Manuscript reference**\nNoctavia's rivers and inland waters support fishing; river pike appears in descriptions of market goods. "
         "Lake-specific species, spawning grounds and exceptional wildlife have not yet been established."),
        ("Coast of Merault · Maritime life","coast-of-merault",
         "**Manuscript reference**\nThe coastal economy includes fishing and imported sea-eels in literary descriptions. Exact marine ranges, migrations and "
         "any extraordinary sea creatures remain open for approval; no cross-continental wildlife is assumed."),
    ]:
        await w.post(field,name,guide_embed("❦  "+name,body+"\n\n**Habitat:** "+link(place),BLACK_WINE))
    groups={"Day":[],"Night":[],"Rare":[]}
    for row in w.plan["proposed_beasts"]:
        name,activity,place,*_=row
        prefix={"Day":"☀","Night":"☾","Rare":"❦"}[activity]
        color={"Day":ROSE,"Night":BLACK_WINE,"Rare":CLARET}[activity]
        thread=await w.post(field,f"{prefix} {name} · Proposed",guide_embed(prefix+"  "+name,entry_text(row,link(place)),color))
        groups[activity].append(f"[{name}](https://discord.com/channels/{DEST}/{thread.id})")
    entry_index=guide_embed("♛  "+v2.gothic("The Noctavian Bestiary"),
        "*A natural history of Noctavia's own continent.*\n\n"
        "Find regional wildlife, domesticated animals, and extraordinary creatures. Erriad's native fauna does not automatically occur here. "
        "Playable peoples are covered by "+volume("VII")+", not classified as beasts.\n\n"
        "**Manuscript reference:** wildlife named in existing Noctavian writings; details may require validation.\n"
        "**Proposed:** a creative candidate awaiting staff review, not automatically available in RP.\n"
        "**Approved:** staff-confirmed information, distinct from rumor or folklore.\n\n"
        "Submit observations or new species in "+link("field-observations")+". Geography: "+volume("V")+".",CLARET)
    for group,label in (("Day","☀ Diurnal & crepuscular"),("Night","☾ Nocturnal & crepuscular"),("Rare","❦ Extraordinary & disputed")):
        entry_index.add_field(name=label,value=" · ".join(groups[group]),inline=False)
    await w.post(field,"Start here · Field guide and index",entry_index)
    await w.post(w.channels["guilds-and-organizations"],"Start here · The Seven High Fellowships",
        guide_embed("❦  The Guilds of Noctavia",
        "The Seven High Fellowships anchor commerce and craft in the realm: **Stone & Architecture; Iron & Steel; Vine & Grain; Glass & Alchemy; River & Tide; Thread & Loom; Ink & Seal.** "
        "Local branches, guild leadership and additional organizations remain subject to review.\n\n"
        "Consult "+volume("IX")+" and "+volume("VI")+". Propose a guild or organization in "+link("organization-proposals")+".",CLARET))
    await w.message(w.channels["organization-proposals"],embed=guide_embed("❦  Guilds & Associations",
        "Propose a name, purpose, base of operations, membership, leadership, affiliations, obligations and plot hooks. "
        "Do not claim control of other writers' characters or established institutions. Staff publish reviewed entries in "+link("guilds-and-organizations")+".",ROSE))
    await w.post(w.channels["chronicles"],"Start here · Chronicles of Noctavia",
        guide_embed("♛  "+v2.gothic("The Kingdom's Chronicles"),
        "An archive for staff-reviewed events and completed story developments. Each record should distinguish public knowledge, private knowledge, disputed accounts and unresolved outcomes. "
        "The historical framework is preserved in "+volume("I")+". New roleplay does not become canon merely by appearing in a scene.\n\n"
        "Send event proposals through "+link("chronicle-submissions")+". Foreign and cross-realm matters require mutual approval.",CLARET))
    await w.message(w.channels["chronicle-submissions"],embed=guide_embed("❦  Chronicle Submissions",
        "Provide event title, date or relative chronology, place, participating characters, a scene link or source, what happened, what remains unresolved, and any affected canon. "
        "Staff review before publishing. Writers retain agency; sensitive or disputed details should be discussed privately with staff.",ROSE))
    await w.message(w.channels["staff-desk"],embed=guide_embed("♛  Administration",
        "Review character applications, creature proposals, organizations and proposed chronicle entries. "
        "Use the registered expansion editing commands for bot-owned lore and royal slots. Do not alter original Erriad or source Noctavia resources through this workflow. "
        "The expansion-control channel is reserved for protected import receipts.",BLACK_WINE))

async def perform(g,client,actor_id,expected):
    if g.id!=DEST or not await A.may_import(g,actor_id):
        raise P.ProtectedResource("only Erriad owner or designated moderators may approve")
    baseline,plan=await A.preview(client,g)
    if plan["blockers"] or not hmac.compare_digest(P.digest(plan),expected):
        raise P.ProtectedResource("preview changed or blocked; run a new preview")
    source=client.get_guild(P.SOURCE)
    docs=await A.public_manuscripts(source,client,await source.fetch_channels(),include_bytes=True)
    if {k:{a:b for a,b in v.items() if a!="data"} for k,v in docs.items()}!=plan["manuscripts"]:
        raise P.ProtectedResource("manuscripts changed after preview")
    w=Writer(g,client,baseline,plan,A.staff_roles(await g.fetch_roles()))
    admin=plan["categories"][-1]
    c=await w.category(admin["name"])
    control_spec=next(x for x in admin["channels"] if x["key"]=="expansion-control")
    w.control=await w.channel(c,control_spec)
    await w.receipt()
    print("ERRIAD IMPORT STARTED authorized actor",actor_id,"approved digest",expected,flush=True)
    for spec in plan["roles"]:await w.role(spec)
    for spec in admin["channels"]:
        if spec["key"]!="expansion-control":await w.channel(c,spec,resource_access(spec,w.roles))
    for cat_spec in plan["categories"][:-1]:
        access={}
        for spec in cat_spec["channels"]:
            for role in resource_access(spec,w.roles):
                access[role]={"view_channel":True}
        access["Noctavia · Staff"]={"view_channel":True}
        newcat=await w.category(cat_spec["name"],access)
        for spec in cat_spec["channels"]:
            await w.channel(newcat,spec,resource_access(spec,w.roles))
    return await publish_and_finalize(w,docs)

async def publish_and_finalize(w,docs):
    plan=w.plan
    registry=w.channels["royal-registry"]
    roster=royal.embeds()
    for e,color in zip(roster,(CLARET,CRIMSON,BLACK_WINE,ROSE)):e.colour=discord.Colour(color)
    await w.message(registry,embeds=roster)
    forum=w.channels["royal-library"]
    volume_threads={}
    for index,key in enumerate(lib.VOLUMES):
        e=lib.embed(key)
        e.description=e.description.replace("Use the location forums to start scenes","Use the location channels to start scenes")
        if key in ("I","V","IX"):
            e.description+="\n\n**Geographical clarification:** Noctavia and Erriad occupy separate continents. Earlier draft references to a shared continent or land border are superseded. Exact routes, travel times and bilateral treaties remain undecided."
        e.title="❦  "+key+" · "+v2.small(lib.VOLUMES[key][0])
        e.colour=discord.Colour(VOLUME_COLORS[index])
        e.description=DIV+"\n\n"+e.description
        relevant=[w.channels[k] for k in lib.VOLUMES[key][4] if k in w.channels]
        if key in ("V","VII"):relevant.append(w.channels["bestiary-field-guide"])
        if relevant:e.add_field(name="Places in Noctavia",value=" · ".join(f"<#{ch.id}>" for ch in relevant),inline=False)
        e.set_footer(text="In Tenebris, Aeternitas · "+key)
        thread=await w.post(forum,key+" · "+lib.VOLUMES[key][0],e)
        volume_threads[key]=thread
        doc=docs[key]
        await w.message(thread,content="**Full literary manuscript** · development draft, not ratified canon.",
                        file=discord.File(io.BytesIO(doc["data"]),filename=doc["filename"]))
    await seed_writer_resources(w,volume_threads)
    idx=lib.embed("INDEX")
    idx.title="♛  "+v2.gothic("The Royal Library of Noctavia")
    idx.colour=discord.Colour(CLARET)
    idx.description=DIV+"\n\n"+idx.description
    idx.set_footer(text="In Tenebris, Aeternitas")
    idx.add_field(name="The ten volumes",value="\n".join(f"**{k}** · [{lib.VOLUMES[k][0]}](https://discord.com/channels/{DEST}/{t.id})" for k,t in volume_threads.items()),inline=False)
    for row in plan["categories"][1:-1]:
        title=row["name"].split(" | ",1)[-1]
        idx.add_field(name=title,value=" · ".join(f"<#{w.channels[x['key']].id}>" for x in row["channels"]),inline=False)
    await w.post(forum,"Start here · Library index",idx)
    vol_map={3:"V",4:"V",5:"III",6:"II",7:"X",8:"III",9:"VIII"}
    for i,places in A.locations.LOCATIONS.items():
        for key in places:
            ch=w.channels[key]
            description=(ch.topic or "")+"\n\nWrite directly here, or open a thread for a separate scene. Respect character agency and server rules."
            e=discord.Embed(title="♛  "+v2.gothic(key.replace("-"," ").title()),description=DIV+"\n\n"+description,color={3:CLARET,4:BLACK_WINE,5:CRIMSON,6:CHARCOAL,7:CLARET,8:ROSE,9:BLACK_WINE}[i])
            thread=volume_threads[vol_map[i]]
            e.add_field(name="Related lore",value=f"[{lib.VOLUMES[vol_map[i]][0]}](https://discord.com/channels/{DEST}/{thread.id})",inline=False)
            e.set_footer(text="In Tenebris, Aeternitas · Location Guide")
            await w.message(ch,embed=e)
    await w.verify()
    w.r.complete=True
    # Complete only in memory until the final ordering and protected readback.
    await w.finalize_category_order()
    await w.receipt()
    await w.verify()
    print("ERRIAD IMPORT COMPLETE",len(w.r.owned),"owned resources; protected baseline verified; no deletion",flush=True)
    return len(w.r.owned)

async def registry_for(g,client):
    if g.id!=DEST:raise P.ProtectedResource("wrong guild")
    raw=await g._state.http.get_all_guild_channels(DEST)
    candidates=[c for c in raw if c.get("type")==0 and c.get("name")==CONTROL_NAME]
    if len(candidates)!=1:raise P.ProtectedResource("control channel missing or ambiguous")
    ch=await client.fetch_channel(int(candidates[0]["id"]))
    if ch.guild.id!=DEST:raise P.ProtectedResource("control channel wrong guild")
    async for m in ch.history(limit=None):
        if m.author.id!=client.user.id or m.content!=CONTROL_MARK+"complete":continue
        if len(m.attachments)!=1 or m.attachments[0].filename!=FILENAME:raise P.ProtectedResource("registry missing")
        r,data=unpack(await m.attachments[0].read())
        if data["control"]!=ch.id or r.owned.get(ch.id,{}).get("kind")!="channel":
            raise P.ProtectedResource("control ID mismatch")
        if r.owned[ch.id]["parent"]!=ch.category_id:raise P.ProtectedResource("control parent mismatch")
        return r,data
    raise P.ProtectedResource("no completed registry")

async def allowed_editor(i,registry,data):
    if i.guild_id!=DEST or i.guild is None:raise P.ProtectedResource("wrong guild")
    if await A.may_import(i.guild,i.user.id):return
    role_id=data["role_ids"].get("Noctavia · Staff")
    if registry.owned.get(role_id,{}).get("kind")!="role":raise P.ProtectedResource("staff role not owned")
    member=await i.guild.fetch_member(i.user.id)
    if role_id not in {r.id for r in member.roles}:raise P.ProtectedResource("Noctavia staff only")

async def audit_interrupted_import(client):
    """Read only: identify drift and recover pending receipt counts, never resume."""
    target="1576777306284757052"
    g=client.get_guild(DEST)
    if g is None or g.id!=DEST:return
    try:
        raw=await g._state.http.get_all_guild_channels(DEST)
        candidates=[c for c in raw if c.get("type")==0 and c.get("name")==CONTROL_NAME]
        if len(candidates)!=1:
            print("ERRIAD DIAGNOSTIC no unique control; zero server writes",flush=True)
            return
        ch=await client.fetch_channel(int(candidates[0]["id"]))
        if ch.guild.id!=DEST:raise P.ProtectedResource("wrong control guild")
        receipt=None
        async for m in ch.history(limit=100):
            if m.author.id!=client.user.id or m.content not in (CONTROL_MARK+"pending",CONTROL_MARK+"complete"):continue
            if len(m.attachments)!=1 or m.attachments[0].filename!=FILENAME:raise P.ProtectedResource("receipt missing")
            r,data=unpack(await m.attachments[0].read(),require_complete=False)
            if data["control"]!=ch.id or r.owned.get(ch.id)!={"kind":"channel","parent":ch.category_id}:
                raise P.ProtectedResource("control ID/parent mismatch")
            baseline=data["baseline"]
            protected=frozenset(int(x) for section in ("channels","roles") for x in baseline[section])
            if protected!=r.protected:raise P.ProtectedResource("protected baseline mismatch")
            receipt=(r,data,m)
            break
        if receipt is None:raise P.ProtectedResource("no signed receipt")
        r,data,m=receipt
        current=await raw_snapshot(g)
        old=data["baseline"]["roles"].get(target)
        new=current["roles"].get(target)
        if old is None:raise P.ProtectedResource("role not in initial baseline")
        diff={k:{"before":old.get(k),"after":(new or {}).get(k)} for k in old if (new or {}).get(k)!=old[k]}
        if new is not None and "permissions" in diff:
            try:
                oldp={name for name,value in discord.Permissions(old["permissions"]) if value}
                newp={name for name,value in discord.Permissions(new["permissions"]) if value}
                diff["permission_flags"]={"removed":sorted(oldp-newp),"added":sorted(newp-oldp)}
            except Exception:pass
        print("ERRIAD DIAGNOSTIC ROLE",json.dumps({"role_id":target,"original_name":old["name"],"current_name":(new or {}).get("name"),
            "missing":new is None,"changes":diff},ensure_ascii=False),"zero server writes",flush=True)
        from collections import Counter
        changes={section:[rid for rid,value in data["baseline"][section].items() if current[section].get(rid)!=value] for section in ("channels","roles")}
        unknown={section:[rid for rid in current[section] if int(rid) not in r.protected and int(rid) not in r.owned] for section in ("channels","roles")}
        known={k:v for k,v in Counter(rec["kind"] for rec in r.owned.values()).items()}
        print("ERRIAD DIAGNOSTIC RECEIPT",json.dumps({"complete":r.complete,"registered":known,"last_receipt":m.created_at.isoformat(),
             "changed_protected":changes,"unregistered_new":unknown},ensure_ascii=False),"zero server writes",flush=True)
        # Discord's audit log can establish the actual actor if still retained.
        if g.me.guild_permissions.view_audit_log:
            from datetime import datetime,timedelta,timezone
            after=datetime.now(timezone.utc)-timedelta(hours=4)
            hits=[]
            for action in (discord.AuditLogAction.role_update,discord.AuditLogAction.role_delete):
                async for entry in g.audit_logs(limit=100,after=after,action=action):
                    if str(getattr(entry.target,"id",""))!=target:continue
                    hits.append({"action":str(entry.action),"actor":str(entry.user) if entry.user else None,
                                 "when":entry.created_at.isoformat(),"reason":entry.reason})
            print("ERRIAD DIAGNOSTIC AUDIT",json.dumps(hits,ensure_ascii=False),"zero server writes",flush=True)
    except Exception as exc:
        print("ERRIAD DIAGNOSTIC FAILED",type(exc).__name__,str(exc),"zero server writes",flush=True)


def application_template():
    """Reuse the Noctavian sheet without kingdom-specific requirements."""
    from polish_lore import PAGES
    return PAGES["character-template"].replace(
        "Consult the Royal Library and the fixed royal registry before requesting titles or restricted affiliations.",
        "Consult your server's lore and staff before requesting titles or restricted affiliations."
    ).replace(
        "**Species:** (shared guide required)", "**Species:** (see the relevant species guide)"
    )


APPLICATION_TYPES = {
    "citizen": ("Citizen", "Occupation & affiliations", "Occupation, home, affiliations and desired roleplay themes."),
    "royal": ("Royal Court", "Requested court role or title", "Court title or seat, house, obligations and justification."),
    "noble": ("Noble House", "Requested house and standing", "House, lineage or ties, title, duties and justification."),
    "guild": ("Guild or Pack Leader", "Guild or pack leadership", "Guild/pack name, leadership role, purpose, members and experience."),
    "military": ("Erriad Military", "Requested military position", "Branch/unit, rank requested, training, duties and justification."),
}


def application_access(channel, member):
    if member is None:
        return False
    permissions = channel.permissions_for(member)
    can_send = permissions.send_messages_in_threads if isinstance(channel, discord.Thread) else permissions.send_messages
    return permissions.view_channel and can_send


def application_forum_tags(forum, panel_thread, category, members):
    """Prefer a non-moderated pending or category tag; never bypass tag restrictions."""
    tags = list(forum.available_tags)
    permitted = [tag for tag in tags if not tag.moderated or all(
        forum.permissions_for(member).manage_threads for member in members
    )]
    names = (category.casefold(), "pending review", "pending", "under review", "application", "applications")
    for name in names:
        match = next((tag for tag in permitted if tag.name.casefold() == name), None)
        if match:
            return [match]
    if getattr(forum.flags, "require_tag", False):
        inherited_ids = {tag.id for tag in panel_thread.applied_tags}
        match = next((tag for tag in permitted if tag.id in inherited_ids), None)
        return [match] if match else None
    return []


class CharacterApplicationModal(discord.ui.Modal):
    def __init__(self, category, channel_id, panel_id):
        label, detail_label, detail_prompt = APPLICATION_TYPES[category]
        super().__init__(title=label + " Application", timeout=900)
        self.category = category
        self.channel_id = channel_id
        self.panel_id = panel_id
        self.character_name = discord.ui.TextInput(label="Character name & aliases", max_length=100)
        self.identity = discord.ui.TextInput(
            label="Identity", placeholder="Age/apparent age, species, citizenship and residence.",
            style=discord.TextStyle.paragraph, max_length=800)
        self.character = discord.ui.TextInput(
            label="The character", placeholder="Appearance, personality, motivations, history, relationships and obligations.",
            style=discord.TextStyle.paragraph, max_length=1000)
        self.gifts = discord.ui.TextInput(
            label="Magic, skills & limitations", placeholder="Innate magic, costs, limitations, skills and learned experience.",
            style=discord.TextStyle.paragraph, max_length=800, required=False)
        self.details = discord.ui.TextInput(
            label=detail_label, placeholder=detail_prompt,
            style=discord.TextStyle.paragraph, max_length=1000)
        for item in (self.character_name, self.identity, self.character, self.gifts, self.details):
            self.add_item(item)

    async def on_submit(self, i):
        if i.guild_id != DEST or i.guild is None or i.channel_id != self.channel_id:
            return await i.response.send_message("This application is only valid in its original Erriad channel.", ephemeral=True)
        await i.response.defer(ephemeral=True, thinking=True)
        try:
            channel = i.channel
            if not isinstance(channel, (discord.TextChannel, discord.Thread)):
                return await i.followup.send("This application channel is no longer available.", ephemeral=True)
            if isinstance(channel, discord.Thread) and (channel.archived or channel.locked):
                return await i.followup.send("This thread is closed. Ask staff to reopen the application panel.", ephemeral=True)
            members = (i.user, i.guild.me)
            if not all(application_access(channel, member) for member in members):
                return await i.followup.send("You or the Architect no longer have permission to post here.", ephemeral=True)
            panel = await channel.fetch_message(self.panel_id)
            if panel.author.id != i.client.user.id or not panel.components:
                return await i.followup.send("The original application panel is no longer active.", ephemeral=True)
            label, detail_label, _ = APPLICATION_TYPES[self.category]
            name = str(self.character_name.value).strip()
            identity = str(self.identity.value).strip()
            character = str(self.character.value).strip()
            details = str(self.details.value).strip()
            if not all((name, identity, character, details)):
                return await i.followup.send("Please complete all required fields; blank answers cannot be submitted.", ephemeral=True)
            embed = discord.Embed(title=name, description="**" + label + " Application**\nSubmitted by <@" + str(i.user.id) + ">",
                                  colour=ROSE)
            for heading, value in (
                ("Identity", identity),
                ("The Character", character),
                ("Magic, skills & limitations", str(self.gifts.value).strip() or "None provided"),
                (detail_label, details),
            ):
                embed.add_field(name=heading, value=value, inline=False)
            embed.set_footer(text="Pending staff review • Submission does not confer approval")
            # A starter panel posted to a forum creates a separate application post.
            # Panels explicitly sent inside an existing thread post into that thread.
            if isinstance(channel, discord.Thread) and self.panel_id == channel.id:
                parent = channel.parent
                if parent is None and channel.parent_id:
                    parent = await i.client.fetch_channel(channel.parent_id)
                if isinstance(parent, discord.ForumChannel):
                    if not all(application_access(parent, member) for member in members):
                        return await i.followup.send("You or the Architect lack permission to create a forum application.", ephemeral=True)
                    tags = application_forum_tags(parent, channel, label, members)
                    if tags is None:
                        return await i.followup.send("The forum requires a usable tag. Ask staff to configure a non-moderated application tag.", ephemeral=True)
                    thread_name = (label + " · " + " ".join(name.split()))[:100]
                    result = await parent.create_thread(name=thread_name, embed=embed, applied_tags=tags, allowed_mentions=MENTIONS,
                                                        reason="Character application submitted through Erriad panel")
                    link = result.message.jump_url
                else:
                    message = await channel.send(embed=embed, allowed_mentions=MENTIONS)
                    link = message.jump_url
            else:
                message = await channel.send(embed=embed, allowed_mentions=MENTIONS)
                link = message.jump_url
        except discord.Forbidden:
            return await i.followup.send("Discord denied permission to submit. Ask a staff member to check the channel.", ephemeral=True)
        except discord.HTTPException:
            return await i.followup.send("Discord could not confirm your submission. Check the destination before trying again.", ephemeral=True)
        await i.followup.send("Your application has been submitted for staff review: " + link, ephemeral=True)


class ApplicationCategoryButton(discord.ui.Button):
    def __init__(self, category, row):
        super().__init__(label=APPLICATION_TYPES[category][0], style=discord.ButtonStyle.primary,
                         custom_id="erriad:character:application:" + category + ":v1", row=row)
        self.category = category

    async def callback(self, i):
        if i.guild_id != DEST or i.guild is None or i.message is None or i.message.author.id != i.client.user.id:
            return await i.response.send_message("This application panel is not available here.", ephemeral=True)
        if not isinstance(i.channel, (discord.TextChannel, discord.Thread)):
            return await i.response.send_message("This application channel is no longer available.", ephemeral=True)
        if isinstance(i.channel, discord.Thread) and (i.channel.archived or i.channel.locked):
            return await i.response.send_message("This application thread is closed.", ephemeral=True)
        if not application_access(i.channel, i.user):
            return await i.response.send_message("You need permission to post here before applying.", ephemeral=True)
        await i.response.send_modal(CharacterApplicationModal(self.category, i.channel_id, i.message.id))


class ApplicationView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        for index, category in enumerate(APPLICATION_TYPES):
            self.add_item(ApplicationCategoryButton(category, 0 if index < 3 else 1))


async def publish_application(i, channel, forum_tag=None):
    """Post a single template on explicit request; never edit channel settings."""
    if i.guild_id != DEST or i.guild is None or channel.guild.id != DEST:
        return await i.response.send_message("Choose a channel in Erriad.", ephemeral=True)
    await i.response.defer(ephemeral=True, thinking=True)
    try:
        if not await A.may_import(i.guild, i.user.id):
            return await i.followup.send("Only the Erriad owner or designated moderators may post application templates.", ephemeral=True)
        if isinstance(channel, discord.Thread) and (channel.archived or channel.locked):
            return await i.followup.send("Choose an active, unlocked thread or another channel.", ephemeral=True)
        members = (i.user, i.guild.me)
        for member in members:
            if member is None:
                return await i.followup.send("Unable to verify channel permissions.", ephemeral=True)
            permissions = channel.permissions_for(member)
            can_send = permissions.send_messages_in_threads if isinstance(channel, discord.Thread) else permissions.send_messages
            if not permissions.view_channel or not can_send:
                return await i.followup.send("Both you and the Architect need permission to view and post in that channel.", ephemeral=True)
        body = "# Character Application\nChoose a category below to open your application form. Submissions are posted for staff review; do not include private real-life information.\n\n" + application_template()
        if isinstance(channel, discord.ForumChannel):
            tags = []
            if forum_tag:
                matches = [tag for tag in channel.available_tags if tag.name.casefold() == forum_tag.strip().casefold()]
                if len(matches) != 1:
                    return await i.followup.send("Choose an exact existing forum tag name.", ephemeral=True)
                if matches[0].moderated and any(not channel.permissions_for(m).manage_threads for m in members):
                    return await i.followup.send("This moderated tag requires both you and the Architect to manage threads.", ephemeral=True)
                tags = matches
            elif getattr(channel.flags, "require_tag", False):
                return await i.followup.send("This forum requires a tag. Run the command again with forum_tag set to an existing tag name.", ephemeral=True)
            result = await channel.create_thread(name="Character Application Template", content=body, view=ApplicationView(),
                                                 applied_tags=tags, allowed_mentions=MENTIONS,
                                                 reason="Erriad staff requested a character application template")
            link = result.message.jump_url
        else:
            if forum_tag:
                return await i.followup.send("A forum tag can only be used with a forum channel.", ephemeral=True)
            message = await channel.send(body, view=ApplicationView(), allowed_mentions=MENTIONS)
            link = message.jump_url
    except discord.Forbidden:
        return await i.followup.send("Discord denied permission to post. Check channel access and bot permissions.", ephemeral=True)
    except discord.HTTPException:
        return await i.followup.send("Discord could not confirm the post. Check the destination before retrying.", ephemeral=True)
    await i.followup.send("Character application template posted: " + link, ephemeral=True)

async def register(client):
    if client.get_guild(DEST) is None:return
    client.add_view(ApplicationView())
    @app_commands.command(name="noctavia-preview",description="Erriad staff-only read-only Noctavian expansion preview")
    @app_commands.default_permissions(manage_messages=True)
    async def preview_command(i:discord.Interaction):
        if i.guild_id!=DEST or i.guild is None:
            return await i.response.send_message("Wrong server.",ephemeral=True)
        await i.response.defer(ephemeral=True,thinking=True)
        try:
            if not await A.may_import(i.guild,i.user.id):return await i.followup.send("Only Erriad owner or designated moderators may review.",ephemeral=True)
            _,plan=await A.preview(client,i.guild)
            details="\n".join(f"• {c['name']} — {len(c['channels'])} channels" for c in plan["categories"])
            await i.followup.send("**Read-only preview; no change made.**\n"+details+
                f"\nNew non-privileged roles: {len(plan['roles'])}. Manuscripts: {len(plan['manuscripts'])}. Proposed bestiary records: {len(plan['proposed_beasts'])}.\n"
                +"Delegated moderators: "+", ".join(r["name"] for r in plan["moderators"])+"\nBlockers: "+("; ".join(plan["blockers"]) or "none")+
                "\nApproval digest: `"+P.digest(plan)+"`\nRun /noctavia-import with this exact digest only if you approve the attached plan.",
                file=discord.File(io.BytesIO(P.canonical(plan)),filename="Noctavia-Expansion-Preview.json"),ephemeral=True)
        except Exception as exc:await i.followup.send("Preview blocked: "+type(exc).__name__+"; no writes.",ephemeral=True)

    @app_commands.command(name="noctavia-import",description="Erriad staff create-only Noctavia import; requires preview digest")
    @app_commands.describe(approval_digest="Paste the full digest from the reviewed preview")
    @app_commands.default_permissions(manage_messages=True)
    async def import_command(i:discord.Interaction,approval_digest:str):
        if i.guild_id!=DEST or i.guild is None:
            return await i.response.send_message("Wrong server.",ephemeral=True)
        await i.response.defer(ephemeral=True,thinking=True)
        if not await A.may_import(i.guild,i.user.id):return await i.followup.send("Only Erriad owner or designated moderators may approve.",ephemeral=True)
        if LOCK.locked():return await i.followup.send("An expansion operation is already running.",ephemeral=True)
        async with LOCK:
            try:
                count=await perform(i.guild,client,i.user.id,approval_digest.strip())
                await i.followup.send(f"Import complete: {count} owned records. Existing Erriad configuration verified. Assign the new Noctavia roles manually when ready.",ephemeral=True)
            except Exception as exc:
                print("ERRIAD IMPORT STOPPED",type(exc).__name__,str(exc),flush=True)
                await i.followup.send("Import stopped safely. No deletion was performed. If new resources were partially created, do not retry; review the private control records first.",ephemeral=True)

    @app_commands.command(name="noctavia-edit-location",description="Edit the name or description of an owned Noctavian location")
    async def edit_location(i:discord.Interaction,channel_id:str,new_topic:str,new_name:str=""):
        if i.guild_id!=DEST or i.guild is None:return await i.response.send_message("Wrong server.",ephemeral=True)
        await i.response.defer(ephemeral=True,thinking=True)
        async with LOCK:
            try:
                r,data=await registry_for(i.guild,client)
                await allowed_editor(i,r,data)
                cid=int(channel_id)
                kind=r.owned.get(cid,{}).get("kind")
                if kind not in ("channel","forum") or cid==data["control"]:raise P.ProtectedResource("not an editable expansion location")
                r.authorize(DEST,"edit",rid=cid,kind=kind)
                c=await client.fetch_channel(cid)
                if c.guild.id!=DEST or c.category_id!=r.owned[cid]["parent"]:raise P.ProtectedResource("location escaped its owned category")
                r.authorize(DEST,"edit",rid=cid,kind=kind,parent=c.category_id)
                before=protected_only(await raw_snapshot(i.guild),r.owned)
                kw={"topic":new_topic,"reason":REASON}
                if new_name:kw["name"]=new_name
                await c.edit(**kw)
                after=await client.fetch_channel(cid)
                if after.topic!=new_topic or (new_name and after.name!=new_name):raise P.ProtectedResource("owned edit readback differs")
                P.verify_protected(before,protected_only(await raw_snapshot(i.guild),r.owned))
                await i.followup.send("Owned Noctavian location updated.",ephemeral=True)
            except Exception as exc:
                print("ERRIAD EDIT STOPPED",type(exc).__name__,str(exc),flush=True)
                await i.followup.send("Edit refused or stopped. Only completed, registered Noctavia locations are editable.",ephemeral=True)
    @app_commands.command(name="noctavia-edit-lore",description="Edit a registered bot-authored Noctavia lore embed")
    async def edit_lore(i:discord.Interaction,channel_id:str,message_id:str,new_description:str):
        if i.guild_id!=DEST or i.guild is None:return await i.response.send_message("Wrong server.",ephemeral=True)
        await i.response.defer(ephemeral=True,thinking=True)
        async with LOCK:
            try:
                r,data=await registry_for(i.guild,client)
                await allowed_editor(i,r,data)
                cid,mid=int(channel_id),int(message_id)
                if cid==data["control"] or not 1<=len(new_description)<=4096:raise P.ProtectedResource("invalid edit")
                channel_record=r.owned.get(cid,{})
                if channel_record.get("kind") not in ("thread","channel"):raise P.ProtectedResource("unowned channel")
                if cid==mid and channel_record["kind"]=="thread":
                    r.authorize(DEST,"edit",rid=cid,kind="thread")
                else:
                    r.authorize(DEST,"edit",rid=mid,kind="message",parent=cid)
                    if r.owned[mid]["parent"]!=cid:raise P.ProtectedResource("message owner mismatch")
                ch=await client.fetch_channel(cid)
                actual=getattr(ch,"parent_id",getattr(ch,"category_id",None))
                if ch.guild.id!=DEST or actual!=channel_record["parent"]:raise P.ProtectedResource("channel escaped owned parent")
                m=await ch.fetch_message(mid)
                if m.author.id!=client.user.id or len(m.embeds)!=1 or m.attachments:raise P.ProtectedResource("not an editable bot reference")
                e=discord.Embed.from_dict(m.embeds[0].to_dict())
                e.description=new_description
                if len(e)>6000:raise P.ProtectedResource("embed exceeds Discord limits")
                before=protected_only(await raw_snapshot(i.guild),r.owned)
                await m.edit(embed=e,allowed_mentions=MENTIONS)
                if (await ch.fetch_message(mid)).embeds[0].description!=new_description:raise P.ProtectedResource("readback differs")
                P.verify_protected(before,protected_only(await raw_snapshot(i.guild),r.owned))
                await i.followup.send("Owned Noctavian lore updated.",ephemeral=True)
            except Exception as exc:
                print("ERRIAD LORE EDIT STOPPED",type(exc).__name__,str(exc),flush=True)
                await i.followup.send("Edit refused. Only registered bot-authored expansion lore can be edited.",ephemeral=True)

    @app_commands.command(name="noctavia-royal-slot",description="Assign or reopen a royal seat on the new Noctavian registry")
    @app_commands.describe(slot="Exact seat title from the registry",claimant="Approved character name or Available")
    async def royal_slot(i:discord.Interaction,slot:str,claimant:str):
        if i.guild_id!=DEST or i.guild is None:return await i.response.send_message("Wrong server.",ephemeral=True)
        await i.response.defer(ephemeral=True,thinking=True)
        async with LOCK:
            try:
                r,data=await registry_for(i.guild,client)
                await allowed_editor(i,r,data)
                value=claimant.strip() or "Available"
                if value.casefold()=="available":value="Available"
                if slot not in royal.SLOTS or any(c in value for c in "\n\r@*") or len(value)>100:raise P.ProtectedResource("invalid royal slot or claimant")
                cid=data["channel_ids"]["royal-registry"]
                r.authorize(DEST,"edit",rid=cid,kind="channel")
                ch=await client.fetch_channel(cid)
                if ch.guild.id!=DEST or ch.category_id!=r.owned[cid]["parent"]:raise P.ProtectedResource("wrong registry")
                ids=[mid for mid,rec in r.owned.items() if rec["kind"]=="message" and rec["parent"]==cid]
                if len(ids)!=1:raise P.ProtectedResource("ambiguous registry starter")
                mid=ids[0]
                r.authorize(DEST,"edit",rid=mid,kind="message",parent=cid)
                m=await ch.fetch_message(mid)
                if m.author.id!=client.user.id or len(m.embeds)!=4 or m.embeds[0].footer.text!=royal.MARK+" | charter":
                    raise P.ProtectedResource("registry starter not recognized")
                claims={}
                for e in m.embeds[1:3]:
                    for line in (e.description or "").splitlines():
                        match=re.fullmatch(r"\*\*(.+?)\*\* — (.+)",line)
                        if match:claims[match.group(1)]=match.group(2)
                if set(claims)!=set(royal.SLOTS):raise P.ProtectedResource("invalid fixed roster")
                if value!="Available" and any(k!=slot and x.casefold()==value.casefold() for k,x in claims.items()):
                    raise P.ProtectedResource("character already holds another seat")
                claims[slot]=value
                es=[discord.Embed.from_dict(e.to_dict()) for e in m.embeds]
                for ix,slots in ((1,royal.SLOTS[:7]),(2,royal.SLOTS[7:])):
                    es[ix].description="\n".join("**"+k+"** — "+claims[k] for k in slots)+"\n\nClaims are confirmed by staff only."
                before=protected_only(await raw_snapshot(i.guild),r.owned)
                await m.edit(embeds=es,allowed_mentions=MENTIONS)
                checked=await ch.fetch_message(mid)
                if [e.description for e in checked.embeds]!=[e.description for e in es]:raise P.ProtectedResource("registry readback differs")
                P.verify_protected(before,protected_only(await raw_snapshot(i.guild),r.owned))
                await i.followup.send("Owned Noctavia royal seat updated.",ephemeral=True)
            except Exception as exc:
                print("ERRIAD ROYAL EDIT STOPPED",type(exc).__name__,str(exc),flush=True)
                await i.followup.send("Edit refused; verify the slot and your Noctavia staff role.",ephemeral=True)

    @app_commands.command(name="noctavia-edit-category",description="Rename an owned Noctavia category without moving any channels")
    async def edit_category(i:discord.Interaction,category_id:str,new_name:str):
        if i.guild_id!=DEST or i.guild is None:return await i.response.send_message("Wrong server.",ephemeral=True)
        await i.response.defer(ephemeral=True,thinking=True)
        async with LOCK:
            try:
                r,data=await registry_for(i.guild,client)
                await allowed_editor(i,r,data)
                cid=int(category_id)
                r.authorize(DEST,"edit",rid=cid,kind="category")
                if cid==r.owned[data["control"]]["parent"]:raise P.ProtectedResource("control category cannot be renamed")
                c=await client.fetch_channel(cid)
                if c.guild.id!=DEST or not isinstance(c,discord.CategoryChannel):raise P.ProtectedResource("wrong category")
                before=protected_only(await raw_snapshot(i.guild),r.owned)
                await c.edit(name=new_name,reason=REASON)
                if (await client.fetch_channel(cid)).name!=new_name:raise P.ProtectedResource("category readback differs")
                P.verify_protected(before,protected_only(await raw_snapshot(i.guild),r.owned))
                await i.followup.send("Owned Noctavian category renamed.",ephemeral=True)
            except Exception as exc:
                print("ERRIAD CATEGORY EDIT STOPPED",type(exc).__name__,str(exc),flush=True)
                await i.followup.send("Edit refused. Only registered expansion categories are editable.",ephemeral=True)

    @app_commands.command(name="noctavia-edit-role",description="Rename or recolor an owned Noctavia role without changing permissions")
    async def edit_role(i:discord.Interaction,role_id:str,new_name:str,hex_color:str):
        if i.guild_id!=DEST or i.guild is None:return await i.response.send_message("Wrong server.",ephemeral=True)
        await i.response.defer(ephemeral=True,thinking=True)
        async with LOCK:
            try:
                r,data=await registry_for(i.guild,client)
                await allowed_editor(i,r,data)
                rid=int(role_id)
                r.authorize(DEST,"edit",rid=rid,kind="role")
                if not re.fullmatch(r"#?[0-9a-fA-F]{6}",hex_color):raise P.ProtectedResource("invalid color")
                color=int(hex_color.removeprefix("#"),16)
                role=next(x for x in await i.guild.fetch_roles() if x.id==rid)
                if role.guild.id!=DEST:raise P.ProtectedResource("wrong role")
                before=protected_only(await raw_snapshot(i.guild),r.owned)
                oldperm=role.permissions.value
                await role.edit(name=new_name,colour=discord.Colour(color),reason=REASON)
                fresh=next(x for x in await i.guild.fetch_roles() if x.id==rid)
                if fresh.name!=new_name or fresh.colour.value!=color or fresh.permissions.value!=oldperm:raise P.ProtectedResource("role readback differs")
                P.verify_protected(before,protected_only(await raw_snapshot(i.guild),r.owned))
                await i.followup.send("Owned Noctavian role updated.",ephemeral=True)
            except Exception as exc:
                print("ERRIAD ROLE EDIT STOPPED",type(exc).__name__,str(exc),flush=True)
                await i.followup.send("Edit refused. Only registered expansion roles are editable.",ephemeral=True)


    @app_commands.command(name="character-application", description="Post the interactive character application panel to a channel")
    @app_commands.default_permissions(manage_messages=True)
    @app_commands.describe(channel="Text channel, forum or active thread to post in",
                           forum_tag="Optional exact forum tag name; required if the forum requires tags")
    async def character_application(i: discord.Interaction,
                                    channel: discord.TextChannel | discord.ForumChannel | discord.Thread,
                                    forum_tag: str | None = None):
        await publish_application(i, channel, forum_tag)

    for command in (preview_command,import_command,edit_location,edit_lore,royal_slot,edit_category,edit_role,character_application):client.tree.add_command(command,guild=TARGET)
    import sys
    import erriad_layout
    await erriad_layout.register(client,sys.modules[__name__])
    import erriad_resume
    await erriad_resume.register(client,sys.modules[__name__])
    await client.tree.sync(guild=TARGET)
    print("ERRIAD OWNER AND DESIGNATED MODERATOR COMMANDS READY; no automatic import",flush=True)



