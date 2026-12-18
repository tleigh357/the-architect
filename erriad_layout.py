"""Lana's create-only Erriad scaffold. No rename, delete, conversion, or message API writes."""
import io
import hmac
import html
import json
import unicodedata
from collections import Counter
import discord
from discord import app_commands
import expansion_policy as P

PREFIX="☀ ᴇʀʀɪᴀᴅ | "
CHANNEL_PREFIX="☼・"
REASON="Approved additive Erriad layout; original content and Noctavia preserved"
LAYOUT=(
    ("Hidden Library","kingdom lore & information",(
        ("kingdom-overview","text"),("atlas-of-erriad","text"),
        ("history-and-lore","forum"),("gods-and-religion","forum"),("life-in-erriad","forum"))),
    ("Field Guide","inhabitants",tuple((k,"forum") for k in (
        "races-and-species","bestiary","botany-and-wildlife","artifacts-and-relics",
        "companions-and-familiars","guilds-and-organizations","businesses-and-establishments"))),
    ("Nyscoria Crown","kingdom lore & information",tuple((k,"forum") for k in (
        "the-monarchy","the-royal-court","nobility","royal-decrees"))),
    ("Kingdom RP","kingdom rp",tuple((k,"forum") for k in (
        "sevencross","brightwater","gulf-of-fate","mount-olive","twilight-wilds","eryndel","wysteria",
        "nola-river","orchards-and-gardens","farmlands","sealed-seven-road","lost-isle"))+(("npc-encounters","text"),)),
)
SMALL_REVERSE=str.maketrans("ᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘQʀꜱᴛᴜᴠᴡxʏᴢ","abcdefghijklmnopqrstuvwxyz")
def normalized(s):
    return " ".join(unicodedata.normalize("NFKC",html.unescape(s)).translate(SMALL_REVERSE).casefold().replace("\u200b","").replace("\u200e","").replace("\u200f","").replace("＆","&").replace(" and "," & ").split())
def cats(raw):
    return sorted((x for x in raw if x.get("type")==4),key=lambda x:(int(x.get("position",0)),int(x["id"])))
def block_order(raw,noctavia_ids):
    ordered=[int(x["id"]) for x in cats(raw)]
    indices=[i for i,cid in enumerate(ordered) if cid in noctavia_ids]
    if len(indices)!=len(noctavia_ids) or not indices:raise P.ProtectedResource("Noctavia categories missing")
    if indices!=list(range(indices[0],len(ordered))):raise P.ProtectedResource("Noctavia is not a contiguous final category block")
    return ordered,indices[0]

async def signed_noctavia(g,client,W,raw):
    candidates=[c for c in raw if c.get("type")==0 and c.get("name")==W.CONTROL_NAME]
    if len(candidates)!=1:raise P.ProtectedResource("Noctavia registry missing or ambiguous")
    ch=await client.fetch_channel(int(candidates[0]["id"]))
    if ch.guild.id!=P.DESTINATION:raise P.ProtectedResource("wrong registry guild")
    async for m in ch.history(limit=100):
        if m.author.id!=client.user.id or m.content not in (W.CONTROL_MARK+"pending",W.CONTROL_MARK+"complete"):continue
        if len(m.attachments)!=1 or m.attachments[0].filename!=W.FILENAME:raise P.ProtectedResource("invalid receipt")
        r,data=W.unpack(await m.attachments[0].read(),require_complete=False)
        if data["control"]!=ch.id or r.owned.get(ch.id)!={"kind":"channel","parent":ch.category_id}:
            raise P.ProtectedResource("receipt parent mismatch")
        protected=frozenset(int(x) for section in ("channels","roles") for x in data["baseline"][section])
        if protected!=r.protected:raise P.ProtectedResource("signed baseline mismatch")
        return r,data
    raise P.ProtectedResource("Noctavia receipt unavailable")

def source_matches(categories,suffix):
    return [c for c in categories if normalized(c["name"]).endswith(suffix)
            and (suffix=="kingdom rp" or "fantasy" in normalized(c["name"]) or normalized(c["name"])==suffix)]
