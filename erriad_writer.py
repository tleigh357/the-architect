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

def unpack(raw):
    doc=json.loads(raw)
    data=doc["data"]
    if not hmac.compare_digest(doc["mac"],hmac.new(secret(),P.canonical(data),hashlib.sha256).hexdigest()):
        raise P.ProtectedResource("registry authentication failed")
    r=P.Ownership.from_signed(data["registry"],secret())
    if not r.complete:raise P.ProtectedResource("partial import; manual review required")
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
        self.control=None;self.roles={};self.channels={}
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
        self.verify_overwrites(await self.client.fetch_channel(c.id),expected)
        await self.verify();await self.receipt()
        return c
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
    staff={"view_channel":True,"read_message_history":True,"send_messages":True,"send_messages_in_threads":True,
           "create_public_threads":True}
    readonly={"view_channel":True,"read_message_history":True,"send_messages":False,"send_messages_in_threads":False,
              "create_public_threads":False,"create_private_threads":False}
    reference={name:readonly for name in w.roles}
    reference["Noctavia · Staff"]=staff
    registry=await w.channel(c,next(x for x in admin["channels"] if x["key"]=="royal-registry"),reference)
    roster=royal.embeds()
    for e,color in zip(roster,(CLARET,CRIMSON,BLACK_WINE,ROSE)):e.colour=discord.Colour(color)
    await w.message(registry,embeds=roster)
    for cat_spec in plan["categories"][:-1]:
        access={}
        for spec in cat_spec["channels"]:
            for role in spec.get("access",reference if spec["type"]=="forum" else {}):
                access[role]={"view_channel":True}
        access["Noctavia · Staff"]={"view_channel":True}
        newcat=await w.category(cat_spec["name"],access)
        for spec in cat_spec["channels"]:
            p=dict(reference if spec["type"]=="forum" else spec.get("access",{}))
            p["Noctavia · Staff"]=staff
            await w.channel(newcat,spec,p)
    forum=w.channels["royal-library"]
    volume_threads={}
    for index,key in enumerate(lib.VOLUMES):
        e=lib.embed(key)
        e.description=e.description.replace("Use the location forums to start scenes","Use the location channels to start scenes")
        e.title="❦  "+key+" · "+v2.small(lib.VOLUMES[key][0])
        e.colour=discord.Colour(VOLUME_COLORS[index])
        e.description=DIV+"\n\n"+e.description
        relevant=[w.channels[k] for k in lib.VOLUMES[key][4] if k in w.channels]
        if relevant:e.add_field(name="Places in Noctavia",value=" · ".join(f"<#{ch.id}>" for ch in relevant),inline=False)
        e.set_footer(text="In Tenebris, Aeternitas · "+key)
        thread=await w.post(forum,key+" · "+lib.VOLUMES[key][0],e)
        volume_threads[key]=thread
        doc=docs[key]
        await w.message(thread,content="**Full literary manuscript** · development draft, not ratified canon.",
                        file=discord.File(io.BytesIO(doc["data"]),filename=doc["filename"]))
    idx=lib.embed("INDEX")
    idx.title="♛  "+v2.gothic("The Royal Library of Noctavia")
    idx.colour=discord.Colour(CLARET)
    idx.description=DIV+"\n\n"+idx.description
    idx.set_footer(text="In Tenebris, Aeternitas")
    idx.add_field(name="The ten volumes",value="\n".join(f"**{k}** · [{lib.VOLUMES[k][0]}](https://discord.com/channels/{DEST}/{t.id})" for k,t in volume_threads.items()),inline=False)
    for row in plan["categories"][1:-1]:
        title=row["name"].removeprefix("〘 ").removesuffix(" 〙").split(" — ",1)[-1]
        idx.add_field(name=title,value=" · ".join(f"<#{w.channels[x['key']].id}>" for x in row["channels"]),inline=False)
    idx.add_field(name="The Sacred Twelve",value=f"<#{registry.id}>",inline=False)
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

async def register(client):
    if client.get_guild(DEST) is None:return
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
                f"\nNew non-privileged roles: {len(plan['roles'])}. Manuscripts: {len(plan['manuscripts'])}.\n"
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

    for command in (preview_command,import_command,edit_location,edit_lore,royal_slot,edit_category,edit_role):client.tree.add_command(command,guild=TARGET)
    await client.tree.sync(guild=TARGET)
    print("ERRIAD OWNER AND DESIGNATED MODERATOR COMMANDS READY; no automatic import",flush=True)