def choose_source(old_categories,original_categories,suffix):
    current=source_matches(old_categories,suffix)
    if len(current)>1:raise P.ProtectedResource("ambiguous live permission source: "+suffix)
    if current:return current[0],"live"
    original=source_matches(original_categories,suffix)
    if len(original)>1:raise P.ProtectedResource("ambiguous signed permission source: "+suffix)
    if original:return original[0],"signed original snapshot"
    # A removed or renamed legacy category is not authorization to copy a
    # broader role gate. Start empty replacement areas private to known staff.
    return None,"staff-only fallback; original permission source unavailable"

def fallback_staff_acl(g,client,W,roles):
    def row(rid,kind,**flags):
        ow=discord.PermissionOverwrite(**flags)
        allow,deny=ow.pair()
        return {"id":str(rid),"type":kind,"allow":str(allow.value),"deny":str(deny.value)}
    flags=dict(view_channel=True,read_message_history=True,send_messages=True,
               send_messages_in_threads=True,create_public_threads=True)
    result=[row(g.id,0,view_channel=False),
            row(client.user.id,1,**flags,embed_links=True,attach_files=True,manage_threads=True)]
    # Same live-audited moderator allowlist as the Noctavia import.
    for role in W.A.staff_roles(roles):
        if role.id!=g.id and not role.permissions.administrator:
            result.append(row(role.id,0,**flags))
    return result

async def preview(g,client,W):
    if g.id!=P.DESTINATION:raise P.ProtectedResource("wrong guild")
    raw=await g._state.http.get_all_guild_channels(g.id)
    roles=await g.fetch_roles()
    baseline=W.A.snapshot_channels(raw,roles)
    r,receipt=await signed_noctavia(g,client,W,raw)
    original_categories=[c for c in receipt["baseline"]["channels"].values() if c.get("type")==4]
    current_role_ids={r.id for r in roles}
    noctavia_ids={cid for cid,rec in r.owned.items() if rec["kind"]=="category"}
    old_order,insert_at=block_order(raw,noctavia_ids)
    old_categories=[c for c in cats(raw) if int(c["id"]) not in noctavia_ids]
    if "COMMUNITY" not in g.features:raise P.ProtectedResource("forum creation requires Community")
    perm=(await g.fetch_member(client.user.id)).guild_permissions
    if not perm.manage_channels:raise P.ProtectedResource("bot lacks channel management")
    planned=[]
    for title,suffix,items in LAYOUT:
        name=PREFIX+title
        # The already-existing Kingdom RP category may intentionally have the
        # exact requested title. Keep it and create a separately owned copy.
        matches=[c for c in old_categories if c["name"].casefold()==name.casefold()]
        source,origin=choose_source(old_categories,original_categories,suffix)
        if matches and (title!="Kingdom RP" or len(matches)!=1 or source is None or matches[0]["id"]!=source["id"]):
            raise P.ProtectedResource("matching new category already exists; never duplicate blindly: "+name)
        prior_acl=source.get("permission_overwrites",[]) if source is not None else fallback_staff_acl(g,client,W,roles)
        omitted=[str(x["id"]) for x in prior_acl if int(x["type"])==0 and int(x["id"]) not in current_role_ids]
        acl=sorted((x for x in prior_acl if str(x["id"]) not in omitted),key=lambda x:(str(x["type"]),str(x["id"])))
        planned.append({"name":name,"permission_source":{"id":int(source["id"]) if source is not None else None,"name":source["name"] if source is not None else "Verified staff only","origin":origin,"omitted_deleted_role_overwrites":omitted},
                        "overwrites":acl,"channels":[{"name":CHANNEL_PREFIX+key,"type":kind} for key,kind in items]})
    count=len(planned)+sum(len(x["channels"]) for x in planned)
    if len(raw)+count>500:raise P.ProtectedResource("channel limit")
    return baseline,{"version":1,"guild":g.id,"baseline":P.digest(baseline),"categories":planned,
                     "new_channel_objects":count,"existing_order":old_order,"insert_at":insert_at,
                     "noctavia_categories":sorted(noctavia_ids)}

async def resolve_overwrites(g,rows):
    roles={r.id:r for r in await g.fetch_roles()}
    out={}
    for row in rows:
        rid=int(row["id"])
        if int(row["type"])==0:
            target=roles.get(rid)
            if target is None:raise P.ProtectedResource("legacy role overwrite is unresolved")
        elif int(row["type"])==1:
            target=g.get_member(rid) or await g.fetch_member(rid)
        else:raise P.ProtectedResource("unsupported overwrite type")
        out[target]=discord.PermissionOverwrite.from_pair(discord.Permissions(int(row["allow"])),discord.Permissions(int(row["deny"])))
    return out

def acl_fingerprint(rows):
    return sorted((int(x["id"]),int(x["type"]),int(x["allow"]),int(x["deny"])) for x in rows)
def expected_order(plan,newids):
    at=plan["insert_at"]
    old=plan["existing_order"]
    if len(newids)!=len(plan["categories"]) or len(set(newids))!=len(newids) or set(old)&set(newids):
        raise P.ProtectedResource("new category ownership collision")
    return old[:at]+list(newids)+old[at:]
def placement_payload(plan,newids,raw):
    order=expected_order(plan,newids)
    noctavia=set(plan["noctavia_categories"])
    first=next(c for c in cats(raw) if int(c["id"]) in noctavia)
    first_pos=int(first["position"])
    return [{"id":cid,"position":first_pos+i} for i,cid in enumerate(newids)],order

async def create(g,client,W,actor,approval):
    if g.id!=P.DESTINATION or not await W.A.may_import(g,actor):raise P.ProtectedResource("Erriad authorized staff only")
    baseline,plan=await preview(g,client,W)
    if not hmac.compare_digest(P.digest(plan),approval):raise P.ProtectedResource("reviewed preview changed")
    protected={int(x) for section in ("channels","roles") for x in baseline[section]}
    created={}
    newcats=[]
    def record(obj,kind,parent=None):
        if obj.guild.id!=P.DESTINATION or obj.id in protected or obj.id in created:
            raise P.ProtectedResource("creation returned unexpected ID")
        if parent is not None and obj.category_id!=parent:raise P.ProtectedResource("creation returned wrong parent")
        created[obj.id]={"kind":kind,"parent":parent,"name":obj.name}
        print("ERRIAD LAYOUT CREATED",obj.id,kind,obj.name,"parent",parent,flush=True)
    # Resolve all permissions before any creation. No old roles are edited.
    acls=[await resolve_overwrites(g,row["overwrites"]) for row in plan["categories"]]
    print("ERRIAD LAYOUT STARTED",P.digest(plan),"actor",actor,flush=True)
    for cat_spec,acl in zip(plan["categories"],acls):
        cat=await g.create_category(cat_spec["name"],overwrites=acl,reason=REASON)
        record(cat,"category")
        newcats.append(cat.id)
        for spec in cat_spec["channels"]:
            kw={"name":spec["name"],"category":cat,"overwrites":acl,"reason":REASON}
            if spec["type"]=="forum":ch=await g.create_forum(**kw,default_layout=discord.ForumLayoutType.list_view)
            else:ch=await g.create_text_channel(**kw)
            record(ch,spec["type"],cat.id)
    # Verify original configuration and all new IDs/types/permissions before
    # placement. No message creation, message editing, or deletion methods exist.
    raw=await g._state.http.get_all_guild_channels(g.id)
    P.verify_protected(baseline,W.A.snapshot_channels(raw,await g.fetch_roles()))
    current={int(c["id"]):c for c in raw}
    for cat_id,cat_spec in zip(newcats,plan["categories"]):
        expected_acl=acl_fingerprint(cat_spec["overwrites"])
        actual=current[cat_id]
        if actual["type"]!=4 or actual["name"]!=cat_spec["name"] or acl_fingerprint(actual.get("permission_overwrites",[]))!=expected_acl:
            raise P.ProtectedResource("category readback differs")
        children={r["name"]:cid for cid,r in created.items() if r["parent"]==cat_id}
        for spec in cat_spec["channels"]:
            ch=current[children[spec["name"]]]
            if int(ch["parent_id"])!=cat_id or ch["type"]!=(15 if spec["type"]=="forum" else 0) or acl_fingerprint(ch.get("permission_overwrites",[]))!=expected_acl:
                raise P.ProtectedResource("channel readback differs")
    payload,desired=placement_payload(plan,newcats,raw)
    # The bulk request targets only new categories; old Erriad and Noctavia
    # remain in their original relative order.
    if any(x["id"] not in created or created[x["id"]]["kind"]!="category" for x in payload):
        raise P.ProtectedResource("unsafe placement target")
    await g._state.http.bulk_channel_update(g.id,payload,reason=REASON)
    fresh=await g._state.http.get_all_guild_channels(g.id)
    P.verify_protected(baseline,W.A.snapshot_channels(fresh,await g.fetch_roles()))
    if [int(x["id"]) for x in cats(fresh)]!=desired:raise P.ProtectedResource("placement not verified; preserve all channels and review manually")
    print("ERRIAD LAYOUT COMPLETE",len(created),"created; existing content and order verified; no deletions",flush=True)
    return created

async def register(client,W):
    target=discord.Object(id=P.DESTINATION)
    @app_commands.command(name="erriad-layout-preview",description="Preview Lana's new additive Erriad categories without changing existing channels")
    @app_commands.default_permissions(manage_messages=True)
    async def preview_command(i:discord.Interaction):
        if i.guild_id!=P.DESTINATION or i.guild is None:return await i.response.send_message("Wrong server.",ephemeral=True)
        await i.response.defer(ephemeral=True,thinking=True)
        try:
            if not await W.A.may_import(i.guild,i.user.id):raise P.ProtectedResource("authorized Erriad staff only")
            _,plan=await preview(i.guild,client,W)
            print("ERRIAD LAYOUT PREVIEW",len(plan["categories"]),plan["new_channel_objects"],"no writes",P.digest(plan),flush=True)
            detail="\n".join(f"• {c['name']} — {len(c['channels'])} channels; permissions from {c['permission_source']['name']} ({c['permission_source']['origin']})" for c in plan["categories"])
            await i.followup.send("**Create-only preview; nothing changed.**\n"+detail+
                "\nThe four new categories will sit below existing Erriad and above Noctavia. Originals remain in place; no message transfers. "+
                "Any staff-only fallback category remains hidden from ordinary members until staff explicitly set permissions on that new category. "+
                "New Twilight Wilds and Brightwater are empty forums; their original RP remains untouched.\nApproval digest: `"+P.digest(plan)+"`\nUse /erriad-layout-create with this digest.",
                file=discord.File(io.BytesIO(P.canonical(plan)),filename="Erriad-New-Layout-Preview.json"),ephemeral=True)
        except Exception as e:
            print("ERRIAD LAYOUT PREVIEW BLOCKED",type(e).__name__,str(e),flush=True)
            await i.followup.send("Read-only preview blocked: "+str(e)+"; no writes.",ephemeral=True)
    @app_commands.command(name="erriad-layout-create",description="Create separately approved Erriad layout; never delete or rename originals")
    @app_commands.default_permissions(manage_messages=True)
    async def create_command(i:discord.Interaction,approval_digest:str):
        if i.guild_id!=P.DESTINATION or i.guild is None:return await i.response.send_message("Wrong server.",ephemeral=True)
        await i.response.defer(ephemeral=True,thinking=True)
        if W.LOCK.locked():return await i.followup.send("Another operation is running; do not retry yet.",ephemeral=True)
        async with W.LOCK:
            try:
                result=await create(i.guild,client,W,i.user.id,approval_digest.strip())
                await i.followup.send(f"Created {len(result)} new category/channel objects. Existing Erriad and Noctavia verified unchanged.",ephemeral=True)
            except Exception as e:
                print("ERRIAD LAYOUT STOPPED",type(e).__name__,str(e),flush=True)
                await i.followup.send("Stopped safely: "+str(e)+". No deletion performed. If some new channels exist, do not retry before reviewing.",ephemeral=True)
    client.tree.add_command(preview_command,guild=target)
    client.tree.add_command(create_command,guild=target)
    print("ERRIAD LAYOUT COMMANDS REGISTERED; no automatic creation",flush=True)

