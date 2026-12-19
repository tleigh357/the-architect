"""Lana's create-only Erriad scaffold. No rename, delete, conversion, or message API writes."""
import io
import asyncio
import base64
from pathlib import Path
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


# Exact category IDs returned by the approved 33-object creation at 04:01 UTC.
# This recovery can never adopt similarly named pre-existing server resources.
RECOVERY_CATEGORIES=(1583333238103875624,1583333249231364126,1583333260283617362,1583333268324090017)
RECOVERY_CHILDREN=(
    (1583333239173681233,1583333240889016401,1583333243682562108,1583333246798663750,1583333248249892926),
    (1583333250569609256,1583333251357868214,1583333252771483648,1583333254025707632,1583333255443120288,1583333256764334212,1583333258412695675),
    (1583333261801820220,1583333263773016175,1583333265560051794,1583333267149422642),
    (1583333270513524749,1583333272887500832,1583333274984390728,1583333276389474315,1583333277840965764,1583333281490014238,1583333282613956659,1583333286292226222,1583333287848575013,1583333288993628200,1583333290147057664,1583333291216343203,1583333298439196743),
)

def before_order(ordered,cid,anchor):
    if cid==anchor or cid not in ordered or anchor not in ordered:
        raise P.ProtectedResource("invalid placement anchor")
    new=[x for x in ordered if x!=cid]
    new.insert(new.index(anchor),cid)
    return new

async def finish_placement(g,client,W,actor):
    if g.id!=P.DESTINATION or not await W.A.may_import(g,actor):
        raise P.ProtectedResource("Erriad authorized staff only")
    newids=RECOVERY_CATEGORIES
    newset=set(newids)
    raw=await g._state.http.get_all_guild_channels(g.id)
    registry,_=await signed_noctavia(g,client,W,raw)
    noc={cid for cid,rec in registry.owned.items() if rec["kind"]=="category"}
    if not registry.complete or newset & (noc|set(registry.protected)):
        raise P.ProtectedResource("signed Noctavia registry does not authorize this placement")
    live={int(c["id"]):c for c in raw}
    for cid,children,(title,_,specs) in zip(newids,RECOVERY_CHILDREN,LAYOUT):
        c=live.get(cid)
        if not c or c["type"]!=4 or c["name"]!=PREFIX+title or len(children)!=len(specs):
            raise P.ProtectedResource("approved new category missing or renamed")
        for child_id,(key,kind) in zip(children,specs):
            ch=live.get(child_id)
            if not ch or int(ch.get("parent_id") or 0)!=cid or ch["type"]!=(15 if kind=="forum" else 0) or ch["name"]!=CHANNEL_PREFIX+key:
                raise P.ProtectedResource("approved new channel missing, moved, or renamed")
    old,at=block_order([c for c in raw if int(c["id"]) not in newset],noc)
    desired=old[:at]+list(newids)+old[at:]
    baseline=W.A.snapshot_channels(raw,await g.fetch_roles())
    protected=W.protected_only(baseline,newset)
    async def check():
        fresh=await g._state.http.get_all_guild_channels(g.id)
        snapshot=W.A.snapshot_channels(fresh,await g.fetch_roles())
        P.verify_protected(protected,snapshot)
        # The only permitted configuration difference is the relative position
        # of the four audited new categories. Check their properties as well.
        if set(snapshot["channels"])!=set(baseline["channels"]) or set(snapshot["roles"])!=set(baseline["roles"]):
            raise P.ProtectedResource("server membership of resources changed")
        for cid in newids:
            if snapshot["channels"].get(str(cid))!=baseline["channels"].get(str(cid)):
                raise P.ProtectedResource("new category configuration changed")
        return fresh
    print("ERRIAD LAYOUT FINISH START",actor,"current",[(int(c["id"]),c["position"]) for c in cats(raw)],"desired",desired,flush=True)
    anchor=old[at]
    # Each request targets precisely one newly created category, never the
    # existing anchor. Re-read because Discord renumbers category positions.
    for cid in reversed(newids):
        attempted=set()
        for _ in range(3):
            ordered=[int(c["id"]) for c in cats(raw)]
            goal=before_order(ordered,cid,anchor)
            if ordered==goal:break
            live={int(c["id"]):c for c in raw}
            ap=int(live[anchor]["position"])
            index=goal.index(cid)
            adjusted=ap-(1 if ordered.index(cid)<ordered.index(anchor) else 0)
            candidates=(adjusted,index,ap-1,ap)
            position=next((pos for pos in candidates if pos>=0 and pos not in attempted),None)
            if position is None:break
            attempted.add(position)
            await g._state.http.bulk_channel_update(g.id,[{"id":cid,"position":position}],reason=REASON)
            raw=await check()
            print("ERRIAD LAYOUT FINISH MOVED",cid,position,"order",[(int(c["id"]),c["position"]) for c in cats(raw)],flush=True)
        ordered=[int(c["id"]) for c in cats(raw)]
        if ordered!=before_order(ordered,cid,anchor):
            raise P.ProtectedResource("Discord did not place the new category immediately above its anchor; no originals edited")
        anchor=cid
    fresh=await check()
    if [int(c["id"]) for c in cats(fresh)]!=desired:
        raise P.ProtectedResource("final order not verified; no originals edited")
    print("ERRIAD LAYOUT FINISH COMPLETE 4 categories, 29 channels verified; existing server preserved",flush=True)
    return len(newids)


# Lana's arrowed forum posts. Fixed to the audited new Erriad forum IDs,
# never the old/original forums or the Noctavia expansion.
FORUM_POSTS=(
    (1583333243682562108,"history-and-lore",("Origins of Erriad","Historical Timeline","Historical Events","The Fall of Draconia","Myths & Legends","Origins of Magic")),
    (1583333246798663750,"gods-and-religion",("Gods & Deities","Religious Beliefs","Worship & Rituals","Sacred Places")),
    (1583333248249892926,"life-in-erriad",("Daily Life","Culture & Traditions","Laws & Punishments","Social Classes","Education & Languages","Medicine & Healing","Fashion & Architecture","Food & Cuisine","Holidays & Celebrations","Calendar & Seasons","Travel & Transportation","Time Travel")),
    (1583333261801820220,"the-monarchy",("House Nyscoria","Royal Family","Line of Succession","Royal History")),
    (1583333263773016175,"the-royal-court",("Royal Council","Royal Military","Court Appointments","Available Positions","Court Etiquette")),
    (1583333265560051794,"nobility",("Noble Hierarchy","Noble Houses","Titles & Privileges")),
    (1583333267149422642,"royal-decrees",("Royal Announcements","Royal Appointments","Changes to Kingdom Laws")),
    (1583333270513524749,"sevencross",("The Ruby Flame","Marketplace","Blacksmith's Forge","Apothecary","Village Square","Private Residences","Village Outskirts")),
    (1583333272887500832,"brightwater",("Harbor & Docks","Marketplace","Taverns & Inns","Beaches","Private Residences")),
    (1583333274984390728,"gulf-of-fate",("Harbor & Docks","Lighthouse","Marketplace","Coastal Outskirts")),
    (1583333276389474315,"mount-olive",("Dwarven Cities","Dragon Holds","Mountain Passes","Waterfall of the First God")),
    (1583333277840965764,"twilight-wilds",("Woodland Trails","Iyana's Woodland Retreat","Melaria's Birch Grove","Caves & Caverns","Uncharted Wilderness")),
    (1583333281490014238,"eryndel",("Elven Village","Tree Dwellings","Woodland Bridges","Waterfalls")),
    (1583333282613956659,"wysteria",("Fae Meadows","Flowering Woodlands","Fae Residences")),
)
def post_title_key(name):
    return unicodedata.normalize("NFKC",name).strip().casefold()

async def thread_inventory(g,forums):
    # Fresh active index plus a complete public archived listing for these
    # specific forums. A matching existing title is retained, never rewritten.
    result={f.id:{} for f in forums}
    for t in await g.active_threads():
        if t.parent_id in result:
            result[t.parent_id][t.id]=t
    for f in forums:
        async for t in f.archived_threads(limit=None):
            if t.parent_id!=f.id:raise P.ProtectedResource("forum archive returned foreign parent")
            result[f.id][t.id]=t
    return {fid:{post_title_key(t.name) for t in entries.values()} for fid,entries in result.items()}

async def publish_forum_posts(g,client,W,actor):
    if g.id!=P.DESTINATION or not await W.A.may_import(g,actor):
        raise P.ProtectedResource("Erriad authorized staff only")
    raw=await g._state.http.get_all_guild_channels(g.id)
    registry,_=await signed_noctavia(g,client,W,raw)
    if not registry.complete:raise P.ProtectedResource("Noctavia receipt is incomplete")
    baseline=W.A.snapshot_channels(raw,await g.fetch_roles())
    live={int(c["id"]):c for c in raw}
    approved={}
    for cat_id,children,(_,_,specs) in zip(RECOVERY_CATEGORIES,RECOVERY_CHILDREN,LAYOUT):
        for child,(key,kind) in zip(children,specs):
            if kind=="forum":approved[child]=(cat_id,key)
    targets=[]
    member=await g.fetch_member(client.user.id)
    for fid,key,names in FORUM_POSTS:
        match=approved.get(fid)
        if not match or match[1]!=key or fid in registry.owned or fid in registry.protected:
            raise P.ProtectedResource("forum is outside the approved Erriad creation")
        parent=match[0]
        channel=live.get(fid)
        if not channel or channel["type"]!=15 or int(channel.get("parent_id") or 0)!=parent or channel["name"]!=CHANNEL_PREFIX+key:
            raise P.ProtectedResource("approved forum missing, renamed or moved: "+key)
        forum=await client.fetch_channel(fid)
        if not isinstance(forum,discord.ForumChannel) or forum.guild.id!=g.id or forum.category_id!=parent:
            raise P.ProtectedResource("forum identity differs")
        permissions=forum.permissions_for(member)
        if not (permissions.view_channel and permissions.read_message_history and permissions.send_messages):
            raise P.ProtectedResource("bot cannot create forum posts: "+key)
        if getattr(forum.flags,"require_tag",False):
            raise P.ProtectedResource("staff enabled required tags; review "+key)
        targets.append((forum,key,names))
    forums=[f for f,_,_ in targets]
    existing=await thread_inventory(g,forums)
    total=sum(len(names) for _,_,names in targets)
    created=0; skipped=0
    print("ERRIAD FORUM POSTS START",actor,"total",total,"forums",len(forums),flush=True)
    for forum,key,names in targets:
        for name in names:
            k=post_title_key(name)
            # Also look at the live gateway cache for posts staff may have
            # created after the initial index. Never modify existing threads.
            if k in existing[forum.id] or any(post_title_key(t.name)==k for t in forum.threads):
                skipped+=1
                continue
            content=("Use this post for in-character scenes at this location. Coordinate with other writers before joining an ongoing scene."
                     if forum.category_id==RECOVERY_CATEGORIES[3] else
                     "Reserved for approved Erriad lore and reference material. Add the relevant information here.")
            result=await forum.create_thread(name=name,content=content,allowed_mentions=discord.AllowedMentions.none(),reason="Approved Erriad forum starter posts; additions only",auto_archive_duration=10080)
            thread=result.thread
            if thread.guild.id!=g.id or thread.parent_id!=forum.id or thread.name!=name or result.message.author.id!=client.user.id:
                raise P.ProtectedResource("new forum post readback differs")
            existing[forum.id].add(k);created+=1
            print("ERRIAD FORUM POST CREATED",thread.id,"parent",forum.id,name,flush=True)
    unseen=await thread_inventory(g,forums)
    for forum,key,names in targets:
        if any(post_title_key(n) not in unseen[forum.id] for n in names):
            raise P.ProtectedResource("forum post verification incomplete: "+key)
    P.verify_protected(baseline,W.A.snapshot_channels(await g._state.http.get_all_guild_channels(g.id),await g.fetch_roles()))
    print("ERRIAD FORUM POSTS COMPLETE",created,"created",skipped,"preserved",total,"verified; no originals modified",flush=True)
    return created,skipped,total


SHARED_NAME="☀ ☾ | Shared Systems"
SHARED_CHANNELS=(
    ("currency-system","forum","Shared currency rules, denominations and exchange for Erriad and Noctavia."),
    ("combat-system","forum","Shared combat rules, mechanics and reference materials."),
    ("gold-balances","text","Staff-maintained character gold balances for both kingdoms."),
    ("transaction-log","text","Shared record of transactions and adjustments."),
    ("combat-ledger","text","Shared record of combat encounters and outcomes."),
)

def shared_name_matches(name):
    return normalized(name).endswith("shared systems")

def shared_anchor(raw,noctavia_ids):
    # The first live Noctavia category is the boundary; a later Noctavia
    # administration category may have been manually placed below Staff.
    ordered=cats(raw)
    ids=[int(c["id"]) for c in ordered]
    first=next((c for c in ordered if int(c["id"]) in noctavia_ids),None)
    if first is None:
        raise P.ProtectedResource("Noctavia boundary unavailable")
    at=ids.index(int(first["id"]))
    if not set(RECOVERY_CATEGORIES).issubset(ids[:at]):
        raise P.ProtectedResource("Erriad categories are not all above Noctavia; review before creating")
    return first

async def create_shared(g,client,W,actor,selected_roles):
    if g.id!=P.DESTINATION or not await W.A.may_import(g,actor):
        raise P.ProtectedResource("Equinox authorized staff only")
    raw=await g._state.http.get_all_guild_channels(g.id)
    roles=await g.fetch_roles()
    baseline=W.A.snapshot_channels(raw,roles)
    if any(c["type"]==4 and shared_name_matches(c["name"]) for c in raw):
        raise P.ProtectedResource("Shared Systems category already exists; no duplicates will be created")
    if len(raw)+1+len(SHARED_CHANNELS)>500:
        raise P.ProtectedResource("server channel limit")
    if "COMMUNITY" not in g.features:
        raise P.ProtectedResource("forum creation requires Community")
    if not (await g.fetch_member(client.user.id)).guild_permissions.manage_channels:
        raise P.ProtectedResource("bot lacks channel management")
    # New channels only. Leave existing roles, bot configurations, and
    # economic/combat channels untouched.
    rolemap={r.id:r for r in roles}
    selected_ids={r.id for r in selected_roles if r is not None}
    if any(rid not in rolemap or rid==g.id or rolemap[rid].managed for rid in selected_ids):
        raise P.ProtectedResource("select a current non-managed member role, not @everyone")
    acl=fallback_staff_acl(g,client,W,roles)
    # Members, if explicitly selected by staff, can read the shared reference
    # and ledgers. Staff and administrator access retain their posting rights.
    denied=discord.PermissionOverwrite(view_channel=False,send_messages=False,
        send_messages_in_threads=False,create_public_threads=False,create_private_threads=False)
    allow,deny=denied.pair()
    acl[0]={"id":str(g.id),"type":0,"allow":str(allow.value),"deny":str(deny.value)}
    existing_role_ids={int(row["id"]) for row in acl if int(row["type"])==0}
    for rid in sorted(selected_ids-existing_role_ids):
        allow,deny=discord.PermissionOverwrite(view_channel=True,read_message_history=True).pair()
        acl.append({"id":str(rid),"type":0,"allow":str(allow.value),"deny":str(deny.value)})
    expected_acl=acl_fingerprint(acl)
    overwrites=await resolve_overwrites(g,acl)
    protected_ids={int(k) for section in ("channels","roles") for k in baseline[section]}
    registry,_=await signed_noctavia(g,client,W,raw)
    if not registry.complete:raise P.ProtectedResource("Noctavia boundary is not complete")
    anchor=shared_anchor(raw,{cid for cid,record in registry.owned.items() if record["kind"]=="category"})
    position=max((int(c["position"]) for c in cats(raw)),default=-1)+1
    print("SHARED SYSTEMS STARTED",actor,"reader roles",sorted(selected_ids),flush=True)
    category=await g.create_category(name=SHARED_NAME,position=position,overwrites=overwrites,reason="Approved new Shared Systems category; additions only")
    if category.guild.id!=g.id or category.id in protected_ids:raise P.ProtectedResource("unexpected category creation result")
    made={category.id:("category",SHARED_NAME)}
    print("SHARED SYSTEMS CREATED",category.id,"category",category.name,flush=True)
    for name,kind,topic in SHARED_CHANNELS:
        kwargs=dict(name=name,category=category,topic=topic,overwrites=overwrites,reason="Approved new Shared Systems channel; additions only")
        if kind=="forum":ch=await g.create_forum(**kwargs,default_layout=discord.ForumLayoutType.list_view)
        else:ch=await g.create_text_channel(**kwargs)
        if ch.guild.id!=g.id or ch.category_id!=category.id or ch.id in protected_ids or ch.id in made:
            raise P.ProtectedResource("unexpected new channel result")
        made[ch.id]=(kind,name)
        print("SHARED SYSTEMS CREATED",ch.id,kind,name,flush=True)
    async def verify():
        fresh=await g._state.http.get_all_guild_channels(g.id)
        P.verify_protected(baseline,W.A.snapshot_channels(fresh,await g.fetch_roles()))
        current={int(c["id"]):c for c in fresh}
        for cid,(kind,name) in made.items():
            c=current.get(cid)
            if not c or c["name"]!=name or c["type"]!={"category":4,"forum":15,"text":0}[kind] or acl_fingerprint(c.get("permission_overwrites",[]))!=expected_acl:
                raise P.ProtectedResource("new Shared Systems resource readback differs")
            if kind!="category" and int(c.get("parent_id") or 0)!=category.id:
                raise P.ProtectedResource("new channel parent differs")
        return fresh
    fresh=await verify()
    # Shared Systems belongs below Erriad and above the first Noctavia
    # category. Write only the newly created category ID; protect all others.
    placed=False
    if anchor is not None:
        anchor_id=int(anchor["id"])
        desired=before_order([int(c["id"]) for c in cats(fresh)],category.id,anchor_id)
        index=desired.index(category.id)
        rawcats={int(c["id"]):c for c in cats(fresh)}
        candidates=([int(rawcats[desired[index-1]]["position"])] if index else [])+[int(rawcats[anchor_id]["position"])-1,index,int(rawcats[anchor_id]["position"])]
        for pos in dict.fromkeys(candidates):
            if [int(c["id"]) for c in cats(fresh)]==desired:break
            if pos<0:continue
            await g._state.http.bulk_channel_update(g.id,[{"id":category.id,"position":pos}],reason="Position only the new Shared Systems category")
            fresh=await verify()
        placed=[int(c["id"]) for c in cats(fresh)]==desired
    print("SHARED SYSTEMS COMPLETE",category.id,"five channels verified; between kingdoms",placed,"original server preserved",flush=True)
    return category.id,placed,len(selected_ids)


# Explicitly approved consolidation of the already-completed Noctavia
# expansion. This separate workflow never adopts names as proof of ownership,
# never deletes a text/forum/thread/message/role, and leaves Erriad untouched.
CONDENSE_GROUPS={
    "Royal Library":("Chronicles",),
    "Field Guide":("Guilds & Organizations",),
    "Sacred Crown":("High Sanctum","Royal Guard","Ancient Houses"),
    "Inhabitants":(),
    "Crownlands":("Outlying Lands","Behind the Veil"),
    "Administration":(),
}
CONDENSE_PREFIX="☾ ɴᴏᴄᴛᴀᴠɪᴀ | "
CONDENSE_REASON="Staff-approved Noctavia category consolidation; preserve channels, messages and permissions"

def category_key(name):
    norm=normalized(name)
    if "noctavia" not in norm:return None
    suffix=norm.rsplit("|",1)[-1].strip()
    known=set(CONDENSE_GROUPS)|{x for row in CONDENSE_GROUPS.values() for x in row}
    if suffix=="kingdom rp":return "Crownlands"
    return next((title for title in known if normalized(title)==suffix),None)

async def condense_preview(g,client,W):
    if g.id!=P.DESTINATION:raise P.ProtectedResource("wrong guild")
    raw=await g._state.http.get_all_guild_channels(g.id)
    roles=await g.fetch_roles()
    base=W.A.snapshot_channels(raw,roles)
    registry,data=await signed_noctavia(g,client,W,raw)
    if not registry.complete:raise P.ProtectedResource("Noctavia is not complete")
    live={int(c["id"]):c for c in raw}
    by_name={}
    for cid,record in registry.owned.items():
        if record["kind"]!="category":continue
        c=live.get(cid)
        if c is None:raise P.ProtectedResource("a registered category is missing; review before further changes")
        if c["type"]!=4:raise P.ProtectedResource("registered category type changed")
        k=category_key(c["name"])
        if k is None or k in by_name:raise P.ProtectedResource("registered category name is unfamiliar or ambiguous: "+c["name"])
        by_name[k]=cid
    retained=set(CONDENSE_GROUPS)
    retired={title for group in CONDENSE_GROUPS.values() for title in group}
    if set(by_name)==retained:raise P.ProtectedResource("Noctavia already has the six consolidated categories")
    if set(by_name)!=(retained|retired):raise P.ProtectedResource("category roster changed; no consolidation performed")
    parents={by_name[old]:by_name[dest] for dest,group in CONDENSE_GROUPS.items() for old in group}
    planned=[]
    # Sorted by intended destination, original category order, and current
    # local channel order. Every child of a retired category must be owned.
    category_order={int(c["id"]):i for i,c in enumerate(cats(raw))}
    def move_order(c):
        parent=int(c.get("parent_id") or 0)
        return (category_order.get(parent,0),int(c.get("position",0)),int(c["id"]))
    for c in sorted(raw,key=move_order):
        cid=int(c["id"]);parent=int(c.get("parent_id") or 0)
        if parent not in parents:continue
        record=registry.owned.get(cid)
        kind={0:"channel",15:"forum"}.get(c["type"])
        if kind is None or not record or record["kind"]!=kind:
            raise P.ProtectedResource("retiring category contains non-expansion content: "+c["name"]+"; move it manually before consolidating")
        if record["parent"] not in (parent,parents[parent]):
            raise P.ProtectedResource("signed channel parent differs: "+c["name"])
        planned.append({"id":cid,"name":c["name"],"kind":kind,"from":parent,"to":parents[parent]})
    royal=data["channel_ids"].get("royal-registry")
    c=live.get(royal)
    if royal is None or c is None or c["type"]!=0 or registry.owned.get(royal,{}).get("kind")!="channel":
        raise P.ProtectedResource("royal registry channel unavailable")
    royal_parent=int(c.get("parent_id") or 0)
    if royal_parent==by_name["Inhabitants"]:
        planned.append({"id":royal,"name":c["name"],"kind":"channel","from":royal_parent,"to":by_name["Sacred Crown"]})
    elif royal_parent!=by_name["Sacred Crown"]:
        raise P.ProtectedResource("royal registry is outside the approved categories")
    # Reconcile a previous interrupted approved move only if an authenticated
    # channel is already at exactly its designated destination.
    corrections=[]
    for cid,record in registry.owned.items():
        if record["kind"] not in ("channel","forum"):continue
        c=live.get(cid)
        if c is None:raise P.ProtectedResource("a registered Noctavia channel is missing")
        parent=int(c.get("parent_id") or 0)
        if parent==record["parent"]:continue
        target=parents.get(record["parent"])
        if cid==royal and record["parent"]==by_name["Inhabitants"]:target=by_name["Sacred Crown"]
        if parent!=target:raise P.ProtectedResource("unexpected manually moved channel: "+c["name"])
        corrections.append({"id":cid,"to":parent})
    if len({m["id"] for m in planned})!=len(planned):
        raise P.ProtectedResource("duplicate planned move")
    old_crown=by_name["Crownlands"]
    new_name=CONDENSE_PREFIX+"Kingdom RP"
    if any(c["type"]==4 and int(c["id"])!=old_crown and c["name"].casefold()==new_name.casefold() for c in raw):
        raise P.ProtectedResource("Kingdom RP category name is already in use")
    plan={"version":1,"guild":g.id,"baseline":P.digest(base),"registry":P.digest(data["registry"]),
          "retained":{new_name if k=="Crownlands" else live[by_name[k]]["name"]:by_name[k] for k in CONDENSE_GROUPS},
          "moves":planned,"reconcile":corrections,
          "rename":{"id":old_crown,"old":live[old_crown]["name"],"new":new_name},
          "retire":[{"id":by_name[k],"name":live[by_name[k]]["name"]} for k in sorted(retired)]}
    return base,plan,registry,data

async def condense_receipt(g,client,W,registry,data):
    # Keep the authenticated original baseline and role/channel ID maps. Only
    # the signed owned-parent records and empty category records can change.
    validated=P.Ownership(registry.guild_id,registry.protected,dict(registry.owned),True)
    control=await client.fetch_channel(data["control"])
    if control.guild.id!=g.id or validated.owned.get(control.id)!={"kind":"channel","parent":control.category_id}:
        raise P.ProtectedResource("control registry identity changed")
    content=W.pack(validated,data["baseline"],data["control"],data["role_ids"],data["channel_ids"],data["plan"])
    m=await control.send(content=W.CONTROL_MARK+"complete",file=discord.File(io.BytesIO(content),filename=W.FILENAME),allowed_mentions=discord.AllowedMentions.none())
    readback=await control.fetch_message(m.id)
    if readback.author.id!=client.user.id or len(readback.attachments)!=1 or await readback.attachments[0].read()!=content:
        raise P.ProtectedResource("updated signed ownership receipt not verified")

async def condense_execute(g,client,W,actor,approval):
    if g.id!=P.DESTINATION or not await W.A.may_import(g,actor):
        raise P.ProtectedResource("authorized Equinox staff only")
    base,plan,registry,data=await condense_preview(g,client,W)
    if not hmac.compare_digest(P.digest(plan),approval):
        raise P.ProtectedResource("reviewed consolidation changed; run a fresh preview")
    moving={m["id"] for m in plan["moves"]}
    retiring={c["id"] for c in plan["retire"]}
    rename=plan["rename"]
    changed=moving|retiring|{rename["id"]}
    if changed & registry.protected or not changed.issubset(registry.owned):
        raise P.ProtectedResource("non-expansion resource in write set")
    protected=W.protected_only(base,changed)
    expected={k:dict(v) for k,v in base["channels"].items()}
    async def check(raw=None):
        if raw is None:raw=await g._state.http.get_all_guild_channels(g.id)
        after=W.A.snapshot_channels(raw,await g.fetch_roles())
        P.verify_protected(protected,after)
        if after["channels"]!=expected or after["roles"]!=base["roles"]:
            raise P.ProtectedResource("channel/role configuration differs from the approved operation")
        return raw
    raw=await check()
    print("NOCTAVIA CONDENSE START",actor,"moves",len(moving),"empty categories to retire",len(retiring),P.digest(plan),flush=True)
    for item in plan["reconcile"]:
        registry.owned[item["id"]]["parent"]=item["to"]
    for item in plan["moves"]:
        cid=item["id"];dest=item["to"]
        registry.authorize(g.id,"edit",rid=cid,kind=item["kind"],parent=dest)
        if registry.owned.get(dest,{}).get("kind")!="category" or dest in retiring:
            raise P.ProtectedResource("invalid destination")
        current={int(c["id"]):c for c in raw}
        if int(current[cid].get("parent_id") or 0)!=item["from"]:
            raise P.ProtectedResource("channel was moved during consolidation")
        pos=max((int(c.get("position",0)) for c in raw if int(c.get("parent_id") or 0)==dest),default=-1)+1
        # Only the signed child is included in the position request.
        # Never synchronize it with the destination's different ACL.
        await g._state.http.bulk_channel_update(g.id,[{"id":cid,"parent_id":dest,"position":pos,"lock_permissions":False}],reason=CONDENSE_REASON)
        expected[str(cid)]["parent_id"]=str(dest)
        raw=await check()
        registry.owned[cid]["parent"]=dest
        print("NOCTAVIA CONDENSE MOVED",cid,item["name"],"to",dest,flush=True)
    if rename["old"]!=rename["new"]:
        registry.authorize(g.id,"edit",rid=rename["id"],kind="category")
        cat=await client.fetch_channel(rename["id"])
        if cat.guild.id!=g.id or not isinstance(cat,discord.CategoryChannel):raise P.ProtectedResource("category rename identity differs")
        await cat.edit(name=rename["new"],reason=CONDENSE_REASON)
        expected[str(rename["id"])]["name"]=rename["new"]
        raw=await check()
    # Persist the new parents before any category is retired, ensuring staff
    # editors can still identify the original forum/thread/channel IDs.
    await condense_receipt(g,client,W,registry,data)
    for row in plan["retire"]:
        cid=row["id"]
        raw=await check()
        rec=registry.owned.get(cid)
        current=next((c for c in raw if int(c["id"])==cid),None)
        if cid not in retiring or cid in registry.protected or rec!={"kind":"category","parent":None} or not current or current["type"]!=4:
            raise P.ProtectedResource("category retirement authorization differs")
        if any(int(c.get("parent_id") or 0)==cid for c in raw) or any(r.get("parent")==cid for r in registry.owned.values()):
            raise P.ProtectedResource("category is not empty: "+row["name"])
        category=await client.fetch_channel(cid)
        if not isinstance(category,discord.CategoryChannel) or category.guild.id!=g.id or category.id!=cid:
            raise P.ProtectedResource("retirement target is not the exact empty owned category")
        # Deliberately not a generic delete capability: only these seven
        # separately previewed, empty category containers may be retired.
        await category.delete(reason=CONDENSE_REASON)
        del expected[str(cid)]
        raw=await check()
        del registry.owned[cid]
        await condense_receipt(g,client,W,registry,data)
        print("NOCTAVIA CONDENSE RETIRED EMPTY CATEGORY",cid,row["name"],flush=True)
    raw=await check()
    actual={int(c["id"]) for c in raw if c["type"]==4 and registry.owned.get(int(c["id"]),{}).get("kind")=="category"}
    if actual!=set(plan["retained"].values()):raise P.ProtectedResource("six-category result not verified")
    print("NOCTAVIA CONDENSE COMPLETE",len(actual),"categories",len(moving),"channels moved",len(retiring),"empty categories retired; no content deleted",flush=True)
    return len(moving),len(retiring)


SPECIES_KEY="races-and-species"
SPECIES_TOPIC="The peoples of Noctavia: documented species, character creation and canon boundaries. Species mechanics and new lineages require staff review."
SPECIES_REASON="Staff-approved Noctavia species reference and Character Register link"
SPECIES_POSTS=(
    ("Start here · Species & character approval","Before you create a character",
     "Noctavia is home to peoples of many lineages. All thirteen species and lineage options in this forum are available for character creation without a separate species approval. Ordinary character-sheet review still applies. Illustrations are examples, not mandatory appearances or evidence of universal biological traits.\n\n"
     "**Magic and limitations**\nMagic is innate and finite. Training refines a gift already present from birth; it cannot grant magic to the ungifted. Healing cannot resurrect the dead. Necromancy is regulated by the High Sanctum. True resurrection is an extraordinary divine matter, not a character ability.\n\n"
     "**Approval**\nOnly unlisted species, new shared-universe mechanics, and extraordinary or nonstandard abilities require additional lore review. All listed species are available; character-sheet approval is separate."),
    ("Vampires","The Ancient Blood",
     "Vampiric lineages are prominent among the Ancient Houses and the royal aristocracy. Their long lives shape inheritance, diplomacy, household traditions and nocturnal court life. Their power is checked by the Crown, the High Sanctum and the law; noble privilege is neither universal nor unlimited.\n\n"
     "**Character considerations**\nConsider your house, estate, occupation, ties to mortals, and responsibilities to the realm. Claim a royal dignity only through the Sacred Twelve registry.\n\n"
     "**Unresolved shared canon**\nExact lifespan, feeding, sunlight vulnerability, transformation, reproduction, lineage transmission and species-specific abilities remain open to administrative agreement. No such traits are automatically granted."),
    ("Humans","The Mortal Estate",
     "Human citizens sustain Noctavian agriculture, trade, craftsmanship, scholarship, medicine and military service. Humans may also belong to the peerage or clergy; mortal birth does not confine a character to common labor.\n\n"
     "**Character considerations**\nChoose an occupation, household, guild, parish or independent livelihood. Magic is not presumed: any gift must be innate, finite and reviewed."),
    ("Elves","Elven Lineages",
     "Elves are documented among the diverse citizens of Noctavia's chartered boroughs. They may participate in civic, commercial and scholarly life according to their individual background and lawful station.\n\n"
     "**Canon boundary**\nSpecific origins, lifespan, racial magic, physiology and cultural subdivisions have not been established in Noctavian canon. Submit proposed traits for review; do not assume another world's elven rules apply."),
    ("Dwarves","Dwarven Lineages",
     "Dwarves are documented among Noctavia's urban peoples, where citizenship and guild standing are secured by civic oaths. A dwarven character need not be defined by a particular trade or profession.\n\n"
     "**Canon boundary**\nAncestral homelands, lifespan, physiology, magical traits and clan traditions remain open to approved development. Do not assume another realm's species rules."),
    ("Mixed Lineages","Kin of More Than One Lineage",
     "Mixed-lineage citizens and nobles are recognized in Noctavian society. Family connections, household obligations and social standing are individual matters, not predetermined by ancestry.\n\n"
     "**Canon boundary**\nHybrid inheritance, fertility, lifespan, manifestation of magic and combinations of powers are not automatic. Submit the proposed parentage and mechanics for staff review, especially where vampiric biology or Erriad continuity is involved."),
    ("Dhampirs","The Children of Two Lineages",
     "Dhampirs are recognized as people of combined mortal and vampiric ancestry. Some make their homes among the Ancient Houses, while others live independently in the chartered boroughs and villages. A dhampir's background does not determine allegiance, rank, temperament or livelihood.\n\n"
     "**Appearance & culture**\nIndividuals may display a mixture of mortal and vampiric features; appearances vary. They are not a separate social estate and are subject to the same laws as other citizens.\n\n"
     "**Character creation**\nAvailable for play. Precise inheritance, feeding, lifespan, transformation and vampiric physiology remain unresolved in shared canon; no automatic supernatural advantage or immunity."),
    ("Lycanthropes","The Peoples of the Wild",
     "Lycanthropes are a shapeshifting people associated particularly with the forests of Ostrahn and the highland settlements. Some live in close-knit rural families; others serve as travelers, traders, foresters or citizens of the boroughs.\n\n"
     "**Appearance & culture**\nAnimal-associated features may be visible in certain forms. Their customs vary by settlement and family; they are not inherently violent or governed by a single pack hierarchy.\n\n"
     "**Character creation**\nAvailable for play. Shapeshifting is part of this species concept, but its triggers, forms, limits, costs and precise inheritance must fit the shared magic and combat rules. No forced transformation of another player character."),
    ("Fae","The Kin of the Wood",
     "Fae dwell among old groves, secluded valleys and woodland sanctuaries. Their communities possess varied customs, from small rural households to travelers and artisans living alongside other peoples. Their appearance and manners vary widely.\n\n"
     "**Appearance & culture**\nPointed ears, unusual natural coloring or other delicate woodland features may appear in an individual. Fae are not inherently deceptive, immortal or bound to a single court.\n\n"
     "**Character creation**\nAvailable for play. Innate gifts are finite; glamour, bargains, curses, flight, and any other extraordinary ability are not universal or automatically granted. Respect Erriad's established fae canon."),
    ("Merefolk","The Peoples of the Waters",
     "Merefolk are amphibious inhabitants of Noctavia's lakes, river estuaries and the Coast of Merault. Their livelihoods may include fishing, shipwork, navigation, craft and trade with shoreline settlements.\n\n"
     "**Appearance & culture**\nAquatic adaptations such as gill-like markings, finned ears, webbed digits or patches of scales may distinguish individuals. Family customs, occupations and affiliations vary.\n\n"
     "**Character creation**\nAvailable for play. The amphibious character concept is established locally; exact breathing tolerances, depth, endurance and physiology are not fixed. Aquatic adaptation does not confer magical control of water."),
    ("Mothkin","The Night Weavers",
     "Mothkin are nocturnal humanoids known for their velvety moth-like wings, delicate antennae and affinity for the evening hours. Some communities have developed traditions of weaving, embroidery, dyeing and textile trade; individuals may pursue any lawful calling.\n\n"
     "**Appearance & culture**\nWings, patterns and coloration vary greatly. The lantern-lit boroughs and sheltered woodland villages are among the settings where these people may be encountered.\n\n"
     "**Character creation**\nAvailable for play. The appearance is established; sustained flight, enhanced senses and other extraordinary traits are not automatic. No universal magic, lifespan or involuntary compulsions are assumed."),
    ("Rookfolk","The Keepers of the High Roads",
     "Rookfolk are corvid-like humanoids with dark feathering and avian features. Some communities make their homes near highland routes and remote settlements, where local traditions include roadkeeping, cartography, correspondence and hospitality to travelers.\n\n"
     "**Appearance & culture**\nPlumage, stature and facial features vary. The name reflects their appearance, not a uniform temperament. A rookfolk character may inhabit any Noctavian estate, pursue any lawful occupation and form their own allegiances.\n\n"
     "**Character creation**\nAvailable for play. Flight, superior senses, supernatural mimicry and other extraordinary abilities are not assumed. Precise biological limits remain open."),
    ("Stonefolk","The Peoples of the Mountain",
     "Stonefolk are mountain-dwelling humanoids distinguished by mineral-like skin, often associated with the Dravennic Range and its sheltered highland communities. Many traditions concern masonry, stonecraft and the preservation of mountain roads, but no occupation is compulsory.\n\n"
     "**Appearance & culture**\nSkin may resemble slate, granite or other natural stone in texture and coloration. Individuals remain living people, not constructs or animated statues.\n\n"
     "**Character creation**\nAvailable for play. Mineral-like appearance is not invulnerability, immunity to injury or innate geomancy. Exact physiology, lifespans and extraordinary traits are not fixed."),
    ("Fiends","The People of Infernal Ancestry",
     "Fiends are people of infernal ancestry. Their origins may be interpreted differently by families, theologians and foreign chroniclers, yet ancestry alone does not establish guilt, allegiance or moral character. Individuals may live and work in Noctavia under its ordinary laws.\n\n"
     "**Appearance & culture**\nHorns, unusual coloration or other distinctive features may appear in individuals. Personal faith, occupation and social standing are matters of character and circumstance rather than inherent destiny.\n\n"
     "**Character creation**\nAvailable for play. Infernal magic, immortality, soul contracts and other extraordinary abilities are not automatically granted. Do not alter Erriad's established fiend lore or assume biological mechanics not yet agreed."),
)


async def ensure_species_portrait(g,client,W,registry,data,thread,title,image):
    """Verify uploaded attachment independently of Discord's embed proxy.
    Never duplicate an existing portrait, and do not replace staff artwork."""
    filename="noctavia-"+title.lower().replace(" ","-")+".jpg"
    def has_art(message):
        return (message.author.id==client.user.id and message.channel.id==thread.id
            and any(a.filename==filename and a.size==len(image) for a in message.attachments))
    starter=await thread.fetch_message(thread.id)
    if has_art(starter):
        print("NOCTAVIA SPECIES PORTRAIT VERIFIED",title,"starter attachment",flush=True)
        return True
    # Look for an already-published bot portrait in this specific signed
    # thread. Read metadata only; do not access member-authored content.
    for record_id,record in list(registry.owned.items()):
        if record!={"kind":"message","parent":thread.id}:continue
        try:
            prior=await thread.fetch_message(record_id)
        except discord.NotFound:continue
        if has_art(prior):
            print("NOCTAVIA SPECIES PORTRAIT VERIFIED",title,"existing reply",flush=True)
            return True
    # If receipt persistence was interrupted, avoid a duplicate even when
    # the bot's recent portrait message was not yet registered.
    async for prior in thread.history(limit=30):
        if has_art(prior):
            print("NOCTAVIA SPECIES PORTRAIT VERIFIED",title,"existing attachment",flush=True)
            return True
    # A Discord image attachment renders in its own right; the embed image
    # proxy may not be populated immediately or at all after Message.edit.
    # Keep the starter and all its original attachments unchanged.
    registry.authorize(g.id,"create",kind="message",parent=thread.id)
    msg=await thread.send(file=discord.File(io.BytesIO(image),filename=filename),
        allowed_mentions=discord.AllowedMentions.none())
    if msg.author.id!=client.user.id or msg.channel.id!=thread.id:
        raise P.ProtectedResource("portrait reply identity differs: "+title)
    registry.record_created(g.id,msg.id,"message",thread.id)
    await condense_receipt(g,client,W,registry,data)
    for delay in (0,0.5,1.5):
        if delay:await asyncio.sleep(delay)
        back=await thread.fetch_message(msg.id)
        if has_art(back):
            print("NOCTAVIA SPECIES PORTRAIT VERIFIED",title,"new reply",flush=True)
            return True
    print("NOCTAVIA SPECIES PORTRAIT PENDING",title,"attachments",[(a.filename,a.size) for a in back.attachments],"expected",filename,len(image),flush=True)
    return False

async def create_species_guide(g,client,W,actor):
    if g.id!=P.DESTINATION or not await W.A.may_import(g,actor):
        raise P.ProtectedResource("authorized Equinox staff only")
    # The artwork is shipped with the deployment as a bounded, validated map.
    art_data=json.loads(Path(__file__).with_name("species_art.json").read_text(encoding="utf-8"))
    expected_art={title for title,_,_ in SPECIES_POSTS if not title.startswith("Start here")}
    if set(art_data)!=expected_art:raise P.ProtectedResource("species artwork roster differs")
    art={title:base64.b64decode(value,validate=True) for title,value in art_data.items()}
    if any(not b.startswith(b"\xff\xd8\xff") or len(b)>500_000 for b in art.values()):
        raise P.ProtectedResource("species artwork failed validation")
    raw=await g._state.http.get_all_guild_channels(g.id)
    baseline=W.A.snapshot_channels(raw,await g.fetch_roles())
    registry,data=await signed_noctavia(g,client,W,raw)
    if not registry.complete:raise P.ProtectedResource("Noctavia import is incomplete")
    live={int(c["id"]):c for c in raw}
    ids=data["channel_ids"]
    def owned_channel(key,kind,cls_type):
        cid=ids.get(key)
        c=live.get(cid)
        if not c or c["type"]!=cls_type or registry.owned.get(cid)!={"kind":kind,"parent":int(c.get("parent_id") or 0)}:
            raise P.ProtectedResource("signed Noctavia resource unavailable: "+key)
        return cid,c
    bestiary_id,bestiary=owned_channel("bestiary-field-guide","forum",15)
    field_id=int(bestiary["parent_id"])
    field=live.get(field_id)
    if not field or field["type"]!=4 or category_key(field["name"])!="Field Guide" or registry.owned.get(field_id)!={"kind":"category","parent":None}:
        raise P.ProtectedResource("Noctavia Field Guide not verified")
    guide_id,_=owned_channel("character-guide","channel",0)
    library_id,_=owned_channel("royal-library","forum",15)
    application_id,_=owned_channel("character-applications","forum",15)
    guide=await client.fetch_channel(guide_id)
    category=await client.fetch_channel(field_id)
    if not isinstance(guide,discord.TextChannel) or guide.guild.id!=g.id or guide.category_id!=registry.owned[guide_id]["parent"]:
        raise P.ProtectedResource("Character Guide identity differs")
    if not isinstance(category,discord.CategoryChannel) or category.guild.id!=g.id:
        raise P.ProtectedResource("Field Guide category identity differs")
    # Locate only the original registered, bot-authored Character Register.
    # Never edit other authors' writing or other guilds' messages.
    matches=[]
    for mid,record in registry.owned.items():
        if record!={"kind":"message","parent":guide_id}:continue
        try:m=await guide.fetch_message(mid)
        except discord.NotFound:continue
        if m.author.id!=client.user.id or m.channel.id!=guide_id:continue
        for index,e in enumerate(m.embeds):
            if e.description and "**Create your character**" in e.description and "**Application**" in e.description:
                matches.append((m,index))
    if len(matches)!=1:
        raise P.ProtectedResource("original Character Register message missing or ambiguous; staff review required")
    m,index=matches[0]
    registry.authorize(g.id,"edit",rid=m.id,kind="message",parent=guide_id)
    name="✦・"+W.v2.small(SPECIES_KEY)
    existing_id=ids.get(SPECIES_KEY)
    collisions=[c for c in raw if int(c.get("parent_id") or 0)==field_id and normalized(c["name"])==normalized(name)]
    if existing_id:
        # The staff can move or rename an already-created forum. Use its
        # authenticated snowflake and direct REST lookup, not its old name or
        # a potentially stale guild-wide inventory. Never adopt a lookalike.
        fid=int(existing_id)
        record=registry.owned.get(fid)
        if not record or record.get("kind")!="forum" or fid in registry.protected:
            raise P.ProtectedResource("species ID is not an authenticated expansion-owned forum")
        row=live.get(fid)
        try:
            forum=await client.fetch_channel(fid)
        except discord.NotFound:
            raise P.ProtectedResource("the registered species forum no longer exists; no replacement created")
        if not isinstance(forum,discord.ForumChannel) or forum.guild.id!=g.id:
            raise P.ProtectedResource("registered species ID is not a forum in Equinox")
        actual_parent=forum.category_id
        parent_record=registry.owned.get(actual_parent)
        print("NOCTAVIA SPECIES FORUM LOOKUP",fid,"recorded parent",record.get("parent"),"actual parent",actual_parent,
              "raw type",row.get("type") if row else "not listed","raw parent",row.get("parent_id") if row else "not listed",flush=True)
        if parent_record!={"kind":"category","parent":None} or actual_parent in registry.protected:
            raise P.ProtectedResource("species forum was moved outside the authenticated Noctavia categories; move it back before retrying")
        actual_category=await client.fetch_channel(actual_parent)
        if not isinstance(actual_category,discord.CategoryChannel) or actual_category.guild.id!=g.id:
            raise P.ProtectedResource("species forum category identity differs")
        if row and (int(row["type"])!=15 or int(row.get("parent_id") or 0)!=actual_parent):
            raise P.ProtectedResource("species forum inventory changed during verification; retry after moves finish")
        if record.get("parent")!=actual_parent:
            registry.authorize(g.id,"edit",rid=fid,kind="forum",parent=actual_parent)
            registry.owned[fid]={"kind":"forum","parent":actual_parent}
            # Record a verified staff move without moving or changing the forum.
            await condense_receipt(g,client,W,registry,data)
            print("NOCTAVIA SPECIES REGISTERED PARENT RECONCILED",fid,actual_parent,flush=True)
    else:
        if collisions:raise P.ProtectedResource("unregistered species forum already exists; inspect before retrying")
        registry.authorize(g.id,"create",kind="forum",parent=field_id)
        overwrites=await resolve_overwrites(g,bestiary["permission_overwrites"])
        # Reuse the reference forum's ACL without granting or changing any roles.
        P.verify_protected(baseline,W.A.snapshot_channels(await g._state.http.get_all_guild_channels(g.id),await g.fetch_roles()))
        forum=await g.create_forum(name=name,category=category,topic=SPECIES_TOPIC,
            overwrites=overwrites,nsfw=bool(bestiary.get("nsfw",False)),
            default_layout=discord.ForumLayoutType.list_view,reason=SPECIES_REASON)
        if forum.guild.id!=g.id or forum.category_id!=field_id:
            raise P.ProtectedResource("new forum parent differs")
        registry.record_created(g.id,forum.id,"forum",field_id)
        ids[SPECIES_KEY]=forum.id
        fresh=await g._state.http.get_all_guild_channels(g.id)
        row=next((c for c in fresh if int(c["id"])==forum.id),None)
        if not row or row["type"]!=15 or row["name"]!=name or int(row.get("parent_id") or 0)!=field_id or acl_fingerprint(row["permission_overwrites"])!=acl_fingerprint(bestiary["permission_overwrites"]):
            raise P.ProtectedResource("new reference forum verification differs; review before continuing")
        await condense_receipt(g,client,W,registry,data)
        P.verify_protected(baseline,W.A.snapshot_channels(fresh,await g.fetch_roles()))
        print("NOCTAVIA SPECIES FORUM CREATED",forum.id,flush=True)
    bot_member=await g.fetch_member(client.user.id)
    perm=forum.permissions_for(bot_member)
    if not (perm.view_channel and perm.read_message_history and perm.send_messages) or getattr(forum.flags,"require_tag",False):
        raise P.ProtectedResource("species forum permissions or required tags prevent publication")
    # Include both active and archived thread identities. Do not adopt or edit
    # a title owned by a member or an unregistered thread.
    threads={}
    for t in await g.active_threads():
        if t.parent_id==forum.id:threads[t.id]=t
    async for t in forum.archived_threads(limit=None):
        if t.parent_id!=forum.id:raise P.ProtectedResource("foreign forum archive parent")
        threads[t.id]=t
    by_title={}
    for t in threads.values():by_title.setdefault(post_title_key(t.name),[]).append(t)
    created=0;illustrated=0;pending_art=[]
    for title,heading,description in SPECIES_POSTS:
        key=post_title_key(title)
        found=by_title.get(key,[])
        filename="noctavia-"+title.lower().replace(" ","-")+".jpg"
        if found:
            if len(found)!=1:raise P.ProtectedResource("ambiguous species post: "+title)
            t=found[0]
            if registry.owned.get(t.id)!={"kind":"thread","parent":forum.id}:
                raise P.ProtectedResource("matching species title not owned by the expansion: "+title)
            starter=await t.fetch_message(t.id)
            if starter.author.id!=client.user.id or starter.channel.id!=t.id:
                raise P.ProtectedResource("species starter identity differs: "+title)
            embeds=[e for e in starter.embeds if e.title=="❦  "+heading]
            if len(embeds)!=1:raise P.ProtectedResource("species starter heading changed: "+title)
            e=embeds[0].copy()
            if title in art:
                try:
                    if await ensure_species_portrait(g,client,W,registry,data,t,title,art[title]):illustrated+=1
                    else:pending_art.append(title)
                except (discord.Forbidden,discord.HTTPException) as exc:
                    print("NOCTAVIA SPECIES PORTRAIT PENDING",title,type(exc).__name__,str(exc),flush=True)
                    pending_art.append(title)
            else:
                original="Noctavia is home to peoples of many lineages. These entries document their place in the realm, rather than establish new universal biology or automatic permission to play any species."
                current="Noctavia is home to peoples of many lineages. All thirteen species and lineage options in this forum are available for character creation without a separate species approval. Ordinary character-sheet review still applies. Illustrations are examples, not mandatory appearances or evidence of universal biological traits."
                if original in (e.description or ""):
                    registry.authorize(g.id,"edit",rid=t.id,kind="thread",parent=forum.id)
                    e.description=e.description.replace(original,current,1).replace(
                        "Check with staff for new species, mixed lineage mechanics, unusual powers, and any detail that would change shared canon. Character approval applies even to documented peoples.",
                        "Only unlisted species, new shared-universe mechanics, and extraordinary or nonstandard abilities require additional lore review. All listed species are available; character-sheet approval is separate.",1)
                    await starter.edit(embeds=[e if old.title==e.title else old.copy() for old in starter.embeds],allowed_mentions=discord.AllowedMentions.none())
                    back=await t.fetch_message(t.id)
                    if not any(current in (item.description or "") for item in back.embeds):raise P.ProtectedResource("species availability update not verified")
            continue
        # Abort if a matching thread appeared concurrently instead of duplicating it.
        if any(post_title_key(t.name)==key for t in forum.threads):
            raise P.ProtectedResource("a species post appeared during publication; retry after review")
        registry.authorize(g.id,"create",kind="thread",parent=forum.id)
        e=W.guide_embed("❦  "+heading,description+
            f"\n\n**Further reading**\n<#{library_id}> · <#{guide_id}> · <#{application_id}>")
        kwargs={}
        if title in art:
            e.set_image(url="attachment://"+filename)
            kwargs["file"]=discord.File(io.BytesIO(art[title]),filename=filename)
        result=await forum.create_thread(name=title,embed=e,allowed_mentions=discord.AllowedMentions.none(),reason=SPECIES_REASON,auto_archive_duration=10080,**kwargs)
        thread=result.thread
        if thread.guild.id!=g.id or thread.parent_id!=forum.id or result.message.author.id!=client.user.id:
            raise P.ProtectedResource("new species post identity differs")
        registry.record_created(g.id,thread.id,"thread",forum.id)
        await condense_receipt(g,client,W,registry,data)
        created+=1
        print("NOCTAVIA SPECIES POST CREATED",thread.id,title,flush=True)
        if title in art:
            try:
                if await ensure_species_portrait(g,client,W,registry,data,thread,title,art[title]):illustrated+=1
                else:pending_art.append(title)
            except (discord.Forbidden,discord.HTTPException) as exc:
                print("NOCTAVIA SPECIES PORTRAIT PENDING",title,type(exc).__name__,str(exc),flush=True)
                pending_art.append(title)
    verified=(await thread_inventory(g,[forum]))[forum.id]
    if any(post_title_key(title) not in verified for title,_,_ in SPECIES_POSTS):
        raise P.ProtectedResource("species forum post verification incomplete")
    # Refresh the original guide to preserve any staff edits made during publication.
    m=await guide.fetch_message(m.id)
    if m.author.id!=client.user.id or m.channel.id!=guide_id or registry.owned.get(m.id)!={"kind":"message","parent":guide_id}:
        raise P.ProtectedResource("Character Register identity differs")
    indexes=[j for j,e in enumerate(m.embeds) if e.description and "**Create your character**" in e.description and "**Application**" in e.description]
    if len(indexes)!=1:raise P.ProtectedResource("Character Register text changed; review before linking")
    index=indexes[0]
    link=f"<#{forum.id}>"
    P.verify_protected(baseline,W.A.snapshot_channels(await g._state.http.get_all_guild_channels(g.id),await g.fetch_roles()))
    if not any(link in (e.description or "") for e in m.embeds):
        registry.authorize(g.id,"edit",rid=m.id,kind="message",parent=guide_id)
        embeds=[e.copy() for e in m.embeds]
        old=embeds[index].description
        embeds[index].description=old.replace("**Application**",f"**Playable Species**\nBrowse {link} before choosing your character's lineage.\n\n**Application**",1)
        if len(embeds[index].description)>4096 or sum(len(e) for e in embeds)>6000:
            raise P.ProtectedResource("Character Register embed is at Discord's text limit")
        await m.edit(embeds=embeds,allowed_mentions=discord.AllowedMentions.none())
    check=await guide.fetch_message(m.id)
    if not any(link in (e.description or "") for e in check.embeds):
        raise P.ProtectedResource("Character Register species link not verified")
    P.verify_protected(baseline,W.A.snapshot_channels(await g._state.http.get_all_guild_channels(g.id),await g.fetch_roles()))
    print("NOCTAVIA SPECIES GUIDE COMPLETE",forum.id,"posts",len(SPECIES_POSTS),"created",created,"illustrations verified",illustrated,"pending",pending_art,"character guide",guide_id,"message",m.id,flush=True)
    return forum.id,guide_id,created,len(SPECIES_POSTS),illustrated,pending_art



# Candidate groups are limited to related, signed Noctavia location channels.
# An audit is advisory only; different ACLs or existing conversations are
# reasons to retain the original channels, not to disclose their contents.
CLUTTER_GROUPS=(
    ("Noble Houses",("house-dauvren","house-vardonne","house-draust","house-bellecour","house-mornavec","house-ordelain")),
    ("Royal Palace",("throne-room","royal-ballroom","council-chamber","diplomatic-chambers","private-residences")),
    ("High Sanctum",("cathedral-and-temples","clerical-council","the-inquisition")),
    ("Royal Guard",("guard-barracks","military-council")),
    ("Noble Society",("noble-parlour","noble-assembly")),
    ("The Capital",("the-capital","capital-streets","inn-and-tavern")),
    ("Velvet Society",("velvet-parlour","velvet-salons")),
)
async def audit_noctavia_clutter(g,client,W,actor):
    if g.id!=P.DESTINATION or not await W.A.may_import(g,actor):
        raise P.ProtectedResource("authorized Equinox staff only")
    raw=await g._state.http.get_all_guild_channels(g.id)
    registry,data=await signed_noctavia(g,client,W,raw)
    if not registry.complete:raise P.ProtectedResource("Noctavia import incomplete")
    live={int(c["id"]):c for c in raw}
    ids=data["channel_ids"]
    active=await g.active_threads()
    report=[]
    for title,keys in CLUTTER_GROUPS:
        channels=[]
        for key in keys:
            cid=ids.get(key)
            row=live.get(cid)
            rec=registry.owned.get(cid)
            if not row or row["type"]!=0 or rec!={"kind":"channel","parent":int(row.get("parent_id") or 0)}:
                channels.append({"key":key,"status":"missing or already changed; skip"})
                continue
            ch=await client.fetch_channel(cid)
            if not isinstance(ch,discord.TextChannel) or ch.guild.id!=g.id or ch.category_id!=rec["parent"]:
                channels.append({"key":key,"status":"identity differs; skip"})
                continue
            # Read message metadata only. A non-registered message, any
            # writer-authored message, or any thread blocks retirement.
            status="setup-only"
            try:
                if any(t.parent_id==cid for t in active):
                    status="has active threads"
                else:
                    for private in (False,True):
                        async for _ in ch.archived_threads(limit=1,private=private):
                            status="has archived threads"
                            break
                        if status!="setup-only":break
                if status=="setup-only":
                    async for m in ch.history(limit=None):
                        if m.author.id!=client.user.id or registry.owned.get(m.id)!={"kind":"message","parent":cid}:
                            status="has writing or non-setup messages"
                            break
            except (discord.Forbidden,discord.HTTPException):
                status="history or threads could not be fully checked"
            channels.append({"key":key,"id":cid,"status":status,"parent":rec["parent"],
                "permissions":acl_fingerprint(row.get("permission_overwrites",[])),
                "nsfw":bool(row.get("nsfw",False))})
        valid=all(c.get("id") for c in channels)
        acl_same=valid and all((c["permissions"],c["nsfw"],c["parent"])==(channels[0]["permissions"],channels[0]["nsfw"],channels[0]["parent"]) for c in channels)
        empty=valid and all(c["status"]=="setup-only" for c in channels)
        verdict=("candidate: identical access and only setup content" if acl_same and empty else
                 "keep separate: access, category or age restriction differs" if valid and not acl_same else
                 "preserve originals: messages or threads need protection" if valid else
                 "review missing or changed channels")
        report.append({"group":title,"channels":channels,"same_access":bool(acl_same),"setup_only":bool(empty),"verdict":verdict})
    # Log only the structural verdict and count; no messages or private ACLs.
    for group in report:
        print("NOCTAVIA CLUTTER AUDIT",group["group"],group["verdict"],[(c["key"],c["status"]) for c in group["channels"]],flush=True)
    print("NOCTAVIA CLUTTER AUDIT COMPLETE",len(report),"groups; no writes",flush=True)
    return report


# Noctavia uses the current Erriad RP model: a forum per coherent region or
# institution, location references as posts, and one standalone NPC room.
# Read Erriad channel metadata only. Never write to its channels or roles.
RP_REORGANIZE_REASON="Staff-approved Noctavia forum layout; preserve history and permissions"
RP_LEGACY_NAME="☾ ɴᴏᴄᴛᴀᴠɪᴀ | Legacy RP"
RP_GROUPS=(
    ("royal-palace","Royal Palace",(("throne-room","Throne Room"),("royal-ballroom","Royal Ballroom"),("council-chamber","Council Chamber"),("diplomatic-chambers","Diplomatic Chambers"),("private-residences","Private Residences"))),
    ("ancient-houses","Ancient Houses",(("house-dauvren","House D’Auvren"),("house-vardonne","House Vardonne"),("house-draust","House Draust"),("house-bellecour","House Bellecour"),("house-mornavec","House Mornavec"),("house-ordelain","House Ordelain"))),
    ("noble-society","Noble Society",(("noble-parlour","Noble Parlour"),("noble-assembly","Noble Assembly"))),
    ("high-sanctum","High Sanctum",(("cathedral-and-temples","Cathedral & Temples"),("clerical-council","Clerical Council"),("the-inquisition","The Inquisition"))),
    ("royal-guard","Royal Guard",(("guard-barracks","Guard Barracks"),("military-council","Military Council"))),
    ("the-capital","The Capital",(("the-capital","The Capital"),("capital-streets","Capital Streets & Markets"),("inn-and-tavern","Inns & Taverns"))),
    ("forest-of-ostrahn","Forest of Ostrahn",(("forest-of-ostrahn","Forest of Ostrahn"),)),
    ("vauclaire-basin","Vauclaire Basin",(("vauclaire-basin","Vauclaire Basin"),)),
    ("lake-orsanne","Lake Orsanne",(("lake-orsanne","Lake Orsanne"),)),
    ("dravennic-range","Dravennic Range",(("dravennic-range","Dravennic Range"),)),
    ("coast-of-merault","Coast of Merault",(("coast-of-merault","Coast of Merault"),)),
    ("the-borderlands","The Borderlands",(("the-borderlands","The Borderlands"),)),
    ("behind-the-veil","Behind the Veil",(("velvet-parlour","Velvet Parlour"),("velvet-salons","Velvet Salons"),("the-whisper-market","The Whisper Market"),("sanguine-houses","Sanguine Houses"))),
)
def rp_scene_tags(raw,registry):
    # Inspect current Erriad forum metadata, not its posts, user messages or ACLs.
    erriad_parents={int(c["id"]) for c in raw if c.get("type")==4 and int(c["id"]) not in registry.owned
        and "erriad" in normalized(c["name"]) and "kingdom rp" in normalized(c["name"])}
    samples=[c for c in raw if c.get("type")==15 and int(c.get("parent_id") or 0) in erriad_parents]
    canonical={"open","open rp","open scene","closed","closed rp","closed scene","complete","completed","ongoing","active","private","public","npc","npc encounter","npc scene"}
    tags=[]
    for c in samples:
        for tag in c.get("available_tags",[]):
            name=tag.get("name","")
            if normalized(name) in canonical and name not in tags and 0<len(name)<=20:tags.append(name)
    if not tags:tags=["Open Scene","Closed Scene","Completed","NPC Scene"]
    tags=["Location Guide"]+[t for t in tags if normalized(t)!="location guide"][:6]
    print("NOCTAVIA RP MODEL",len(samples),"live Erriad RP forums; tag labels",tags,flush=True)
    return tags

async def noctavia_rp_reorganize(g,client,W,actor):
    if g.id!=P.DESTINATION or not await W.A.may_import(g,actor):
        raise P.ProtectedResource("authorized Equinox staff only")
    if "COMMUNITY" not in g.features:raise P.ProtectedResource("forum creation requires Community")
    raw=await g._state.http.get_all_guild_channels(g.id)
    base=W.A.snapshot_channels(raw,await g.fetch_roles())
    registry,data=await signed_noctavia(g,client,W,raw)
    if not registry.complete:raise P.ProtectedResource("Noctavia import incomplete")
    ids=data["channel_ids"]
    live={int(c["id"]):c for c in raw}
    signed_categories={rid for rid,rec in registry.owned.items() if rec=={"kind":"category","parent":None}}
    def signed_row(key,kind):
        rid=ids.get(key)
        row=live.get(rid)
        rec=registry.owned.get(rid)
        if not row or not rec or rec.get("kind")!=kind or rid in registry.protected or row.get("type")!={"channel":0,"forum":15}[kind]:
            return None
        parent=int(row.get("parent_id") or 0)
        if parent not in signed_categories or parent not in live or live[parent].get("type")!=4:
            return None
        return row
    guide=signed_row("character-guide","channel")
    dossier=signed_row("character-dossiers","forum")
    library=signed_row("royal-library","forum")
    bestiary=signed_row("bestiary-field-guide","forum")
    capital=signed_row("the-capital","channel")
    if not all((guide,dossier,library,bestiary,capital)):
        raise P.ProtectedResource("a required Noctavia reference or public RP source is missing; no layout writes")
    rp_candidates=[c for c in raw if c.get("type")==4 and int(c["id"]) in signed_categories and category_key(c["name"])=="Crownlands"]
    if len(rp_candidates)!=1:raise P.ProtectedResource("Noctavia Kingdom RP category not uniquely verified")
    rp_parent=int(rp_candidates[0]["id"])
    discover_parent=int(guide["parent_id"])
    tags=rp_scene_tags(raw,registry)
    planned=[];skipped=[]
    for slug,title,locations in RP_GROUPS:
        sources=[]
        for key,label in locations:
            row=signed_row(key,"channel")
            if not row:break
            sources.append((key,label,row))
        if len(sources)!=len(locations):
            skipped.append(title+" (missing or changed location)");continue
        # A shared forum cannot safely replicate private per-location ACLs.
        # Keep any such group untouched, retaining its original access.
        fingerprints={(tuple(acl_fingerprint(row.get("permission_overwrites",[]))),bool(row.get("nsfw",False))) for _,_,row in sources}
        if len(fingerprints)!=1:
            skipped.append(title+" (different location permissions)");continue
        planned.append((slug,title,sources))
    moving={int(row["id"]) for _,_,sources in planned for _,_,row in sources}
    if moving & registry.protected:raise P.ProtectedResource("protected channel in move set")
    protected=W.protected_only(base,moving)
    expected={str(rid):dict(base["channels"][str(rid)]) for rid in moving}
    async def refresh():
        nonlocal live
        fresh=await g._state.http.get_all_guild_channels(g.id)
        after=W.A.snapshot_channels(fresh,await g.fetch_roles())
        P.verify_protected(protected,after)
        for rid,record in expected.items():
            if after["channels"].get(rid)!=record:
                raise P.ProtectedResource("a planned legacy location changed during the operation: "+rid)
        live={int(c["id"]):c for c in fresh}
        return fresh
    # Before creating anything, reconcile only safe, exact-ID staff moves
    # inside authenticated Noctavia categories, including already moved sources.
    changed=False
    for rid in moving|{int(guide["id"]),int(dossier["id"]),int(library["id"]),int(bestiary["id"]),int(capital["id"])}:
        row=live[rid];actual=int(row["parent_id"])
        rec=registry.owned[rid]
        if rec.get("parent")!=actual:
            registry.authorize(g.id,"edit",rid=rid,kind=rec["kind"],parent=actual)
            registry.owned[rid]={"kind":rec["kind"],"parent":actual};changed=True
    if changed:
        await refresh()
        await condense_receipt(g,client,W,registry,data)
    def matches_name(row,name):
        return normalized(row.get("name",""))==normalized(name)
    async def get_category(cid):
        cat=await client.fetch_channel(cid)
        if not isinstance(cat,discord.CategoryChannel) or cat.guild.id!=g.id or registry.owned.get(cid)!={"kind":"category","parent":None}:
            raise P.ProtectedResource("Noctavia category identity differs")
        return cat
    async def make_channel(key,kind,slug,parent,source,topic,scene_tags=None):
        # Source ACL comes exclusively from an authenticated Noctavia channel.
        name=("✦・" if kind=="forum" else "✧・")+W.v2.small(slug)
        fid=ids.get(key)
        if fid:
            ch=await client.fetch_channel(fid)
            row=live.get(fid)
            if (not row or ch.guild.id!=g.id or not isinstance(ch,discord.ForumChannel if kind=="forum" else discord.TextChannel)
                or registry.owned.get(fid)!={"kind":kind,"parent":ch.category_id} or ch.category_id not in signed_categories):
                raise P.ProtectedResource("signed new layout channel identity differs: "+key)
        else:
            # Do not adopt lookalikes or duplicate existing manually created channels.
            collisions=[c for c in live.values() if int(c.get("parent_id") or 0)==parent and matches_name(c,name)]
            if collisions:raise P.ProtectedResource("unregistered matching channel exists: "+slug)
            cat=await get_category(parent)
            registry.authorize(g.id,"create",kind=kind,parent=parent)
            overwrites=await resolve_overwrites(g,source.get("permission_overwrites",[]))
            await refresh()
            kwargs=dict(name=name,category=cat,topic=topic[:1024],overwrites=overwrites,
                        nsfw=bool(source.get("nsfw",False)),reason=RP_REORGANIZE_REASON)
            if kind=="forum":
                kwargs["default_layout"]=discord.ForumLayoutType.list_view
                if scene_tags:kwargs["available_tags"]=[discord.ForumTag(name=t) for t in scene_tags]
                ch=await g.create_forum(**kwargs)
            else:ch=await g.create_text_channel(**kwargs)
            if ch.guild.id!=g.id or ch.category_id!=parent:raise P.ProtectedResource("created channel identity differs")
            registry.record_created(g.id,ch.id,kind,parent);ids[key]=ch.id
            await condense_receipt(g,client,W,registry,data)
            await refresh()
            print("NOCTAVIA RP CHANNEL CREATED",key,ch.id,flush=True)
        row=live.get(ch.id)
        if (not row or row["type"]!=(15 if kind=="forum" else 0) or
            acl_fingerprint(row.get("permission_overwrites",[]))!=acl_fingerprint(source.get("permission_overwrites",[])) or
            bool(row.get("nsfw",False))!=bool(source.get("nsfw",False))):
            raise P.ProtectedResource("new channel ACL or age restriction differs: "+key)
        return ch
    async def exact_post(forum,title,body,scene=False):
        # Reuse only a registered forum post from this exact signed forum.
        ts={}
        for t in await g.active_threads():
            if t.parent_id==forum.id:ts[t.id]=t
        async for t in forum.archived_threads(limit=None):
            if t.parent_id!=forum.id:raise P.ProtectedResource("forum archived thread parent differs")
            ts[t.id]=t
        matching=[t for t in ts.values() if post_title_key(t.name)==post_title_key(title)]
        if matching:
            if len(matching)!=1:raise P.ProtectedResource("duplicate location title: "+title)
            t=matching[0]
            if registry.owned.get(t.id)!={"kind":"thread","parent":forum.id}:
                raise P.ProtectedResource("matching post is not an authenticated setup thread: "+title)
            m=await t.fetch_message(t.id)
            if m.author.id!=client.user.id or m.channel.id!=t.id:
                raise P.ProtectedResource("existing location post identity differs: "+title)
            return t
        registry.authorize(g.id,"create",kind="thread",parent=forum.id)
        kwargs={}
        if scene:
            tag=next((tag for tag in forum.available_tags if tag.name=="Location Guide"),None)
            if tag:kwargs["applied_tags"]=[tag]
        result=await forum.create_thread(name=title,embed=W.guide_embed("❦  "+title,body),
            allowed_mentions=discord.AllowedMentions.none(),reason=RP_REORGANIZE_REASON,auto_archive_duration=10080,**kwargs)
        t=result.thread
        if t.guild.id!=g.id or t.parent_id!=forum.id or result.message.author.id!=client.user.id:
            raise P.ProtectedResource("new forum post identity differs")
        registry.record_created(g.id,t.id,"thread",forum.id)
        await condense_receipt(g,client,W,registry,data)
        print("NOCTAVIA RP POST CREATED",forum.id,t.id,title,flush=True)
        return t
    # Create the navigation and roster channels inside the existing
    # character category instead of multiplying categories.
    discover=await make_channel("discover-noctavia","channel","discover-noctavia",discover_parent,guide,
        "Your first stop in Noctavia: read the lore, create a character, find registries and navigate roleplay.")
    rosters=await make_channel("noctavia-rosters","forum","rosters",discover_parent,dossier,
        "A concise directory of royal, noble, clergy, guard, guild and character records. Follow the canonical registries.")
    npc=await make_channel("noctavia-npc-encounters","channel","npc-encounters",rp_parent,capital,
        "Dedicated Noctavia NPC bot encounters. Use the location forums for ordinary roleplay.")
    def link(key):
        cid=ids.get(key)
        if cid and cid in live and cid in registry.owned and cid not in registry.protected:return f"<#{cid}>"
        return ""
    forums={};forum_titles={};completed_sources=[]
    for slug,title,sources in planned:
        try:
            forum=await make_channel("rp-forum-"+slug,"forum",slug,rp_parent,sources[0][2],
                title+" · Create a separate scene post; choose a scene status and include location and participants. Existing scene history remains available from the location references.",tags)
            for key,label,row in sources:
                # Topic only, from the original Noctavia location. No member
                # writing is copied out of any channel.
                topic=(row.get("topic") or "").strip() or next((values[key] for values in W.A.locations.LOCATIONS.values() if key in values),"A location in Noctavia.")
                body=topic+f"\n\n**Writing here**\nCreate a new forum post for your scene. Include its specific location, participants, scene status, and any boundaries. Do not dictate other players' actions.\n\n**Original location & existing scene history**\n<#{row['id']}>"
                await exact_post(forum,label,body,scene=True)
        except P.ProtectedResource as exc:
            # Name collisions/permission mismatches never grant permission
            # to remove the original rooms. Abort on concurrent edits.
            raise P.ProtectedResource("forum group "+title+": "+str(exc))
        forums[slug]=forum;forum_titles[slug]=title
        completed_sources.extend((key,row) for key,_,row in sources)
    # Directory posts point to canonical registries, not duplicate slot lists.
    # Private locations are not copied into public reference posts.
    await exact_post(rosters,"Royal Family & Available Positions",
        "The Sacred Twelve are the only playable royal dignities. Their availability is maintained in "+link("royal-registry")+". Consult "+link("character-guide")+" before submitting a claim.")
    houses=forums.get("ancient-houses")
    await exact_post(rosters,"Ancient Houses",
        "The established noble lineages include House D’Auvren, Vardonne, Draust, Bellecour, Mornavec and Ordelain. Submit noble characters and any proposed house additions through the ordinary character review process. "+
        ("Roleplay and location references: <#"+str(houses.id)+">." if houses else "Private house locations remain in their existing permission-restricted channels.")+
        "\n\nRead the constitutional lore in "+link("royal-library")+".")
    await exact_post(rosters,"High Sanctum & Clergy",
        "The Eight Divine Colleges serve the High Sanctum. The identities of serving clergy and prelates are confirmed through staff-reviewed character records; no titles are automatically claimed. "+link("character-dossiers")+" · "+link("royal-library")+".")
    await exact_post(rosters,"Royal Guard",
        "Royal and provincial military appointments are confirmed through approved character profiles and staff. "+link("character-dossiers")+" · "+link("royal-library")+".")
    await exact_post(rosters,"Guilds & Organizations",
        "Browse established associations and the guild registry in "+link("guilds-and-organizations")+". Submit proposals in "+link("organization-proposals")+".")
    await exact_post(rosters,"Character Directory",
        "Approved character profiles live in "+link("character-dossiers")+". Start with "+link("character-guide")+" and submit your sheet in "+link("character-applications")+".")
    # Move only the exact original Noctavia location channels whose new
    # forum and guide posts now exist. Keep original IDs, writing and ACLs.
    moved=0
    if completed_sources:
        candidates=[c for c in live.values() if c.get("type")==4 and matches_name(c,RP_LEGACY_NAME)]
        if candidates:
            if len(candidates)!=1 or int(candidates[0]["id"]) not in signed_categories:
                raise P.ProtectedResource("legacy category name belongs to an unregistered resource")
            legacy=await get_category(int(candidates[0]["id"]))
        else:
            staff=signed_row("staff-desk","channel")
            if not staff:raise P.ProtectedResource("staff reference unavailable for legacy category")
            registry.authorize(g.id,"create",kind="category")
            legacy=await g.create_category(RP_LEGACY_NAME,overwrites=await resolve_overwrites(g,staff.get("permission_overwrites",[])),reason=RP_REORGANIZE_REASON)
            if legacy.guild.id!=g.id:raise P.ProtectedResource("legacy category guild differs")
            registry.record_created(g.id,legacy.id,"category");signed_categories.add(legacy.id)
            await condense_receipt(g,client,W,registry,data);await refresh()
            print("NOCTAVIA RP LEGACY CREATED",legacy.id,flush=True)
        for key,source in completed_sources:
            rid=int(source["id"])
            current=live.get(rid)
            if not current:raise P.ProtectedResource("legacy source disappeared: "+key)
            if int(current.get("parent_id") or 0)==legacy.id:continue
            if registry.owned.get(rid)!={"kind":"channel","parent":int(current.get("parent_id") or 0)}:
                raise P.ProtectedResource("legacy source parent changed: "+key)
            registry.authorize(g.id,"edit",rid=rid,kind="channel",parent=legacy.id)
            await refresh()
            pos=max((int(row.get("position",0)) for row in live.values() if int(row.get("parent_id") or 0)==legacy.id),default=-1)+1
            await g._state.http.bulk_channel_update(g.id,[{"id":rid,"parent_id":legacy.id,"position":pos,"lock_permissions":False}],reason=RP_REORGANIZE_REASON)
            expected[str(rid)]["parent_id"]=str(legacy.id)
            await refresh()
            registry.owned[rid]={"kind":"channel","parent":legacy.id}
            await condense_receipt(g,client,W,registry,data)
            moved+=1
            print("NOCTAVIA RP ORIGINAL PRESERVED",rid,key,"legacy",legacy.id,flush=True)
    # Directory is the single public entry point. No unrelated messages are edited.
    body=("Welcome to Noctavia, the independent kingdom of ancient bloodlines and the Eight Old Gods. "
        "Its courts, guilds, sanctuaries and wild landscapes are home to mortal and long-lived peoples alike.\n\n"
        "**Start here**\n"+link("royal-library")+" · "+link("character-guide")+" · "+link("character-applications")+"\n\n"
        "**Explore the realm**\n"+link("races-and-species")+" · "+link("bestiary-field-guide")+" · "+link("guilds-and-organizations")+"\n\n"
        "**Registries & people**\n"+f"<#{rosters.id}> · "+link("royal-registry")+" · "+link("character-dossiers")+"\n\n"
        "**Roleplay**\nChoose a location forum, open a post for your scene and tag its status. Use "+f"<#{npc.id}>"+" for NPC bots.\n"+
        "\n".join(f"• {forum_titles[slug]} — <#{f.id}>" for slug,f in forums.items())+
        "\n\nExisting location histories are preserved; the new location guides link back to them. Private scenes keep their existing permissions.")
    existing=[]
    for mid,rec in registry.owned.items():
        if rec!={"kind":"message","parent":discover.id}:continue
        try:m=await discover.fetch_message(mid)
        except discord.NotFound:continue
        if m.author.id==client.user.id and m.channel.id==discover.id and any(e.title=="☾  Discover Noctavia" for e in m.embeds):existing.append(m)
    if len(existing)>1:raise P.ProtectedResource("duplicate Discover directory messages")
    if not existing:
        registry.authorize(g.id,"create",kind="message",parent=discover.id)
        msg=await discover.send(embed=W.guide_embed("☾  Discover Noctavia",body),allowed_mentions=discord.AllowedMentions.none())
        if msg.channel.id!=discover.id or msg.author.id!=client.user.id:raise P.ProtectedResource("directory message identity differs")
        registry.record_created(g.id,msg.id,"message",discover.id)
        await condense_receipt(g,client,W,registry,data)
    else:
        m=existing[0]
        # Only refresh the bot's known directory embed, preserving other content.
        registry.authorize(g.id,"edit",rid=m.id,kind="message",parent=discover.id)
        embeds=[W.guide_embed("☾  Discover Noctavia",body) if e.title=="☾  Discover Noctavia" else e.copy() for e in m.embeds]
        await m.edit(embeds=embeds,allowed_mentions=discord.AllowedMentions.none())
    await refresh()
    print("NOCTAVIA RP REORGANIZE COMPLETE","forums",len(forums),"legacy moves",moved,"preserved groups",skipped,
        "discover",discover.id,"rosters",rosters.id,"npc",npc.id,flush=True)
    return discover.id,rosters.id,npc.id,len(forums),moved,skipped


# A separate, explicitly staff-authorized finish pass. No general channel
# deletion capability: only exact setup-only source rooms with verified scene
# replacements can be retired. Original Erriad and unregistered channels
# remain outside the write set.
RP_FINISH_REASON="Staff-requested Noctavia forum completion and verified setup-only channel retirement"

async def noctavia_finish_rp(g,client,W,actor):
    if g.id!=P.DESTINATION or not await W.A.may_import(g,actor):
        raise P.ProtectedResource("authorized Equinox staff only")
    if "COMMUNITY" not in g.features:raise P.ProtectedResource("forum creation requires Community")
    raw=await g._state.http.get_all_guild_channels(g.id)
    base=W.A.snapshot_channels(raw,await g.fetch_roles())
    registry,data=await signed_noctavia(g,client,W,raw)
    if not registry.complete:raise P.ProtectedResource("Noctavia import incomplete")
    ids=data["channel_ids"]
    live={int(row["id"]):row for row in raw}
    cats={rid for rid,rec in registry.owned.items() if rec=={"kind":"category","parent":None} and rid in live and live[rid].get("type")==4}
    rp_cats=[rid for rid in cats if category_key(live[rid]["name"])=="Crownlands"]
    if len(rp_cats)!=1:raise P.ProtectedResource("Noctavia Kingdom RP category not uniquely verified")
    rp_parent=rp_cats[0]
    legacy_cats=[rid for rid in cats if normalized(live[rid]["name"])==normalized(RP_LEGACY_NAME)]
    if len(legacy_cats)>1:raise P.ProtectedResource("ambiguous Noctavia legacy category")
    legacy_id=legacy_cats[0] if legacy_cats else None
    locs={key:(slug,title,label) for slug,title,parts in RP_GROUPS for key,label in parts}
    sources={};unavailable=[];already=[]
    for key in locs:
        rid=ids.get(key);rec=registry.owned.get(rid);row=live.get(rid)
        if rec and rec.get("kind")=="thread":
            already.append(key);continue
        if not row or row.get("type")!=0 or not rec or rec.get("kind")!="channel" or rid in registry.protected or int(row.get("parent_id") or 0) not in cats:
            unavailable.append(key);continue
        sources[key]=row
    moving={int(c["id"]) for c in sources.values()}
    # The legacy category is separately checked; it is retired only if truly
    # empty and has no signed children left.
    changed_ids=moving|({legacy_id} if legacy_id else set())
    protected=W.protected_only(base,changed_ids)
    expected={str(rid):dict(base["channels"][str(rid)]) for rid in changed_ids}
    async def refresh():
        nonlocal live
        fresh=await g._state.http.get_all_guild_channels(g.id)
        after=W.A.snapshot_channels(fresh,await g.fetch_roles())
        P.verify_protected(protected,after)
        for rid in changed_ids:
            if after["channels"].get(str(rid))!=expected.get(str(rid)):
                raise P.ProtectedResource("planned source changed concurrently: "+str(rid))
        live={int(c["id"]):c for c in fresh}
    async def exact_channel(cid,cls,kind):
        obj=await client.fetch_channel(cid)
        rec=registry.owned.get(cid)
        if not isinstance(obj,cls) or obj.guild.id!=g.id or not rec or rec.get("kind")!=kind or cid in registry.protected:
            raise P.ProtectedResource("Noctavia owned channel identity differs: "+str(cid))
        if kind in ("forum","channel"):
            parent=obj.category_id
            if parent not in cats:raise P.ProtectedResource("channel is outside authenticated Noctavia categories")
            if rec.get("parent")!=parent:
                registry.authorize(g.id,"edit",rid=cid,kind=kind,parent=parent)
                registry.owned[cid]={"kind":kind,"parent":parent}
                await condense_receipt(g,client,W,registry,data)
        return obj
    async def exact_thread(tid,forum_id):
        t=await client.fetch_channel(tid)
        if not isinstance(t,discord.Thread) or t.guild.id!=g.id or t.parent_id!=forum_id or registry.owned.get(tid)!={"kind":"thread","parent":forum_id} or tid in registry.protected:
            raise P.ProtectedResource("location post identity differs: "+str(tid))
        m=await t.fetch_message(t.id)
        if m.author.id!=client.user.id or m.channel.id!=t.id or not m.embeds:
            raise P.ProtectedResource("location post is not an authenticated bot reference")
        return t,m
    def fingerprint(row):
        return (tuple(acl_fingerprint(row.get("permission_overwrites",[]))),bool(row.get("nsfw",False)))
    # Reuse the original nine forum resources, and any already-created
    # permission-specific forum. Do not adopt an unregistered title.
    forum_cache={};replacement={};created_forums=0;created_posts=0;skips=[]
    async def load_forum(fid):
        if fid in forum_cache:return forum_cache[fid]
        f=await exact_channel(fid,discord.ForumChannel,"forum")
        ts={}
        for t in await g.active_threads():
            if t.parent_id==fid:ts[t.id]=t
        async for t in f.archived_threads(limit=None):
            if t.parent_id!=fid:raise P.ProtectedResource("foreign archived thread")
            ts[t.id]=t
        by={}
        for t in ts.values():by.setdefault(post_title_key(t.name),[]).append(t)
        forum_cache[fid]=(f,by)
        return f,by
    for slug,title,parts in RP_GROUPS:
        forum_keys=[name for name,value in ids.items() if name=="rp-forum-"+slug or name.startswith("rp-forum-"+slug+"--")]
        for fkey in forum_keys:
            fid=ids[fkey]
            if not live.get(fid) or live[fid].get("type")!=15:continue
            f,by=await load_forum(fid)
            for key,label in parts:
                if key not in sources:continue
                candidates=by.get(post_title_key(label),[])
                if len(candidates)>1:raise P.ProtectedResource("duplicate location posts: "+label)
                if not candidates:continue
                t,_=await exact_thread(candidates[0].id,fid)
                if key in replacement and replacement[key][1].id!=t.id:
                    raise P.ProtectedResource("location has multiple replacement posts: "+label)
                if fingerprint(live[fid])!=fingerprint(sources[key]):
                    skips.append(label+" (replacement access differs)");continue
                replacement[key]=(f,t)
        # Retain exact access-equivalent partitions. A private house cannot
        # become a public post simply because other houses share a forum.
        outstanding=[(key,label,sources[key]) for key,label in parts if key in sources and key not in replacement and not any(x.startswith(label+" (") for x in skips)]
        partitions={}
        for key,label,row in outstanding:partitions.setdefault(fingerprint(row),[]).append((key,label,row))
        for fp,group in partitions.items():
            # Reuse an existing forum for this group if its ACL matches.
            existing=[]
            for fkey in forum_keys:
                fid=ids[fkey]
                if fid in live and live[fid].get("type")==15 and fingerprint(live[fid])==fp:existing.append(fid)
            if len(existing)>1:raise P.ProtectedResource("multiple same-access forum partitions: "+title)
            if existing:
                f,by=await load_forum(existing[0])
            else:
                first=group[0][0]
                primary=("rp-forum-"+slug not in ids and (first==parts[0][0] or len(partitions)==1))
                fkey="rp-forum-"+slug if primary else "rp-forum-"+slug+"--"+first
                # Names describe the content, not the permission bits.
                display_slug=slug if primary and (len(group)>1 or len(parts)==1) else (first if len(group)==1 else slug+"-"+first)
                name="✦・"+W.v2.small(display_slug)
                if fkey in ids:raise P.ProtectedResource("registered partition exists but differs: "+display_slug)
                if any(int(row.get("parent_id") or 0)==rp_parent and normalized(row["name"])==normalized(name) for row in live.values()):
                    raise P.ProtectedResource("unregistered forum name collision: "+display_slug)
                parent=await exact_channel(rp_parent,discord.CategoryChannel,"category")
                await refresh()
                registry.authorize(g.id,"create",kind="forum",parent=rp_parent)
                group_title=title if len(group)==len(parts) else " / ".join(label for _,label,_ in group)
                tags=rp_scene_tags(raw,registry)
                for label in ("Open Scene","Closed Scene","Completed","NPC Scene"):
                    if label not in tags:tags.append(label)
                f=await g.create_forum(name=name,category=parent,
                    topic=(group_title+" · Open a roleplay scene post, choose its status and respect character agency.")[:1024],
                    overwrites=await resolve_overwrites(g,group[0][2].get("permission_overwrites",[])),
                    nsfw=bool(group[0][2].get("nsfw",False)),default_layout=discord.ForumLayoutType.list_view,
                    available_tags=[discord.ForumTag(name=t) for t in tags[:10]],reason=RP_FINISH_REASON)
                if f.guild.id!=g.id or f.category_id!=rp_parent:raise P.ProtectedResource("created forum parent differs")
                registry.record_created(g.id,f.id,"forum",rp_parent);ids[fkey]=f.id
                await condense_receipt(g,client,W,registry,data);await refresh()
                if fingerprint(live[f.id])!=fp:raise P.ProtectedResource("new forum permission verification failed")
                created_forums+=1;forum_keys.append(fkey)
                f,by=await load_forum(f.id)
                print("NOCTAVIA RP FINISH FORUM",f.id,group_title,flush=True)
            for key,label,row in group:
                if by.get(post_title_key(label)):raise P.ProtectedResource("unexpected existing location post: "+label)
                topic=(row.get("topic") or "").strip()
                if not topic:topic=next((v[key] for v in W.A.locations.LOCATIONS.values() if key in v),"A location in Noctavia.")
                body=topic+f"\n\n**Writing here**\nCreate a new forum post for your scene. Include its specific location, participants, scene status, and any boundaries. Do not dictate other players' actions.\n\n**Original location & existing scene history**\n<#{row['id']}>"
                registry.authorize(g.id,"create",kind="thread",parent=f.id)
                tag=next((tag for tag in f.available_tags if tag.name=="Location Guide"),None)
                kwargs={"applied_tags":[tag]} if tag else {}
                result=await f.create_thread(name=label,embed=W.guide_embed("❦  "+label,body),
                    allowed_mentions=discord.AllowedMentions.none(),reason=RP_FINISH_REASON,auto_archive_duration=10080,**kwargs)
                t=result.thread
                if t.guild.id!=g.id or t.parent_id!=f.id or result.message.author.id!=client.user.id:
                    raise P.ProtectedResource("replacement post creation differs")
                registry.record_created(g.id,t.id,"thread",f.id)
                ids["rp-location-"+key]=t.id
                await condense_receipt(g,client,W,registry,data)
                by[post_title_key(label)]=[t]
                replacement[key]=(f,t);created_posts+=1
                print("NOCTAVIA RP FINISH POST",key,t.id,flush=True)
    # Check all original channel history and threads. Only a channel with
    # zero messages or one exact signed setup guide is eligible. All others
    # retain their full original history and ACL.
    async def setup_only(ch,key):
        if any(t.parent_id==ch.id for t in await g.active_threads()):return None,"active threads"
        try:
            for private in (False,True):
                async for t in ch.archived_threads(limit=1,private=private):
                    return None,"archived threads"
            setup=[]
            async for m in ch.history(limit=None):
                if (m.author.id!=client.user.id or registry.owned.get(m.id)!={"kind":"message","parent":ch.id}
                    or m.content.strip() or m.attachments or m.components or len(m.embeds)!=1):
                    return None,"writing or non-setup messages"
                e=m.embeds[0]
                if (e.footer.text!="In Tenebris, Aeternitas · Location Guide" or len(e.fields)!=1 or e.fields[0].name!="Related lore"
                    or e.image.url or e.thumbnail.url or (e.description or "")!=W.DIV+"\n\n"+(ch.topic or "")+"\n\nWrite directly here, or open a thread for a separate scene. Respect character agency and server rules."):
                    return None,"modified or nonstandard setup material"
                setup.append(m)
                if len(setup)>1:return None,"multiple setup messages"
            children={rid for rid,rec in registry.owned.items() if rec.get("parent")==ch.id}
            if children!={m.id for m in setup}:return None,"unverified registered child history"
            return setup,None
        except (discord.HTTPException,discord.Forbidden):
            return None,"history could not be completely inspected"
    # Build the actual deletion candidates only after verifying a replacement
    # with identical ACLs and the complete exact source setup.
    candidates={};keep={}
    for key,(f,t) in replacement.items():
        row=sources[key];rid=int(row["id"])
        ch=await exact_channel(rid,discord.TextChannel,"channel")
        if fingerprint(live[f.id])!=fingerprint(row):
            keep[key]="different access";continue
        _,starter=await exact_thread(t.id,f.id)
        if not any((row.get("topic") or "").strip() in (e.description or "") for e in starter.embeds):
            keep[key]="replacement is missing original location description";continue
        setup,reason=await setup_only(ch,key)
        if setup is None:
            keep[key]=reason;continue
        # Preserve the original setup guide's exact related-lore field in
        # the replacement. Do not carry obsolete writing instructions over.
        if setup:
            lore=setup[0].embeds[0].fields[0]
            e=starter.embeds[0].copy()
            if not any(field.name==lore.name and field.value==lore.value for field in e.fields):
                e.add_field(name=lore.name,value=lore.value,inline=lore.inline)
                if len(e)>6000:keep[key]="replacement embed limit";continue
                registry.authorize(g.id,"edit",rid=t.id,kind="thread",parent=f.id)
                await starter.edit(embeds=[e,*[old.copy() for old in starter.embeds[1:]]],allowed_mentions=discord.AllowedMentions.none())
                back=await t.fetch_message(t.id)
                if not any(field.name==lore.name and field.value==lore.value for em in back.embeds for field in em.fields):
                    raise P.ProtectedResource("replacement related-lore readback failed: "+key)
        candidates[rid]=(key,ch,f,t,[m.id for m in setup])
    print("NOCTAVIA RP FINISH CANDIDATES",len(candidates),"keep",keep,"skipped",skips,flush=True)
    # Update only the expansion's own published bot messages and forum
    # starters. The source channels and control receipts are excluded.
    # Replacing a mention with the exact same-access thread avoids stale
    # Royal Library, bestiary and location links.
    replacements={rid:row[3].id for rid,row in candidates.items()}
    def replace_text(value):
        if not value:return value
        for old,new in replacements.items():
            value=value.replace(f"<#{old}>",f"<#{new}>")
            value=value.replace(f"https://discord.com/channels/{g.id}/{old}",f"https://discord.com/channels/{g.id}/{new}") if f"https://discord.com/channels/{g.id}/{old}/" not in value else value
        return value
    def mentions_old(value):
        return bool(value and any(f"<#{old}>" in value or f"https://discord.com/channels/{g.id}/{old}" in value for old in replacements))
    edits=0
    if replacements:
        channel_cache={}
        for rid,rec in list(registry.owned.items()):
            if rec["kind"] not in ("message","thread"):continue
            parent=rec["parent"] if rec["kind"]=="message" else rid
            if parent in moving or parent==data["control"]:continue
            # Resolve only this signed resource's channel/thread. Skip old
            # absent metadata records, but never edit another author's post.
            try:
                obj=channel_cache.get(parent)
                if obj is None:
                    obj=await client.fetch_channel(parent)
                    channel_cache[parent]=obj
                if obj.guild.id!=g.id or not isinstance(obj,(discord.TextChannel,discord.Thread)):
                    raise P.ProtectedResource("registered reference parent differs")
                m=await obj.fetch_message(rid)
            except discord.NotFound:continue
            if m.author.id!=client.user.id or m.channel.id!=parent:continue
            content=m.content;new_content=replace_text(content);new_embeds=[];modified=new_content!=content
            for old_embed in m.embeds:
                e=old_embed.copy()
                desc=e.description
                # Remove the legacy section for a source being retired
                # rather than turning it into a self-link.
                if rec["kind"]=="thread":
                    for old,new in replacements.items():
                        if new==rid and desc:
                            desc=desc.replace(f"\n\n**Original location & existing scene history**\n<#{old}>","")
                new_desc=replace_text(desc)
                if new_desc!=e.description:e.description=new_desc;modified=True
                if e.title:
                    title=replace_text(e.title)
                    if title!=e.title:e.title=title;modified=True
                for n,field in enumerate(e.fields):
                    val=replace_text(field.value);name=replace_text(field.name)
                    if val!=field.value or name!=field.name:
                        e.set_field_at(n,name=name,value=val,inline=field.inline);modified=True
                new_embeds.append(e)
            if not modified:
                if mentions_old(content) or any(mentions_old(e.description) or any(mentions_old(f.value) for f in e.fields) for e in m.embeds):
                    raise P.ProtectedResource("a bot reference has a message-specific legacy link; preserve old rooms")
                continue
            # Exact source/origin checks are above; only bot-owned content
            # is changed. Attachments, components and writer posts untouched.
            registry.authorize(g.id,"edit",rid=rid,kind=rec["kind"],parent=rec["parent"])
            kwargs={"allowed_mentions":discord.AllowedMentions.none()}
            if new_content!=content:kwargs["content"]=new_content
            if any(a.to_dict()!=b.to_dict() for a,b in zip(new_embeds,m.embeds)):kwargs["embeds"]=new_embeds
            await m.edit(**kwargs)
            back=await obj.fetch_message(rid)
            if mentions_old(back.content) or any(mentions_old(e.description) or any(mentions_old(f.value) for f in e.fields) for e in back.embeds):
                raise P.ProtectedResource("legacy reference rewrite did not verify")
            edits+=1
    # Delete only those exact rooms whose contents remain setup-only and
    # whose corresponding forum posts and permissions are verified. A
    # fresh history check immediately before each deletion prevents removing
    # a scene written during the preceding reference migration.
    deleted=0;archived=0
    for rid,(key,ch,f,t,setup_ids) in candidates.items():
        await refresh()
        if fingerprint(live[f.id])!=fingerprint(live[rid]):keep[key]="permission change before retirement";continue
        _,starter=await exact_thread(t.id,f.id)
        check,reason=await setup_only(ch,key)
        if check is None or [m.id for m in check]!=setup_ids:
            keep[key]=reason or "setup changed before retirement";continue
        if rid in registry.protected or registry.owned.get(rid)!={"kind":"channel","parent":ch.category_id}:
            raise P.ProtectedResource("retirement target is not exact owned location")
        if check:
            lore=check[0].embeds[0].fields[0]
            if not any(field.name==lore.name and field.value==lore.value for e in starter.embeds for field in e.fields):
                keep[key]="original lore field not preserved";continue
        if not any((ch.topic or "").strip() in (e.description or "") for e in starter.embeds):
            keep[key]="original location topic not preserved";continue
        # Deliberate narrow exception to the no-delete expansion policy.
        # Only the author-requested, inspected setup-only location is removed.
        await ch.delete(reason=RP_FINISH_REASON)
        del expected[str(rid)]
        await refresh()
        for mid in setup_ids:del registry.owned[mid]
        del registry.owned[rid]
        ids[key]=t.id
        ids["rp-location-"+key]=t.id
        await condense_receipt(g,client,W,registry,data)
        deleted+=1
        print("NOCTAVIA RP OLD SETUP CHANNEL RETIRED",key,rid,"replacement",t.id,flush=True)
    # Unconverted/private conflicting locations are untouched. Converted
    # channels with writer content are moved in place to the existing
    # Legacy RP category, preserving every message and original permission.
    for key,reason in keep.items():
        if key not in replacement or not legacy_id:continue
        f,t=replacement[key]
        rid=int(sources[key]["id"])
        if rid not in live:continue
        if fingerprint(live[f.id])!=fingerprint(live[rid]):continue
        ch=await exact_channel(rid,discord.TextChannel,"channel")
        # A writer may have begun a scene after the first audit. Make sure
        # the preserved history is still reachable from its new guide.
        _,starter=await exact_thread(t.id,f.id)
        old_link=f"<#{rid}>"
        if not any(old_link in (e.description or "") for e in starter.embeds):
            e=starter.embeds[0].copy()
            e.description=(e.description or "")+"\n\n**Original location & existing scene history**\n"+old_link
            if len(e.description)>4096:raise P.ProtectedResource("preserved history link exceeds embed limit")
            registry.authorize(g.id,"edit",rid=t.id,kind="thread",parent=f.id)
            await starter.edit(embeds=[e,*[old.copy() for old in starter.embeds[1:]]],allowed_mentions=discord.AllowedMentions.none())
        if int(live[rid].get("parent_id") or 0)==legacy_id:continue
        registry.authorize(g.id,"edit",rid=rid,kind="channel",parent=legacy_id)
        await refresh()
        pos=max((int(row.get("position",0)) for row in live.values() if int(row.get("parent_id") or 0)==legacy_id),default=-1)+1
        await g._state.http.bulk_channel_update(g.id,[{"id":rid,"parent_id":legacy_id,"position":pos,"lock_permissions":False}],reason=RP_FINISH_REASON)
        expected[str(rid)]["parent_id"]=str(legacy_id)
        await refresh()
        registry.owned[rid]={"kind":"channel","parent":legacy_id}
        await condense_receipt(g,client,W,registry,data)
        archived+=1
        print("NOCTAVIA RP HISTORY PRESERVED",key,rid,reason,flush=True)
    if legacy_id and not any(int(row.get("parent_id") or 0)==legacy_id for row in live.values()) and not any(rec.get("parent")==legacy_id for rec in registry.owned.values()):
        legacy=await exact_channel(legacy_id,discord.CategoryChannel,"category")
        await refresh()
        if any(int(row.get("parent_id") or 0)==legacy_id for row in live.values()):raise P.ProtectedResource("legacy category received a channel")
        await legacy.delete(reason=RP_FINISH_REASON)
        del expected[str(legacy_id)]
        await refresh()
        del registry.owned[legacy_id]
        await condense_receipt(g,client,W,registry,data)
        print("NOCTAVIA RP EMPTY LEGACY CATEGORY RETIRED",legacy_id,flush=True)
    # Finish all navigation in the existing directory and roster posts.
    # Link every signed RP partition, including the separate access rooms.
    public_forums={}
    for slug,title,_ in RP_GROUPS:
        public_forums[slug]=[fid for key,fid in ids.items()
            if (key=="rp-forum-"+slug or key.startswith("rp-forum-"+slug+"--"))
            and fid in live and live[fid].get("type")==15 and registry.owned.get(fid,{}).get("kind")=="forum"]
    discover_id=ids.get("discover-noctavia")
    if discover_id and discover_id in live:
        discover=await exact_channel(discover_id,discord.TextChannel,"channel")
        for mid,rec in list(registry.owned.items()):
            if rec!={"kind":"message","parent":discover_id}:continue
            try:m=await discover.fetch_message(mid)
            except discord.NotFound:continue
            if m.author.id!=client.user.id or len(m.embeds)!=1 or m.embeds[0].title!="☾  Discover Noctavia":continue
            e=m.embeds[0].copy();old=e.description or ""
            desc=old.replace("Existing location histories are preserved; the new location guides link back to them. Private scenes keep their existing permissions.",
                "Existing roleplay with writing remains preserved in Legacy RP. Superseded setup-only locations use their new forum guides. Private scenes keep their existing permissions.")
            missing=[f"• <#{fid}>" for _,fids in public_forums.items() for fid in fids if f"<#{fid}>" not in desc]
            if missing:desc+="\n\n**Additional roleplay forums**\n"+"\n".join(missing)
            if desc!=old:
                e.description=desc
                if len(e.description)>4096:raise P.ProtectedResource("Discover directory text limit")
                registry.authorize(g.id,"edit",rid=m.id,kind="message",parent=discover_id)
                await m.edit(embed=e,allowed_mentions=discord.AllowedMentions.none())
                back=await discover.fetch_message(m.id)
                if back.embeds[0].description!=desc:raise P.ProtectedResource("Discover forum link readback failed")
            break
    roster_id=ids.get("noctavia-rosters")
    if roster_id and roster_id in live:
        roster=await exact_channel(roster_id,discord.ForumChannel,"forum")
        _,by=await load_forum(roster.id)
        for title,slugs in (("Royal Family & Available Positions",("royal-palace",)),
            ("Ancient Houses",("ancient-houses","noble-society")),("High Sanctum & Clergy",("high-sanctum",)),("Royal Guard",("royal-guard",))):
            ts=by.get(post_title_key(title),[])
            if len(ts)!=1:continue
            t,m=await exact_thread(ts[0].id,roster.id)
            if len(m.embeds)!=1:continue
            e=m.embeds[0].copy();old=e.description or ""
            desc=old.replace("Private house locations remain in their existing permission-restricted channels.",
                "House locations retain their individual access restrictions.")
            missing=[f"<#{fid}>" for slug in slugs for fid in public_forums.get(slug,[]) if f"<#{fid}>" not in desc]
            if missing:desc+="\n\n**Roleplay locations**\n"+" · ".join(missing)
            if desc!=old:
                e.description=desc
                if len(desc)>4096:raise P.ProtectedResource("roster directory text limit")
                registry.authorize(g.id,"edit",rid=t.id,kind="thread",parent=roster.id)
                await m.edit(embed=e,allowed_mentions=discord.AllowedMentions.none())
                back=await t.fetch_message(t.id)
                if back.embeds[0].description!=desc:raise P.ProtectedResource("roster link readback failed")
    await refresh()
    print("NOCTAVIA RP FINISH COMPLETE","new forums",created_forums,"new posts",created_posts,"deleted setup rooms",deleted,
        "archived histories",archived,"reference edits",edits,"kept",keep,"skipped",skips,"already",len(already),"unavailable",unavailable,flush=True)
    return created_forums,created_posts,deleted,archived,edits,keep,skips,unavailable


# Public Noctavia access. The existing server-wide verified role is selected
# explicitly by authorized staff. Never change a guild role or category.
PUBLIC_NOCTAVIA_KEYS=frozenset((
    "royal-library","bestiary-field-guide","races-and-species","character-guide",
    "character-dossiers","royal-registry","plotting-and-connections",
    "guilds-and-organizations","chronicles","discover-noctavia","noctavia-rosters",
    "noctavia-npc-encounters","the-capital","capital-streets","inn-and-tavern",
    "forest-of-ostrahn","vauclaire-basin","lake-orsanne","dravennic-range",
    "coast-of-merault","the-borderlands",
))
PUBLIC_RP_GROUPS=frozenset(("the-capital","forest-of-ostrahn","vauclaire-basin",
    "lake-orsanne","dravennic-range","coast-of-merault","the-borderlands"))
ACCESS_VIEW=discord.Permissions(view_channel=True).value
ACCESS_READ=discord.Permissions(read_message_history=True).value
ACCESS_WRITE=discord.Permissions(send_messages=True,send_messages_in_threads=True,
    create_public_threads=True,create_private_threads=True).value

def access_effective(row,role,default):
    perms=default.permissions.value|role.permissions.value
    if perms&discord.Permissions(administrator=True).value:
        return discord.Permissions.all().value
    acl={int(o["id"]):o for o in row.get("permission_overwrites",[]) if int(o["type"])==0}
    for rid in dict.fromkeys((default.id,role.id)):
        o=acl.get(rid,{})
        perms=(perms&~int(o.get("deny",0)))|int(o.get("allow",0))
    return perms

async def access_context(g,client,W):
    if g.id!=P.DESTINATION:raise P.ProtectedResource("wrong server")
    raw=await g._state.http.get_all_guild_channels(g.id)
    roles=await g.fetch_roles()
    registry,data=await signed_noctavia(g,client,W,raw)
    if not registry.complete:raise P.ProtectedResource("Noctavia import incomplete")
    rolemap={r.id:r for r in roles}
    default=rolemap[g.id]
    live={int(c["id"]):c for c in raw}
    access_id=data["role_ids"].get("Noctavia · Access")
    access_role=rolemap.get(access_id)
    if not access_role or registry.owned.get(access_id,{}).get("kind")!="role":
        raise P.ProtectedResource("Noctavia access role unavailable")
    public={};restricted={};seen=set()
    for key,cid in sorted(data["channel_ids"].items()):
        row=live.get(cid);rec=registry.owned.get(cid)
        if not row or cid in seen or row.get("type") not in (0,15):continue
        parent=int(row.get("parent_id") or 0)
        kind="channel" if row["type"]==0 else "forum"
        if rec!={"kind":kind,"parent":parent} or cid in registry.protected:continue
        if registry.owned.get(parent)!={"kind":"category","parent":None} or parent not in live:continue
        cat=live[parent]["name"]
        slug=key.removeprefix("rp-forum-").split("--",1)[0] if key.startswith("rp-forum-") else ""
        candidate=key in PUBLIC_NOCTAVIA_KEYS or slug in PUBLIC_RP_GROUPS
        allowed=(candidate and not row.get("nsfw",False)
            and "legacy" not in normalized(cat) and "administration" not in normalized(cat)
            and access_effective(row,access_role,default)&ACCESS_VIEW)
        seen.add(cid)
        (public if allowed else restricted)[cid]=(key,row,cat)
    return raw,roles,registry,public,restricted,access_role

async def noctavia_access_audit(g,client,W,actor=None):
    if actor is not None and not await W.A.may_import(g,actor):
        raise P.ProtectedResource("authorized Equinox staff only")
    raw,roles,registry,public,restricted,access_role=await access_context(g,client,W)
    default=next(r for r in roles if r.id==g.id)
    existing=[r for r in roles if r.id!=g.id and r.id not in registry.owned and not r.managed
        and not r.permissions.administrator]
    candidates=[]
    for r in existing:
        # Report actual access, without guessing which role signifies rules acceptance.
        visible=sum(bool(access_effective(row,r,default)&ACCESS_VIEW) for _,row,_ in public.values())
        candidates.append({"name":r.name,"id":r.id,"visible":visible})
    names=[r.name for r in roles if r.id in registry.owned]
    summary={"public":len(public),"restricted":len(restricted),"noctavia_roles":names,
        "everyone_visible":sum(bool(access_effective(row,default,default)&ACCESS_VIEW)
            for _,row,_ in public.values()),"existing_roles":candidates,
        "public_keys":[key for key,_,_ in public.values()],
        "restricted_keys":[key for key,_,_ in restricted.values()]}
    print("NOCTAVIA ACCESS AUDIT "+json.dumps(summary,ensure_ascii=False),flush=True)
    return summary


# Exact live-readback targets from the Dec 19 Equinox role review. Staff have
# approved opening the original member-facing channels to the existing Verified
# role. The missing import receipt is NOT recreated or treated as authorization
# for any other resource; these nine IDs and their original parents are fixed.
VERIFIED_ACCESS_ROLE=1572768385593376901
UNVERIFIED_ACCESS_ROLE=1573035098398396497
VERIFIED_ACCESS_REPAIR=(
    (1583303210607706152,1583303202894381146,"royal-library",15,False),
    (1583329751450263616,1583303202894381146,"chronicles",15,False),
    (1583329756974161981,1583303202894381146,"chronicle-submissions",0,True),
    (1583305259718156349,1583305251799175180,"character-guide",0,False),
    (1583305270056984656,1583305251799175180,"character-applications",15,True),
    (1583305503289905272,1583305251799175180,"character-dossiers",15,False),
    (1583305525934686360,1583305251799175180,"plotting-and-connections",0,True),
    (1583501784087793830,1583305251799175180,"discover-noctavia",0,False),
    (1583501795043311829,1583305251799175180,"rosters",15,False),
)
def access_channel_key(n):
    # Small caps and Discord's separator are purely presentation.
    n=normalized(n).replace(" & ","-and-").replace("&","-and-")
    return n.split("・",1)[-1].strip()

async def repair_verified_noctavia(g,client,W,actor,verified_role):
    if g.id!=P.DESTINATION or not await W.A.may_import(g,actor):
        raise P.ProtectedResource("authorized Equinox staff only")
    if verified_role.id!=VERIFIED_ACCESS_ROLE:
        raise P.ProtectedResource("select the existing Verified role")
    roles=await g.fetch_roles()
    rm={r.id:r for r in roles};role=rm.get(VERIFIED_ACCESS_ROLE);unverified=rm.get(UNVERIFIED_ACCESS_ROLE)
    default=rm[g.id]
    if role is None or role.name!="Verified" or role.managed or role.permissions.administrator or unverified is None or unverified.name!="Unverified":
        raise P.ProtectedResource("verified/unverified role identity changed; review manually")
    raw=await g._state.http.get_all_guild_channels(g.id)
    live={int(c["id"]):c for c in raw}
    planned=[];already=[]
    for cid,parent,key,kind,member_post in VERIFIED_ACCESS_REPAIR:
        c=live.get(cid);cat=live.get(parent)
        expected_cat="Royal Library" if parent==1583303202894381146 else "Inhabitants"
        if not c or not cat or cat.get("type")!=4 or normalized(cat["name"])!=normalized("☾ ɴᴏᴄᴛᴀᴠɪᴀ | "+expected_cat):
            raise P.ProtectedResource("audited Noctavia category unavailable: "+key)
        if c.get("type")!=kind or int(c.get("parent_id") or 0)!=parent or access_channel_key(c["name"])!=key or c.get("nsfw",False):
            raise P.ProtectedResource("audited Noctavia channel identity changed: "+key)
        if access_effective(c,default,default)&ACCESS_VIEW or access_effective(c,unverified,default)&ACCESS_VIEW:
            raise P.ProtectedResource("rules gate no longer matches the audit: "+key)
        if access_effective(c,role,default)&ACCESS_VIEW and access_effective(c,role,default)&ACCESS_READ:
            already.append(key);continue
        prior=next((x for x in c.get("permission_overwrites",[]) if int(x["id"])==role.id and int(x["type"])==0),{})
        allow=int(prior.get("allow",0))|ACCESS_VIEW|ACCESS_READ
        deny=int(prior.get("deny",0))&~(ACCESS_VIEW|ACCESS_READ)
        # Restore the three originally member-post portals. Reference channels
        # remain read-only. Preserve the explicit rights of all other roles.
        if member_post:
            allowed_write=discord.Permissions(send_messages=True,send_messages_in_threads=True,
                create_public_threads=True).value
            allow|=allowed_write
            deny&=~allowed_write
            private=discord.Permissions(create_private_threads=True).value
            allow&=~private;deny|=private
        else:
            allow&=~ACCESS_WRITE;deny|=ACCESS_WRITE
        planned.append((cid,parent,key,c,allow,deny))
    opened=[]
    for cid,parent,key,c,allow,deny in planned:
        before=await g._state.http.get_all_guild_channels(g.id)
        old=next((x for x in before if int(x["id"])==cid),None)
        if not old or int(old.get("parent_id") or 0)!=parent or acl_fingerprint(old.get("permission_overwrites",[]))!=acl_fingerprint(c.get("permission_overwrites",[])):
            raise P.ProtectedResource("channel changed since audit: "+key)
        ch=await client.fetch_channel(cid)
        if ch.guild.id!=g.id or ch.category_id!=parent:raise P.ProtectedResource("channel identity differs")
        await ch.set_permissions(role,overwrite=discord.PermissionOverwrite.from_pair(discord.Permissions(allow),discord.Permissions(deny)),
            reason="Restore approved Verified visibility to nine audited Noctavia member-facing channels")
        after=await g._state.http.get_all_guild_channels(g.id)
        new=next((x for x in after if int(x["id"])==cid),None)
        expected={x for x in acl_fingerprint(c.get("permission_overwrites",[])) if not (x[0]==role.id and x[1]==0)}
        expected.add((role.id,0,allow,deny))
        if (not new or set(acl_fingerprint(new.get("permission_overwrites",[])))!=expected
            or not access_effective(new,role,default)&ACCESS_VIEW
            or access_effective(new,unverified,default)&ACCESS_VIEW
            or access_effective(new,default,default)&ACCESS_VIEW):
            raise P.ProtectedResource("permission readback differs: "+key)
        opened.append(key)
    print("NOCTAVIA VERIFIED ACCESS REPAIR COMPLETE",opened,"already",already,flush=True)
    return opened,already,[]

async def noctavia_access_open(g,client,W,actor,verified_role):
    if not await W.A.may_import(g,actor):raise P.ProtectedResource("authorized Equinox staff only")
    try:
        raw,roles,registry,public,restricted,access_role=await access_context(g,client,W)
    except P.ProtectedResource:
        return await repair_verified_noctavia(g,client,W,actor,verified_role)
    rolemap={r.id:r for r in roles};default=rolemap[g.id]
    role=rolemap.get(verified_role.id)
    if (role is None or role.id==g.id or role.id in registry.owned or role.managed
        or role.permissions.administrator or role.id in P.ERRIAD_STAFF):
        raise P.ProtectedResource("choose the existing ordinary rules-accepted role, not a staff, bot or kingdom role")
    if not public:raise P.ProtectedResource("no verified public Noctavia channels")
    updated=[];already=[];skipped=[]
    for cid,(key,row,cat) in public.items():
        everyone=access_effective(row,default,default)
        if everyone&ACCESS_VIEW:
            skipped.append(key+" (already visible to newcomers; review server gate)")
            continue
        perms=access_effective(row,role,default)
        if perms&ACCESS_VIEW and perms&ACCESS_READ:
            already.append(key);continue
        current={int(o["id"]):o for o in row.get("permission_overwrites",[]) if int(o["type"])==0}
        prior=current.get(role.id,{})
        allow=int(prior.get("allow",0))|ACCESS_VIEW|ACCESS_READ
        deny=int(prior.get("deny",0))&~(ACCESS_VIEW|ACCESS_READ)
        if not perms&ACCESS_VIEW:
            # New readers get read-only access. Preserve any previously explicit
            # permission grant, and don't strip writes from existing writers.
            write_deny=ACCESS_WRITE&~allow
            unsafe=False
            for rid,o in current.items():
                old_role=rolemap.get(rid)
                if not old_role or old_role.id in (role.id,g.id) or old_role.permissions.administrator:continue
                effective=access_effective(row,old_role,default)
                if effective&ACCESS_VIEW and effective&write_deny&~int(o["allow"]):
                    unsafe=True;break
            if unsafe:
                skipped.append(key+" (existing writer permissions need review)");continue
            deny|=write_deny
        fresh=await g._state.http.get_all_guild_channels(g.id)
        current_row=next((c for c in fresh if int(c["id"])==cid),None)
        if current_row is None or current_row.get("parent_id")!=row.get("parent_id") or acl_fingerprint(current_row.get("permission_overwrites",[]))!=acl_fingerprint(row.get("permission_overwrites",[])):
            raise P.ProtectedResource("permissions changed during review; rerun before continuing")
        ch=await client.fetch_channel(cid)
        if ch.guild.id!=g.id or ch.category_id!=int(row["parent_id"]) or not isinstance(ch,(discord.TextChannel,discord.ForumChannel)):
            raise P.ProtectedResource("Noctavia channel identity changed")
        overwrite=discord.PermissionOverwrite.from_pair(discord.Permissions(allow),discord.Permissions(deny))
        await ch.set_permissions(role,overwrite=overwrite,reason="Approved Noctavia visibility for rules-accepted members; preserve private channels")
        readback=await client.fetch_channel(cid)
        target=readback.overwrites_for(role)
        if target.pair()[0].value!=allow or target.pair()[1].value!=deny:
            raise P.ProtectedResource("permission readback differed; review before continuing")
        expected={x for x in acl_fingerprint(row.get("permission_overwrites",[])) if not (x[0]==role.id and x[1]==0)}
        expected.add((role.id,0,allow,deny))
        actual={(r.id,0 if isinstance(r,discord.Role) else 1,p.pair()[0].value,p.pair()[1].value)
                for r,p in readback.overwrites.items()}
        if actual!=expected:raise P.ProtectedResource("another overwrite changed; review before continuing")
        updated.append(key)
    print("NOCTAVIA ACCESS COMPLETE",role.name,role.id,"opened",updated,"already visible",already,"skipped",skipped,flush=True)
    return updated,already,skipped


async def noctavia_live_access_audit(g,client,W,actor=None):
    if g.id!=P.DESTINATION or (actor is not None and not await W.A.may_import(g,actor)):
        raise P.ProtectedResource("authorized Equinox staff only")
    raw=await g._state.http.get_all_guild_channels(g.id)
    roles=await g.fetch_roles()
    default=next(r for r in roles if r.id==g.id)
    parents={int(c["id"]):c["name"] for c in raw if c.get("type")==4
             and "noctavia" in normalized(c["name"])}
    children=[c for c in raw if int(c.get("parent_id") or 0) in parents and c.get("type") in (0,15)]
    general=[c for c in children if not any(x in normalized(parents[int(c["parent_id"])])
        for x in ("administration","legacy"))]
    counts=[{"name":r.name,"id":r.id,"visible":sum(bool(access_effective(c,r,default)&ACCESS_VIEW) for c in general),
        "managed":r.managed,"admin":r.permissions.administrator} for r in roles if not r.managed]
    print("NOCTAVIA LIVE ACCESS ROLES "+json.dumps({"total_nonadmin_channels":len(general),
        "roles":counts},ensure_ascii=False),flush=True)
    for pid,cat in parents.items():
        rows=[]
        for c in children:
            if int(c["parent_id"])!=pid:continue
            allows=[r.name for r in roles if not r.managed and not r.permissions.administrator
                and access_effective(c,r,default)&ACCESS_VIEW]
            rows.append({"id":int(c["id"]),"name":c["name"],"visible_to":allows,"nsfw":c.get("nsfw",False)})
        print("NOCTAVIA LIVE ACCESS CATEGORY "+json.dumps({"category":cat,"id":pid,"channels":rows},ensure_ascii=False),flush=True)
    return {"registry_verified":False,"public":len(general),"restricted":len(children)-len(general),
        "everyone_visible":sum(bool(access_effective(c,default,default)&ACCESS_VIEW) for c in general),
        "existing_roles":counts,"category_names":list(parents.values())}

async def startup_noctavia_access_audit(client,W):
    try:
        g=client.get_guild(P.DESTINATION)
        if g is not None:await noctavia_access_audit(g,client,W)
    except Exception as exc:
        print("NOCTAVIA ACCESS AUDIT STOPPED",type(exc).__name__,str(exc),flush=True)
        try:
            if g is not None:await noctavia_live_access_audit(g,client,W)
        except Exception as fallback_error:
            print("NOCTAVIA LIVE ACCESS AUDIT STOPPED",type(fallback_error).__name__,str(fallback_error),flush=True)



# Public directory repair for the exact legacy-to-forum pairs verified in
# Equinox's live channel audit. No channel, role, permission or writer message
# is changed. The obsolete import receipt is not used as proof of ownership.
NAV_LEGACY_PARENT=1583502397395697734
NAV_RP_PARENT=1583305779199344681
NAV_LIBRARY=1583303210607706152
NAV_LIBRARY_PARENT=1583303202894381146
NAV_ROUTES=(
    (1583304247385137277,"guard-barracks",1583502034869686462,"royal-guard"),
    (1583304480710074418,"military-council",1583502034869686462,"royal-guard"),
    (1583304508669300887,"noble-parlour",1583501815692001481,"noble-society"),
    (1583304735002460352,"noble-assembly",1583501815692001481,"noble-society"),
    (1583329401448177675,"the-capital",1583502065295163422,"the-capital"),
    (1583329407324389529,"capital-streets",1583502065295163422,"the-capital"),
    (1583329413469311086,"inn-and-tavern",1583502065295163422,"the-capital"),
    (1583329474706145380,"forest-of-ostrahn",1583502102179750059,"forest-of-ostrahn"),
    (1583329482671001753,"vauclaire-basin",1583502123100807208,"vauclaire-basin"),
    (1583329492175429632,"lake-orsanne",1583502143799820439,"lake-orsanne"),
    (1583329497502056550,"dravennic-range",1583502298443812884,"dravennic-range"),
    (1583329502841544845,"coast-of-merault",1583502319251751132,"coast-of-merault"),
    (1583329508075905024,"the-borderlands",1583502337933185155,"the-borderlands"),
)
NAV_INDEX_ADDITIONS={
    "Field Guide":((1583476725432713367,1583303221408174242,"races-and-species",15),),
    "Inhabitants":((1583501784087793830,1583305251799175180,"discover-noctavia",0),
        (1583501795043311829,1583305251799175180,"rosters",15)),
    "Crownlands":((1583501805696983140,NAV_RP_PARENT,"npc-encounters",0),),
}

def fix_noctavia_mentions(value,replacements):
    if not value:return value
    for old,new in replacements.items():
        value=value.replace(f"<#{old}>",f"<#{new}>")
        value=value.replace(f"https://discord.com/channels/{P.DESTINATION}/{old}",
                            f"https://discord.com/channels/{P.DESTINATION}/{new}")
    # Remove duplicates where two retired rooms now share the same forum.
    if " · " in value:
        parts=value.split(" · ")
        value=" · ".join(p for i,p in enumerate(parts) if not (p.startswith("<#") and p.endswith(">") and p in parts[:i]))
    return value

async def repair_noctavia_navigation(g,client,W,actor,additional=None):
    if g.id!=P.DESTINATION or not await W.A.may_import(g,actor):
        raise P.ProtectedResource("authorized Equinox staff only")
    roles=await g.fetch_roles()
    rolemap={r.id:r for r in roles};default=rolemap[g.id];verified=rolemap.get(VERIFIED_ACCESS_ROLE)
    if verified is None or verified.name!="Verified" or verified.managed:
        raise P.ProtectedResource("Verified role unavailable")
    raw=await g._state.http.get_all_guild_channels(g.id);live={int(c["id"]):c for c in raw}
    def require(cid,parent,key,kind):
        row=live.get(cid);p=live.get(parent)
        if (not row or not p or p.get("type")!=4 or "noctavia" not in normalized(p["name"])
            or row.get("type")!=kind or int(row.get("parent_id") or 0)!=parent
            or access_channel_key(row["name"])!=key):
            raise P.ProtectedResource("navigation destination changed: "+key)
        if not access_effective(row,verified,default)&ACCESS_VIEW:
            raise P.ProtectedResource("Verified cannot see navigation destination: "+key)
        return row
    require(NAV_LIBRARY,NAV_LIBRARY_PARENT,"royal-library",15)
    replacements={}
    for old,oldkey,new,key in NAV_ROUTES:
        source=live.get(old)
        if source and (int(source.get("parent_id") or 0)!=NAV_LEGACY_PARENT
                       or access_channel_key(source["name"])!=oldkey):
            raise P.ProtectedResource("old RP room no longer matches archived location: "+oldkey)
        require(new,NAV_RP_PARENT,key,15)
        replacements[old]=new
    for items in NAV_INDEX_ADDITIONS.values():
        for cid,parent,key,kind in items:
            if cid==1583501784087793830 and int(live[cid].get('parent_id') or 0)==NAV_LIBRARY_PARENT:parent=NAV_LIBRARY_PARENT
            require(cid,parent,key,kind)
    if additional:replacements.update(additional)
    forum_ids={NAV_LIBRARY,*replacements.values()}
    forums={}
    for cid in forum_ids:
        f=await client.fetch_channel(cid)
        if not isinstance(f,discord.ForumChannel) or f.guild.id!=g.id:
            raise P.ProtectedResource("forum identity changed")
        forums[cid]=f
    threads={fid:{} for fid in forum_ids}
    for t in await g.active_threads():
        if t.parent_id in threads:threads[t.parent_id][t.id]=t
    for f in forums.values():
        async for t in f.archived_threads(limit=None):
            if t.parent_id!=f.id:raise P.ProtectedResource("archived forum parent differs")
            threads[f.id][t.id]=t
    exact_index="Start here · Library index"
    volume_names={post_title_key(k+" · "+v[0]) for k,v in W.lib.VOLUMES.items()}
    matches=[t for t in threads[NAV_LIBRARY].values() if post_title_key(t.name)==post_title_key(exact_index)]
    if len(matches)!=1:raise P.ProtectedResource("library index is missing or ambiguous")
    selected=[]
    for t in threads[NAV_LIBRARY].values():
        if post_title_key(t.name) in volume_names or t.id==matches[0].id:
            selected.append((t,"index" if t.id==matches[0].id else "volume"))
    route_names={new:key for _,_,new,key in NAV_ROUTES}
    location_titles={slug:{post_title_key(label) for _,label in parts} for slug,_,parts in RP_GROUPS}
    for fid,key in route_names.items():
        for t in threads[fid].values():
            if post_title_key(t.name) in location_titles.get(key,set()):selected.append((t,"location"))
    edits=[];skips=[]
    for t,kind in selected:
        m=await t.fetch_message(t.id)
        if m.author.id!=client.user.id or m.channel.id!=t.id or len(m.embeds)!=1:
            if kind=="index":raise P.ProtectedResource("library index is not the Architect's original embed")
            skips.append(t.name+" (not the original Architect guide)");continue
        old=m.embeds[0];e=old.copy()
        if kind=="index" and (not old.title or "In Tenebris, Aeternitas" not in (old.footer.text or "")):
            raise P.ProtectedResource("library index marker differs")
        if kind=="location":
            desc=e.description or ""
            updated=desc
            for oid in replacements:
                updated=updated.replace("**Original location & existing scene history**\n"+f"<#{oid}>",
                    "**Scene history**\nEarlier writing is preserved in Legacy RP. Ask staff if you need an archived scene.")
            e.description=fix_noctavia_mentions(updated,replacements)
        elif e.description:
            e.description=fix_noctavia_mentions(e.description,replacements)
        for index,f in enumerate(e.fields):
            value=fix_noctavia_mentions(f.value,replacements)
            if kind=="index":
                for cid,_,_,_ in NAV_INDEX_ADDITIONS.get(f.name,()):
                    if f"<#{cid}>" not in value:value+=" · "+f"<#{cid}>"
            if value!=f.value:e.set_field_at(index,name=f.name,value=value,inline=f.inline)
        if e.to_dict()==old.to_dict():continue
        if len(e)>6000 or any(len(f.value)>1024 for f in e.fields) or len(e.description or "")>4096:
            raise P.ProtectedResource("navigation edit exceeds Discord embed limits")
        edits.append((t,m,e))
    # Check the original index's stale links and required additions before edits.
    index_edit=next((e for t,m,e in edits if t.id==matches[0].id),None)
    if index_edit is None:
        m=await matches[0].fetch_message(matches[0].id)
        if any(f"<#{oid}>" in str(m.embeds[0].to_dict()) for oid in replacements):
            raise P.ProtectedResource("library index needs editing but is archived or unavailable")
    changed=[]
    for t,m,e in edits:
        fresh=await t.fetch_message(m.id)
        if fresh.author.id!=client.user.id or fresh.embeds[0].to_dict()!=m.embeds[0].to_dict():
            raise P.ProtectedResource("reference changed during review: "+t.name)
        state=await client.fetch_channel(t.id)
        if not isinstance(state,discord.Thread) or state.parent_id!=t.parent_id:
            raise P.ProtectedResource("reference thread identity differs: "+t.name)
        was_archived=state.archived
        was_locked=state.locked
        try:
            if was_archived:
                await state.edit(archived=False,reason="Temporarily reopen the Architect's reference post solely to repair stale links")
            await m.edit(embed=e,allowed_mentions=discord.AllowedMentions.none())
            back=await t.fetch_message(m.id)
            if back.embeds[0].description!=e.description or [(x.name,x.value) for x in back.embeds[0].fields]!=[(x.name,x.value) for x in e.fields]:
                raise P.ProtectedResource("updated link readback differed: "+t.name)
            changed.append(t.name)
        finally:
            if was_archived:
                await state.edit(archived=True,locked=was_locked,reason="Restore the reference post's original archive and lock state")
                restored=await client.fetch_channel(t.id)
                if not restored.archived or restored.locked!=was_locked:
                    raise P.ProtectedResource("archive state readback differs: "+t.name)
    print("NOCTAVIA NAVIGATION REPAIR COMPLETE",len(changed),changed,"skips",skips,flush=True)
    return changed,skips



# Read-only layout and public guide-format audit. Do not inspect player RP
# messages, protected channels or foreign guilds. A limited sample of public
# reference starter metadata describes formatting without copying prose.
async def audit_equniox_formats(g,client,W,actor=None):
    if g.id!=P.DESTINATION or (actor is not None and not await W.A.may_import(g,actor)):
        raise P.ProtectedResource("Equinox staff only")
    raw=await g._state.http.get_all_guild_channels(g.id);roles=await g.fetch_roles()
    rolemap={r.id:r for r in roles};default=rolemap[g.id];verified=rolemap.get(VERIFIED_ACCESS_ROLE)
    if not verified or verified.name!="Verified":raise P.ProtectedResource("Verified role unavailable")
    parents={int(c["id"]):c for c in raw if c.get("type")==4}
    active=await g.active_threads()
    report=[]
    ref_samples={"history-and-lore","gods-and-religion","life-in-erriad","races-and-species",
        "bestiary","the-monarchy","the-royal-court","nobility","royal-decrees",
        "character-applications","character-guide","rosters","guilds-and-organizations"}
    for pid,p in sorted(parents.items(),key=lambda a:a[1].get("position",0)):
        name=normalized(p["name"])
        if not any(k in name for k in ("erriad","noctavia","living world","shared systems","getting started")):continue
        channels=[]
        for row in sorted(raw,key=lambda c:c.get("position",0)):
            if int(row.get("parent_id") or 0)!=pid or row.get("type") not in (0,15):continue
            key=access_channel_key(row["name"])
            is_visible=bool(access_effective(row,verified,default)&ACCESS_VIEW)
            channels.append({"id":str(row["id"]),"name":row["name"],"kind":row["type"],"verified":is_visible,
                "tags":[t.get("name") for t in row.get("available_tags",[])],"topic":(row.get("topic") or "")[:140]})
        record={"category":p["name"],"id":str(pid),"channels":channels}
        report.append(record)
        # Split metadata into one log per channel if a category is too long.
        print("EQUINOX FORMAT CATEGORY "+json.dumps({"category":p["name"],"id":str(pid),"channels":[{"id":x["id"],"name":x["name"],"kind":x["kind"],"verified":x["verified"]} for x in channels]},ensure_ascii=False),flush=True)
        for c in channels:
            if c["kind"]!=15 or not c["verified"] or access_channel_key(c["name"]).split("⋮")[-1] not in (ref_samples|{"history-and-lore","gods-and-religion","the-erriadian-way","species-and-races","noble-houses","catalogue","cartography","guilds-and-groups","character-profiles"}):continue
            try:
                f=await client.fetch_channel(int(c["id"]))
                if not isinstance(f,discord.ForumChannel) or f.guild.id!=g.id:continue
                posts={t.id:t for t in active if t.parent_id==f.id}
                async for t in f.archived_threads(limit=8):
                    if t.parent_id==f.id:posts[t.id]=t
                samples=[]
                for t in list(posts.values())[:12]:
                    # Only describe reference starts, not subsequent comments.
                    m=await t.fetch_message(t.id)
                    headings=[line.strip()[:85] for line in m.content.splitlines() if line.lstrip().startswith(("#","**","__"))][:8]
                    samples.append({"title":t.name,"archived":t.archived,"pinned":bool(t.flags.pinned),"embeds":len(m.embeds),
                        "fields":[z.name for e in m.embeds for z in e.fields][:12],
                        "headings":headings,"attachments":len(m.attachments),
                        "images":sum(bool(e.image.url or e.thumbnail.url) for e in m.embeds)+sum(bool(a.content_type and a.content_type.startswith("image/")) for a in m.attachments),
                        "template":any(q in (t.name+" "+m.content[:1000]).casefold() for q in ("template","application","form","apply"))})
                print("EQUINOX FORMAT FORUM "+json.dumps({"category":p["name"],"name":c["name"],"id":c["id"],"tags":c["tags"],"topic":c["topic"],"posts":samples},ensure_ascii=False),flush=True)
            except Exception as exc:
                print("EQUINOX FORMAT SAMPLE SKIPPED",c["name"],type(exc).__name__,flush=True)
    return report

async def startup_equniox_format_audit(client,W):
    try:
        g=client.get_guild(P.DESTINATION)
        if g:await audit_equniox_formats(g,client,W)
    except Exception as exc:
        print("EQUINOX FORMAT AUDIT STOPPED",type(exc).__name__,str(exc),flush=True)


# Equinox's December 19 audited Noctavia layout. All resource IDs are fixed
# to the observed Noctavia categories, never to Erriad or a foreign guild.
SIMPLE_FIELD=1583303221408174242
SIMPLE_CROWN=1583303477105266708
SIMPLE_INHABITANTS=1583305251799175180
SIMPLE_RP=1583305779199344681
SIMPLE_APPLICATIONS=1583305270056984656
SIMPLE_ROSTERS=1583501795043311829
SIMPLE_SPECIES=1583476725432713367
SIMPLE_DISCOVER=1583501784087793830
SIMPLE_REGISTRY=1583305515956572173
SIMPLE_BESTIARY=1583303228831961209
SIMPLE_GROUPS=(
    ("noble-houses","✦・ɴᴏʙʟᴇ-ʜᴏᴜꜱᴇꜱ","Ancient Houses",SIMPLE_FIELD,True,(
        (1583304743999119487,"house-dauvren","House D’Auvren"),
        (1583304751355797545,"house-vardonne","House Vardonne"),
        (1583304766262616184,"house-draust","House Draust"),
        (1583304999231033344,"house-bellecour","House Bellecour"),
        (1583305009204826133,"house-mornavec","House Mornavec"),
        (1583305021783539732,"house-ordelain","House Ordelain"))),
    ("royal-palace","✦・ʀᴏʏᴀʟ-ᴘᴀʟᴀᴄᴇ","Royal Palace",SIMPLE_RP,False,(
        (1583303487901540402,"throne-room","Throne Room"),
        (1583303716004433932,"royal-ballroom","Royal Ballroom"),
        (1583303725487886417,"council-chamber","Council Chamber"),
        (1583303741983948882,"diplomatic-chambers","Diplomatic Chambers"))),
    ("high-sanctum","✦・ʜɪɢʜ-ꜱᴀɴᴄᴛᴜᴍ","High Sanctum",SIMPLE_RP,False,(
        (1583303985664761926,"cathedral-and-temples","Cathedral & Temples"),
        (1583303995953389690,"clerical-council","Clerical Council"),
        (1583304228804501724,"the-inquisition","The Inquisition"))),
    ("behind-the-veil","✦・ʙᴇʜɪɴᴅ-ᴛʜᴇ-ᴠᴇɪʟ","Behind the Veil",SIMPLE_RP,False,(
        (1583329518091903108,"velvet-parlour","Velvet Parlour"),
        (1583329524563574826,"velvet-salons","Velvet Salons"),
        (1583329728905871500,"the-whisper-market","The Whisper Market"))),
)
SIMPLE_FORM_LABELS={
    "character":"Character application","royal":"Royal position","house":"Noble house position",
    "clergy":"High Sanctum position","guard":"Royal Guard position"
}
SIMPLE_FORM_BUTTONS={"character":"Apply for a character","royal":"Apply for a royal spot",
    "house":"Apply to a noble house","clergy":"Apply to the Sanctum","guard":"Apply to the Guard"}
SIMPLE_MARK="Noctavia • Public application • Pending staff review"
SIMPLE_REASON="Approved Noctavia consolidation; preserve all existing writing and role permissions"

class NoctaviaApplicationModal(discord.ui.Modal):
    def __init__(self,kind):
        super().__init__(title=SIMPLE_FORM_LABELS[kind],timeout=300)
        self.kind=kind
        self.name=discord.ui.TextInput(label="Character name",max_length=100)
        self.details=discord.ui.TextInput(label="Species, age & character pronouns",max_length=200)
        self.position=discord.ui.TextInput(label="Desired title, position or organization",placeholder="For a general character, simply enter Citizen.",max_length=160)
        self.summary=discord.ui.TextInput(label="Character concept and relevant history",style=discord.TextStyle.paragraph,max_length=1000)
        self.sheet=discord.ui.TextInput(label="Character profile or sheet link / notes",style=discord.TextStyle.paragraph,max_length=1000,required=False)
        for component in (self.name,self.details,self.position,self.summary,self.sheet):self.add_item(component)
    async def on_submit(self,i):
        await i.response.defer(ephemeral=True,thinking=True)
        try:
            if i.guild_id!=P.DESTINATION or not isinstance(i.user,discord.Member):
                raise P.ProtectedResource("Equinox members only")
            if VERIFIED_ACCESS_ROLE not in {r.id for r in i.user.roles} and not i.user.guild_permissions.administrator:
                raise P.ProtectedResource("Accept the server rules before submitting an application")
            f=await i.client.fetch_channel(SIMPLE_APPLICATIONS)
            if not isinstance(f,discord.ForumChannel) or f.guild.id!=P.DESTINATION or f.category_id!=SIMPLE_INHABITANTS:
                raise P.ProtectedResource("Application forum unavailable; contact staff")
            if not f.permissions_for(i.user).view_channel:
                raise P.ProtectedResource("You do not have access to the public application forum")
            e=discord.Embed(title="♛  "+SIMPLE_FORM_LABELS[self.kind],description="**Pending staff review**\nSubmitting does not reserve a position, approve a character, or grant a title.",color=0x722638)
            e.add_field(name="Submitted by",value=f"<@{i.user.id}>",inline=False)
            for label,value in (("Character",self.name.value),("Species, age & pronouns",self.details.value),
                ("Desired position",self.position.value),("Concept & history",self.summary.value),("Character sheet / notes",self.sheet.value or "Not supplied")):
                e.add_field(name=label,value=value[:1024],inline=False)
            e.set_footer(text=SIMPLE_MARK)
            tags=[t for t in f.available_tags if t.name.casefold() in ("pending","pending review","application")][:1]
            if f.flags.require_tag and not tags:raise P.ProtectedResource("Staff must select a pending application tag")
            result=await f.create_thread(name=(SIMPLE_FORM_LABELS[self.kind]+" · "+self.name.value)[:100],
                embed=e,applied_tags=tags,auto_archive_duration=10080,allowed_mentions=discord.AllowedMentions.none(),
                reason="Member-submitted public Noctavia application pending staff review")
            if result.thread.guild.id!=P.DESTINATION or result.thread.parent_id!=SIMPLE_APPLICATIONS:
                raise P.ProtectedResource("Application destination readback differs")
            await i.followup.send("Application submitted for staff review: "+result.thread.mention+
                "\nIt is visible to verified members. Staff will decide whether the requested position is available; no automatic claim was made.",ephemeral=True,allowed_mentions=discord.AllowedMentions.none())
        except Exception as exc:
            await i.followup.send("Application was not confirmed: "+str(exc)+". Contact staff before retrying.",ephemeral=True)

class NoctaviaApplicationView(discord.ui.View):
    def __init__(self,kinds=None):
        super().__init__(timeout=None)
        for k in kinds or tuple(SIMPLE_FORM_LABELS):
            b=discord.ui.Button(label=SIMPLE_FORM_BUTTONS[k],style=discord.ButtonStyle.primary if k=="character" else discord.ButtonStyle.secondary,
                custom_id="noctavia:public-application:"+k)
            async def callback(i,kind=k):
                if i.guild_id!=P.DESTINATION or not isinstance(i.user,discord.Member):
                    return await i.response.send_message("Equinox members only.",ephemeral=True)
                if VERIFIED_ACCESS_ROLE not in {r.id for r in i.user.roles} and not i.user.guild_permissions.administrator:
                    return await i.response.send_message("Accept the server rules before applying.",ephemeral=True)
                await i.response.send_modal(NoctaviaApplicationModal(kind))
            b.callback=callback
            self.add_item(b)

async def simple_forum_posts(g,f):
    posts={t.id:t for t in await g.active_threads() if t.parent_id==f.id}
    async for t in f.archived_threads(limit=None):
        if t.parent_id!=f.id:raise P.ProtectedResource("foreign archived forum post")
        posts[t.id]=t
    return posts

async def simple_edit_reference(client,t,m,embed,*,view=None,pin=False,attachments=None):
    if t.guild.id!=P.DESTINATION or m.author.id!=client.user.id or m.channel.id!=t.id:
        raise P.ProtectedResource("reference identity changed")
    fresh=await client.fetch_channel(t.id)
    if not isinstance(fresh,discord.Thread) or fresh.parent_id!=t.parent_id:raise P.ProtectedResource("thread identity changed")
    original_archived=fresh.archived;original_locked=fresh.locked
    try:
        if original_archived:await fresh.edit(archived=False,reason=SIMPLE_REASON)
        kwargs={"embed":embed,"allowed_mentions":discord.AllowedMentions.none()}
        if view is not None:kwargs["view"]=view
        if attachments is not None:kwargs["attachments"]=attachments
        await m.edit(**kwargs)
        result=await t.fetch_message(m.id)
        if result.embeds[0].title!=embed.title or result.embeds[0].description!=embed.description:
            raise P.ProtectedResource("reference edit readback differs")
        if pin:
            try:await fresh.edit(pinned=True,reason="Keep the application form easy to find")
            except (discord.HTTPException,TypeError):print("NOCTAVIA FORM PIN UNAVAILABLE",t.name,flush=True)
        return result
    finally:
        if original_archived and not pin:
            await fresh.edit(archived=True,locked=original_locked,reason="Restore original archive status")

def simple_member_form_note(kinds):
    return "\n\n**Apply for a position**\nUse the button below to open a short form. Your submission will appear in <#"+str(SIMPLE_APPLICATIONS)+">, visible to verified members, for staff review. A submission does not reserve or award a position."

async def simple_forms(g,client,W):
    notes=0
    app=await client.fetch_channel(SIMPLE_APPLICATIONS);rosters=await client.fetch_channel(SIMPLE_ROSTERS)
    if not isinstance(app,discord.ForumChannel) or app.guild.id!=g.id or app.category_id!=SIMPLE_INHABITANTS:
        raise P.ProtectedResource("application forum identity differs")
    if not isinstance(rosters,discord.ForumChannel) or rosters.guild.id!=g.id or rosters.category_id!=SIMPLE_INHABITANTS:
        raise P.ProtectedResource("roster forum identity differs")
    targets=(
        (app,{"Start here · Character application template":tuple(SIMPLE_FORM_LABELS)}),
        (rosters,{"Character Directory":("character",),"Royal Family & Available Positions":("royal",),
            "Ancient Houses":("house",),"High Sanctum & Clergy":("clergy",),"Royal Guard":("guard",)})
    )
    for f,mapping in targets:
        posts=await simple_forum_posts(g,f)
        for title,kinds in mapping.items():
            found=[t for t in posts.values() if post_title_key(t.name)==post_title_key(title)]
            if len(found)!=1:raise P.ProtectedResource("reference form target missing or ambiguous: "+title)
            t=found[0];m=await t.fetch_message(t.id)
            if m.author.id!=client.user.id or len(m.embeds)!=1:raise P.ProtectedResource("form target is not a bot reference")
            e=m.embeds[0].copy()
            if "**Apply for a position**" not in (e.description or ""):
                e.description=(e.description or "")+simple_member_form_note(kinds)
            if len(e.description)>4096:raise P.ProtectedResource("existing form too long; review manually")
            await simple_edit_reference(client,t,m,e,view=NoctaviaApplicationView(kinds),pin=(f.id==app.id))
            notes+=1
    # The existing royal slot register holds the live availability list. Add
    # one clear button without replacing any slot or claim message.
    registry=await client.fetch_channel(SIMPLE_REGISTRY)
    if not isinstance(registry,discord.TextChannel) or registry.guild.id!=g.id or registry.category_id not in (SIMPLE_CROWN,SIMPLE_INHABITANTS):
        raise P.ProtectedResource("royal register identity differs")
    title="♛  Apply for a Royal Dignity"
    existing=[]
    async for m in registry.history(limit=35):
        if m.author.id==client.user.id and len(m.embeds)==1 and m.embeds[0].title==title:existing.append(m)
    if len(existing)>1:raise P.ProtectedResource("duplicate royal application button")
    e=W.guide_embed(title,"The Sacred Twelve have a fixed number of offices. Read the current availability above; submit a request for staff approval. "+simple_member_form_note(("royal",)))
    if existing:
        await existing[0].edit(embed=e,view=NoctaviaApplicationView(("royal",)),allowed_mentions=discord.AllowedMentions.none())
    else:
        m=await registry.send(embed=e,view=NoctaviaApplicationView(("royal",)),allowed_mentions=discord.AllowedMentions.none())
        try:await m.pin(reason="Keep the existing royal application form visible")
        except discord.HTTPException:pass
    return notes+1

async def simple_species_images(g,client,W):
    f=await client.fetch_channel(SIMPLE_SPECIES)
    if not isinstance(f,discord.ForumChannel) or f.guild.id!=g.id or f.category_id!=SIMPLE_FIELD:
        raise P.ProtectedResource("species guide identity differs")
    art_data=json.loads(Path(__file__).with_name("species_art.json").read_text(encoding="utf-8"))
    posts=await simple_forum_posts(g,f);verified=0;added=0;skips=[]
    for title,heading,_ in SPECIES_POSTS:
        if title.startswith("Start here"):continue
        candidates=[t for t in posts.values() if post_title_key(t.name)==post_title_key(title)]
        if len(candidates)!=1:skips.append(title);continue
        t=candidates[0];m=await t.fetch_message(t.id)
        if m.author.id!=client.user.id or len(m.embeds)!=1 or m.embeds[0].title!="❦  "+heading:
            skips.append(title);continue
        e=m.embeds[0].copy()
        if e.image.url or e.thumbnail.url:
            verified+=1;continue
        data=base64.b64decode(art_data[title],validate=True)
        if not data.startswith(b"\xff\xd8\xff") or len(data)>500_000:raise P.ProtectedResource("original species portrait validation failed")
        filename="noctavia-"+title.lower().replace(" ","-")+".jpg"
        current=list(m.attachments)
        if not any(a.filename==filename for a in current):
            current.append(discord.File(io.BytesIO(data),filename=filename))
        e.set_image(url="attachment://"+filename)
        back=await simple_edit_reference(client,t,m,e,attachments=current)
        if not any(a.filename==filename for a in back.attachments):
            raise P.ProtectedResource("species image attachment not verified: "+title)
        added+=1;verified+=1
    print("NOCTAVIA SPECIES STARTERS",verified,"added",added,"review",skips,flush=True)
    return verified,added,skips

async def simple_noctavia(g,client,W,actor):
    if g.id!=P.DESTINATION or not await W.A.may_import(g,actor):
        raise P.ProtectedResource("authorized Equinox staff only")
    roles=await g.fetch_roles();rm={r.id:r for r in roles}
    verified=rm.get(VERIFIED_ACCESS_ROLE);unverified=rm.get(UNVERIFIED_ACCESS_ROLE);default=rm[g.id]
    if not verified or verified.name!="Verified" or not unverified or unverified.name!="Unverified":
        raise P.ProtectedResource("existing verification roles unavailable; no new roles were created")
    async def snapshot():
        return {int(c["id"]):c for c in await g._state.http.get_all_guild_channels(g.id)}
    live=await snapshot()
    for pid,title in ((SIMPLE_FIELD,"Field Guide"),(SIMPLE_CROWN,"Sacred Crown"),
                       (SIMPLE_RP,"Kingdom RP"),(SIMPLE_INHABITANTS,"Inhabitants"),
                       (NAV_LIBRARY_PARENT,"Royal Library"),(NAV_LEGACY_PARENT,"Legacy RP")):
        row=live.get(pid)
        if not row or row.get("type")!=4 or normalized(row["name"])!=normalized("☾ ɴᴏᴄᴛᴀᴠɪᴀ | "+title):
            raise P.ProtectedResource("audited Noctavia category changed: "+title)
    archive=await client.fetch_channel(NAV_LEGACY_PARENT)
    if not isinstance(archive,discord.CategoryChannel) or archive.guild.id!=g.id or access_effective(live[NAV_LEGACY_PARENT],verified,default)&ACCESS_VIEW:
        raise P.ProtectedResource("legacy category is not staff-restricted")
    marker="Noctavia • Current directory • "
    new_links={};forums=[];preserved=[];archived=[];skips=[]
    for slug,name,title,dest,reference,items in SIMPLE_GROUPS:
        live=await snapshot()
        parent=await client.fetch_channel(dest)
        sources=[]
        for cid,key,label in items:
            row=live.get(cid)
            origin=SIMPLE_RP if slug=="behind-the-veil" else SIMPLE_CROWN
            if not row or row.get("type")!=0 or int(row.get("parent_id") or 0) not in (origin,NAV_LEGACY_PARENT) or access_channel_key(row["name"])!=key or row.get("nsfw",False):
                raise P.ProtectedResource("audited source location changed: "+key)
            sources.append((row,key,label))
        active_sources=[row for row,_,_ in sources if int(row["parent_id"])!=NAV_LEGACY_PARENT]
        matching=[c for c in live.values() if c.get("type")==15 and int(c.get("parent_id") or 0)==dest and access_channel_key(c["name"])==slug]
        if len(matching)>1:raise P.ProtectedResource("duplicate forum: "+title)
        if matching:
            row=matching[0]
            if not (row.get("topic") or "").startswith(marker+slug+" · "):
                raise P.ProtectedResource("existing forum not created by this layout repair: "+title)
            forum=await client.fetch_channel(int(row["id"]))
        else:
            if not active_sources:raise P.ProtectedResource("no active source rooms for "+title)
            if not reference and len({tuple(acl_fingerprint(row.get("permission_overwrites",[]))) for row in active_sources})!=1:
                skips.append(title+" (differing permissions; existing rooms preserved)")
                continue
            base=live[SIMPLE_BESTIARY] if reference else active_sources[0]
            if (not access_effective(base,verified,default)&ACCESS_VIEW or access_effective(base,unverified,default)&ACCESS_VIEW):
                skips.append(title+" (rules gate differs; no new forum)")
                continue
            ow=await resolve_overwrites(g,base.get("permission_overwrites",[]))
            if reference:
                ow[verified]=discord.PermissionOverwrite(view_channel=True,read_message_history=True,
                    send_messages=False,send_messages_in_threads=False,create_public_threads=False,create_private_threads=False)
            topic=marker+slug+" · "+("Read the individual house records and apply for a position. All appointments require staff approval." if reference else "Open a scene post and identify your location and participants.")
            forum=await g.create_forum(name=name,category=parent,topic=topic,overwrites=ow,
               nsfw=False,default_layout=discord.ForumLayoutType.list_view,reason=SIMPLE_REASON)
            print("NOCTAVIA SIMPLE FORUM CREATED",forum.id,title,flush=True)
        if not isinstance(forum,discord.ForumChannel) or forum.guild.id!=g.id or forum.category_id!=dest:
            raise P.ProtectedResource("created forum identity differs")
        live=await snapshot();frow=live.get(forum.id)
        if not frow or not access_effective(frow,verified,default)&ACCESS_VIEW or access_effective(frow,unverified,default)&ACCESS_VIEW:
            raise P.ProtectedResource("new forum visibility not verified")
        posts=await simple_forum_posts(g,forum)
        for row,key,label in sources:
            found=[t for t in posts.values() if post_title_key(t.name)==post_title_key(label)]
            if len(found)>1:raise P.ProtectedResource("duplicate location post: "+label)
            if found:
                starter=await found[0].fetch_message(found[0].id)
                if starter.author.id!=client.user.id or not starter.embeds or starter.embeds[0].title!="❦  "+label:
                    raise P.ProtectedResource("existing post identity differs: "+label)
            else:
                location=(row.get("topic") or "").strip() or next((values[key] for values in W.A.locations.LOCATIONS.values() if key in values),"Noctavian location.")
                body=location+"\n\n"+("**House registry**\nFamily history and titles develop through staff-approved lore. Consult <#"+str(SIMPLE_REGISTRY)+"> for the fixed royal dignities. House membership is not automatically granted."+simple_member_form_note(("house",)) if reference else "**Roleplay**\nCreate a new scene post in this forum. Name the location and participants; respect character agency and server rules.")
                e=W.guide_embed("❦  "+label,body)
                kwargs={"view":NoctaviaApplicationView(("house",))} if reference else {}
                result=await forum.create_thread(name=label,embed=e,auto_archive_duration=10080,allowed_mentions=discord.AllowedMentions.none(),reason=SIMPLE_REASON,**kwargs)
                if result.thread.parent_id!=forum.id or result.message.author.id!=client.user.id:
                    raise P.ProtectedResource("new guide identity differs")
                posts[result.thread.id]=result.thread
                print("NOCTAVIA SIMPLE GUIDE",forum.id,result.thread.id,label,flush=True)
            new_links[int(row["id"])]=forum.id
        # All replacement guides are verified before touching original rooms.
        for row,key,label in sources:
            cid=int(row["id"])
            if int(row["parent_id"])==NAV_LEGACY_PARENT:continue
            ch=await client.fetch_channel(cid)
            if not isinstance(ch,discord.TextChannel) or ch.guild.id!=g.id or ch.category_id!=int(row["parent_id"]):
                raise P.ProtectedResource("location changed before archival")
            setup_only=True;count=0
            # Anything beyond the small original location headers is treated
            # as real history, including unknown bot-authored lore.
            topic=(row.get("topic") or "").strip()
            async for m in ch.history(limit=4):
                count+=1
                known_header=bool(topic and all(topic in (e.description or "") for e in m.embeds))
                if (m.author.id!=client.user.id or m.attachments or not m.embeds or count>3
                    or (not known_header and not any("Write directly here" in (e.description or "") for e in m.embeds))):
                    setup_only=False;break
            if setup_only:
                if any(t.parent_id==cid for t in await g.active_threads()):setup_only=False
                else:
                    try:
                        async for _ in ch.archived_threads(limit=1):
                            setup_only=False;break
                    except discord.HTTPException:setup_only=False
            if setup_only:
                try:
                    async for _ in ch.archived_threads(limit=1,private=True):
                        setup_only=False;break
                except discord.HTTPException:setup_only=False
            # Only empty/setup-only rooms inherit the existing private archive
            # permissions. Real writing stays accessible under its original ACL.
            print("NOCTAVIA SIMPLE ARCHIVE PROPOSED",cid,key,"setup_only",setup_only,
                "original_acl",json.dumps(row.get("permission_overwrites",[])),flush=True)
            before=await snapshot()
            if not before.get(cid) or acl_fingerprint(before[cid].get("permission_overwrites",[]))!=acl_fingerprint(row.get("permission_overwrites",[])):
                raise P.ProtectedResource("source permissions changed: "+key)
            await ch.edit(category=archive,sync_permissions=setup_only,reason=SIMPLE_REASON)
            after=await snapshot();back=after.get(cid)
            if not back or int(back.get("parent_id") or 0)!=NAV_LEGACY_PARENT:
                raise P.ProtectedResource("archive move readback failed: "+key)
            if not setup_only and acl_fingerprint(back.get("permission_overwrites",[]))!=acl_fingerprint(row.get("permission_overwrites",[])):
                raise P.ProtectedResource("historical room permissions changed unexpectedly")
            if setup_only and access_effective(back,verified,default)&ACCESS_VIEW:
                raise P.ProtectedResource("setup-only archived room remains visible; review")
            (archived if setup_only else preserved).append(key)
        forums.append((title,forum.id))
    # Align public navigation with Erriad: one library landing page, a
    # character/position hub, field guides and regional RP. Keep the original
    # channel IDs, content, and exact permission overwrites.
    for cid,old,dest,key in ((SIMPLE_DISCOVER,SIMPLE_INHABITANTS,NAV_LIBRARY_PARENT,"discover-noctavia"),
                            (SIMPLE_REGISTRY,SIMPLE_CROWN,SIMPLE_INHABITANTS,"royal-registry"),
                            (1583303966777806972,SIMPLE_CROWN,SIMPLE_RP,"private-residences")):
        live=await snapshot();row=live.get(cid)
        if not row or row.get("type")!=0 or access_channel_key(row["name"])!=key:
            raise P.ProtectedResource("directory channel identity changed: "+key)
        pid=int(row.get("parent_id") or 0)
        if pid==dest:continue
        if pid!=old:raise P.ProtectedResource("directory channel has unexpected parent: "+key)
        ch=await client.fetch_channel(cid);parent=await client.fetch_channel(dest)
        await ch.edit(category=parent,sync_permissions=False,reason=SIMPLE_REASON)
        back=(await snapshot()).get(cid)
        if not back or int(back.get("parent_id") or 0)!=dest or acl_fingerprint(back.get("permission_overwrites",[]))!=acl_fingerprint(row.get("permission_overwrites",[])):
            raise P.ProtectedResource("directory move readback differs: "+key)
    # Add application forms and original species artwork to the established posts.
    form_count=await simple_forms(g,client,W)
    await clean_noctavia_index(g,client,W,actor)
    try:
        image_count,images_added,image_skips=await simple_species_images(g,client,W)
    except (discord.HTTPException,P.ProtectedResource) as exc:
        image_count=0;images_added=0;image_skips=["Portrait check needs review: "+str(exc)]
        print("NOCTAVIA PORTRAIT CHECK PAUSED",str(exc),flush=True)
    # Refresh the existing Discover embed, never recreate the channel or duplicate it.
    discover=await client.fetch_channel(SIMPLE_DISCOVER)
    async for m in discover.history(limit=25):
        if m.author.id!=client.user.id or len(m.embeds)!=1 or m.embeds[0].title!="☾  Discover Noctavia":continue
        e=m.embeds[0].copy()
        old=e.description or ""
        updated=fix_noctavia_mentions(old,new_links)
        missing=[f"• {title} — <#{fid}>" for title,fid in forums if f"<#{fid}>" not in updated]
        if missing:updated+="\n\n**Court and house directories**\n"+"\n".join(missing)
        updated=updated.replace("Existing location histories are preserved; the new location guides link back to them. Private scenes keep their existing permissions.",
            "Earlier writing is preserved in Legacy RP; rooms with player writing retain their original access. Use current forums for new scenes.")
        if "<#"+str(SIMPLE_APPLICATIONS)+">" not in updated:updated+="\n\n**Apply for a position**\n<#"+str(SIMPLE_APPLICATIONS)+">"
        if updated!=old:
            if len(updated)>4096:raise P.ProtectedResource("Discover directory exceeds embed limit")
            e.description=updated
            await m.edit(embed=e,allowed_mentions=discord.AllowedMentions.none())
        break
    changed,nav_skips=await repair_noctavia_navigation(g,client,W,actor,additional=new_links)
    print("NOCTAVIA SIMPLE COMPLETE",forums,"archived",archived,"history preserved",preserved,
        "forms",form_count,"species portraits",image_count,"navigation",len(changed),"review",skips+image_skips+nav_skips,flush=True)
    return forums,archived,preserved,form_count,image_count,images_added,len(changed),skips+image_skips+nav_skips



# A standalone library-index refresh. It deliberately depends on live
# destinations, not deleted/archived location IDs, portraits, or the prior
# import receipt. Only the Architect's original library index is edited.
CLEAN_DIRECTORY=(
    ("Start here",(
        ("Discover Noctavia",1583501784087793830,"discover-noctavia"),
        ("Character guide",1583305259718156349,"character-guide"),
        ("Applications",1583305270056984656,"character-applications"),
        ("Rosters",1583501795043311829,"rosters"))),
    ("Field guide",(
        ("Species & races",1583476725432713367,"races-and-species"),
        ("Bestiary",1583303228831961209,"bestiary-field-guide"),
        ("Noble houses",1583918522785071124,"noble-houses"),
        ("Guilds & organizations",1583305763772956672,"guilds-and-organizations"))),
    ("Inhabitants",(
        ("Character profiles",1583305503289905272,"character-dossiers"),
        ("Royal positions",1583305515956572173,"royal-registry"),
        ("Plotting & connections",1583305525934686360,"plotting-and-connections"))),
    ("Kingdom roleplay",(
        ("Royal Palace",1583918789333090386,"royal-palace"),
        ("High Sanctum",1583919042576781456,"high-sanctum"),
        ("Royal Guard",1583502034869686462,"royal-guard"),
        ("Noble Society",1583501815692001481,"noble-society"),
        ("The Capital",1583502065295163422,"the-capital"),
        ("Forest of Ostrahn",1583502102179750059,"forest-of-ostrahn"),
        ("Vauclaire Basin",1583502123100807208,"vauclaire-basin"),
        ("Lake Orsanne",1583502143799820439,"lake-orsanne"),
        ("Dravennic Range",1583502298443812884,"dravennic-range"),
        ("Coast of Merault",1583502319251751132,"coast-of-merault"),
        ("The Borderlands",1583502337933185155,"the-borderlands"),
        ("Behind the Veil",1583919290116079636,"behind-the-veil"),
        ("NPC encounters",1583501805696983140,"npc-encounters"))),
    ("Chronicles",(
        ("Read the chronicles",1583329751450263616,"chronicles"),
        ("Submit a story or event",1583329756974161981,"chronicle-submissions"))),
)
async def clean_noctavia_index(g,client,W,actor):
    if g.id!=P.DESTINATION or not await W.A.may_import(g,actor):
        raise P.ProtectedResource("authorized Equinox staff only")
    roles=await g.fetch_roles();rolemap={r.id:r for r in roles};default=rolemap[g.id]
    verified=rolemap.get(VERIFIED_ACCESS_ROLE)
    if not verified or verified.name!="Verified" or verified.managed:
        raise P.ProtectedResource("existing Verified role unavailable")
    raw=await g._state.http.get_all_guild_channels(g.id);live={int(c["id"]):c for c in raw}
    librow=live.get(NAV_LIBRARY)
    if not librow or librow.get("type")!=15 or access_channel_key(librow["name"])!="royal-library":
        raise P.ProtectedResource("original Royal Library unavailable")
    original_parent=live.get(int(librow.get("parent_id") or 0))
    if not original_parent or "noctavia" not in normalized(original_parent["name"]) or not access_effective(librow,verified,default)&ACCESS_VIEW:
        raise P.ProtectedResource("library visibility or category changed")
    forum=await client.fetch_channel(NAV_LIBRARY)
    if not isinstance(forum,discord.ForumChannel) or forum.guild.id!=g.id:
        raise P.ProtectedResource("library identity differs")
    posts=await simple_forum_posts(g,forum)
    matches=[t for t in posts.values() if post_title_key(t.name)==post_title_key("Start here · Library index")]
    if len(matches)!=1:raise P.ProtectedResource("original library index missing or ambiguous")
    t=matches[0];m=await t.fetch_message(t.id)
    if m.author.id!=client.user.id or m.channel.id!=t.id or len(m.embeds)!=1 or "In Tenebris, Aeternitas" not in (m.embeds[0].footer.text or ""):
        raise P.ProtectedResource("index is not the original Architect reference")
    def link(label,cid):
        return f"[{label}](https://discord.com/channels/{g.id}/{cid})"
    # Preserve and verify all ten real manuscript threads before touching the
    # index. A partial library never silently loses a volume from its directory.
    volumes=[]
    for key,vol in W.lib.VOLUMES.items():
        title=key+" · "+vol[0]
        candidates=[p for p in posts.values() if post_title_key(p.name)==post_title_key(title)]
        if len(candidates)!=1:
            raise P.ProtectedResource("volume unavailable or ambiguous: "+title)
        book=candidates[0];starter=await book.fetch_message(book.id)
        if starter.author.id!=client.user.id or book.parent_id!=forum.id or not starter.embeds:
            raise P.ProtectedResource("volume reference identity differs: "+title)
        volumes.append(f"**{key}** · "+link(vol[0],book.id))
    if len(volumes)!=10:raise P.ProtectedResource("ten-volume index not verified")
    sections={};skipped=[]
    for section,items in CLEAN_DIRECTORY:
        links=[]
        for label,cid,key in items:
            row=live.get(cid)
            parent=live.get(int(row.get("parent_id") or 0)) if row else None
            if (not row or row.get("type") not in (0,15) or access_channel_key(row["name"])!=key
                or not parent or (not "noctavia" in normalized(parent["name"])) or "legacy" in normalized(parent["name"])
                or "administration" in normalized(parent["name"]) or row.get("nsfw",False)
                or not access_effective(row,verified,default)&ACCESS_VIEW):
                skipped.append(label);continue
            links.append(link(label,cid))
        if links:sections[section]=" · ".join(links)
    if not sections.get("Start here") or not sections.get("Field guide") or not sections.get("Kingdom roleplay"):
        raise P.ProtectedResource("public navigation destinations unavailable")
    old=m.embeds[0]
    e=old.copy()
    e.clear_fields()
    e.title="♛  The Royal Library of Noctavia"
    e.description="*In Tenebris, Aeternitas*\n\nBegin with the short reference in each volume. The complete manuscript is attached in its post. Proposed details are not canon until approved."
    e.add_field(name="Start here",value=sections.pop("Start here"),inline=False)
    e.add_field(name="The ten volumes",value="\n".join(volumes),inline=False)
    for section,value in sections.items():
        if len(value)>1024:
            # Split long roleplay sections at links, never within a URL.
            chunks=[];current=""
            for item in value.split(" · "):
                next_value=current+" · "+item if current else item
                if len(next_value)>1024:chunks.append(current);current=item
                else:current=next_value
            if current:chunks.append(current)
            for idx,chunk in enumerate(chunks):e.add_field(name=section if idx==0 else "Outlying locations",value=chunk,inline=False)
        else:e.add_field(name=section,value=value,inline=False)
    if len(e)>6000 or len(e.fields)>25:raise P.ProtectedResource("clean index exceeds Discord embed limits")
    if e.to_dict()!=old.to_dict():
        back=await simple_edit_reference(client,t,m,e)
        if [(f.name,f.value) for f in back.embeds[0].fields]!=[(f.name,f.value) for f in e.fields]:
            raise P.ProtectedResource("index link readback differs")
    print("NOCTAVIA CLEAN INDEX COMPLETE",t.id,"volumes",len(volumes),"sections",len(e.fields),"skipped",skipped,flush=True)
    return t.id,len(volumes),sum(1 for _,items in CLEAN_DIRECTORY for label,_,_ in items if label not in skipped),skipped



# Verify every Discord navigation reference in the Architect's public Noctavia
# setup messages. Never read private RP threads or modify member-authored prose.
import re
LINK_RE=re.compile(r"<#(?P<mention>\d{17,20})>|https?://(?:www\.)?discord(?:app)?\.com/channels/(?P<guild>\d{17,20})/(?P<channel>\d{17,20})(?:/(?P<message>\d{17,20}))?",re.IGNORECASE)
LEGACY_LINK_GUIDES={
    1583304247385137277:(1583502049180524565,1583502034869686462,"Guard Barracks"),
    1583304480710074418:(1583502057296498729,1583502034869686462,"Military Council"),
    1583304508669300887:(1583501825007419483,1583501815692001481,"Noble Parlour"),
    1583304735002460352:(1583501831269785693,1583501815692001481,"Noble Assembly"),
    1583329401448177675:(1583502081577189467,1583502065295163422,"The Capital"),
    1583329407324389529:(1583502088544198757,1583502065295163422,"Capital Streets & Markets"),
    1583329413469311086:(1583502094894366851,1583502065295163422,"Inns & Taverns"),
    1583329474706145380:(1583502112745328692,1583502102179750059,"Forest of Ostrahn"),
    1583329482671001753:(1583502134459105462,1583502123100807208,"Vauclaire Basin"),
    1583329492175429632:(1583502157921919007,1583502143799820439,"Lake Orsanne"),
    1583329497502056550:(1583502307965014048,1583502298443812884,"Dravennic Range"),
    1583329502841544845:(1583502331167907993,1583502319251751132,"Coast of Merault"),
    1583329508075905024:(1583502347374432460,1583502337933185155,"The Borderlands"),
    1583304743999119487:(1583918526140252252,1583918522785071124,"House D’Auvren"),
    1583304751355797545:(1583918527037833349,1583918522785071124,"House Vardonne"),
    1583304766262616184:(1583918528560373862,1583918522785071124,"House Draust"),
    1583304999231033344:(1583918529181122782,1583918522785071124,"House Bellecour"),
    1583305009204826133:(1583918530104131696,1583918522785071124,"House Mornavec"),
    1583305021783539732:(1583918531341328559,1583918522785071124,"House Ordelain"),
    1583303487901540402:(1583918792692600844,1583918789333090386,"Throne Room"),
    1583303716004433932:(1583918793019760784,1583918789333090386,"Royal Ballroom"),
    1583303725487886417:(1583918794202550383,1583918789333090386,"Council Chamber"),
    1583303741983948882:(1583918795112718390,1583918789333090386,"Diplomatic Chambers"),
    1583303985664761926:(1583919047282794557,1583919042576781456,"Cathedral & Temples"),
    1583303995953389690:(1583919048096219287,1583919042576781456,"Clerical Council"),
    1583304228804501724:(1583919048750665839,1583919042576781456,"The Inquisition"),
    1583329518091903108:(1583919293236641945,1583919290116079636,"Velvet Parlour"),
    1583329524563574826:(1583919294738333902,1583919290116079636,"Velvet Salons"),
    1583329728905871500:(1583919296734560337,1583919290116079636,"The Whisper Market"),
}
GUIDE_REFERENCE_FORUMS={NAV_LIBRARY,SIMPLE_APPLICATIONS,SIMPLE_ROSTERS,SIMPLE_SPECIES,SIMPLE_BESTIARY,
    1583305763772956672,1583329751450263616,1583305503289905272,1583918522785071124}
def audit_label(text):
    return " ".join(re.sub(r"[^a-z0-9]+"," ",access_channel_key(text).casefold()).split())
def message_navigation_parts(m):
    yield ("content",m.content or "")
    for i,e in enumerate(m.embeds):
        yield (f"embed {i} description",e.description or "")
        yield (f"embed {i} title",e.title or "")
        if e.url:yield (f"embed {i} URL",e.url)
        if e.author.url:yield (f"embed {i} author URL",e.author.url)
        for j,f in enumerate(e.fields):
            yield (f"embed {i} field {j}: {f.name}",f.value)
    for row in m.components:
        for button in getattr(row,"children",()) or ():
            if getattr(button,"url",None):
                yield ("button: "+str(getattr(button,"label","link")),button.url)

def repair_reference_text(value,source_id,verified_routes):
    if not value:return value
    for oid,(dest,parent,title) in verified_routes.items():
        # Don't relabel an archived-history link as a link to a newly-created
        # guide. The old history is not replicated in the new location post.
        value=value.replace("**Original location & existing scene history**\n"+f"<#{oid}>",
            "**Scene history**\nEarlier writing remains preserved in Legacy RP. Ask staff if you need access to the archived room.")
    def replace(match):
        old=int(match.group("mention") or match.group("channel"))
        if old not in verified_routes:return match.group(0)
        if match.group("guild") and int(match.group("guild"))!=P.DESTINATION:return match.group(0)
        if match.group("message"):return match.group(0) # An old message permalink is not a new guide.
        dest,parent,title=verified_routes[old]
        if dest==source_id:
            # Avoid an accidental self-link in a location guide.
            return title
        url=f"https://discord.com/channels/{P.DESTINATION}/{dest}"
        if match.group("mention"):return f"[{title}]({url})"
        return url
    return LINK_RE.sub(replace,value)

async def audit_noctavia_links(g,client,W,actor=None,repair=False):
    if g.id!=P.DESTINATION or (actor is not None and not await W.A.may_import(g,actor)):
        raise P.ProtectedResource("authorized Equinox staff only")
    if repair and actor is None:raise P.ProtectedResource("explicit staff authorization required for edits")
    roles=await g.fetch_roles();rm={r.id:r for r in roles}
    default=rm[g.id];verified=rm.get(VERIFIED_ACCESS_ROLE)
    if not verified or verified.name!="Verified":raise P.ProtectedResource("Verified role identity differs")
    raw=await g._state.http.get_all_guild_channels(g.id);live={int(c["id"]):c for c in raw}
    public_parents={cid for cid,row in live.items() if row.get("type")==4 and "noctavia" in normalized(row["name"])
        and "legacy" not in normalized(row["name"]) and "administration" not in normalized(row["name"])}
    public={cid:row for cid,row in live.items() if row.get("type") in (0,15)
        and int(row.get("parent_id") or 0) in public_parents and access_effective(row,verified,default)&ACCESS_VIEW}
    target_cache={};permalink_cache={};scan_errors=[];issues=[];routes={}
    aliases={}
    def add_alias(label,cid):
        key=audit_label(label)
        if key:aliases.setdefault(key,set()).add(cid)
    for section,entries in CLEAN_DIRECTORY:
        for label,cid,key in entries:
            if cid in live:add_alias(label,cid)
    for cid,row in live.items():
        if row.get("type") in (0,15):add_alias(row["name"],cid)
    async def destination(cid):
        if cid in target_cache:return target_cache[cid]
        row=live.get(cid)
        if row is not None:
            if row.get("type") not in (0,5,15,16):
                result=(False,"not a readable text/forum channel",row.get("name",""))
            elif not access_effective(row,verified,default)&ACCESS_VIEW:
                result=(False,"not visible to Verified",row.get("name",""))
            elif not access_effective(row,verified,default)&ACCESS_READ:
                result=(False,"Verified cannot read history",row.get("name",""))
            else:result=(True,"",row.get("name",""))
        else:
            try:
                ch=await client.fetch_channel(cid)
                if not isinstance(ch,discord.Thread) or ch.guild.id!=g.id:
                    result=(False,"not a public thread in Equinox",getattr(ch,"name",""))
                elif ch.type==discord.ChannelType.private_thread:
                    result=(False,"private thread",ch.name)
                else:
                    parent_ok,why,_=await destination(ch.parent_id)
                    result=(parent_ok,why,ch.name)
                    if parent_ok:add_alias(ch.name,ch.id)
            except discord.NotFound:result=(False,"destination missing","")
            except discord.Forbidden:result=(False,"destination inaccessible to the bot","")
            except discord.HTTPException:result=(False,"destination verification failed","")
        target_cache[cid]=result
        return result
    # Each replacement is independently checked against the exact title,
    # current forum parent and original bot author. Never redirect a link
    # merely because a similarly named channel exists.
    for old,(new,parent,title) in LEGACY_LINK_GUIDES.items():
        try:
            ch=await client.fetch_channel(new)
            ok,_,_=await destination(new)
            original_ok,_,_=await destination(old)
            if not ok or original_ok or not isinstance(ch,discord.Thread) or ch.parent_id!=parent or post_title_key(ch.name)!=post_title_key(title):
                continue
            parent_row=live.get(parent)
            if not parent_row or int(parent_row.get("parent_id") or 0) not in public_parents:continue
            m=await ch.fetch_message(ch.id)
            if m.author.id==client.user.id and m.channel.id==ch.id:routes[old]=(new,parent,title);add_alias(title,new)
        except (discord.NotFound,discord.Forbidden,discord.HTTPException):
            continue
    active=await g.active_threads()
    scanned=0;links=0;valid=0;fixed=0;external=0;forums=0
    async def check_message(m,channel):
        nonlocal scanned,links,valid,fixed,external
        if m.author.id!=client.user.id:return
        scanned+=1
        if repair:
            old_content=m.content or "";new_content=repair_reference_text(old_content,channel.id,routes)
            old_embeds=m.embeds;new_embeds=[]
            for e in old_embeds:
                updated=e.copy()
                if e.title:updated.title=repair_reference_text(e.title,channel.id,routes)
                if e.description:updated.description=repair_reference_text(e.description,channel.id,routes)
                if e.url:updated.url=repair_reference_text(e.url,channel.id,routes)
                for idx,f in enumerate(e.fields):
                    value=repair_reference_text(f.value,channel.id,routes)
                    if value!=f.value:updated.set_field_at(idx,name=f.name,value=value,inline=f.inline)
                new_embeds.append(updated)
            changed=new_content!=old_content or [e.to_dict() for e in new_embeds]!=[e.to_dict() for e in old_embeds]
            if changed:
                if len(new_content)>2000 or sum(len(e) for e in new_embeds)>6000 or any(len(e.description or "")>4096 or any(len(f.value)>1024 for f in e.fields) for e in new_embeds):
                    scan_errors.append({"source":str(m.id),"channel":channel.name,"reason":"rewritten reference would exceed Discord limits"})
                else:
                    try:
                        fresh=await channel.fetch_message(m.id)
                        if fresh.author.id!=client.user.id or fresh.content!=old_content or [e.to_dict() for e in fresh.embeds]!=[e.to_dict() for e in old_embeds]:
                            raise P.ProtectedResource("reference changed while reviewing")
                        state=await client.fetch_channel(channel.id) if isinstance(channel,discord.Thread) else channel
                        was_archived=isinstance(state,discord.Thread) and state.archived
                        was_locked=state.locked if isinstance(state,discord.Thread) else False
                        kwargs={"allowed_mentions":discord.AllowedMentions.none()}
                        if new_content!=old_content:kwargs["content"]=new_content
                        if [e.to_dict() for e in new_embeds]!=[e.to_dict() for e in old_embeds]:kwargs["embeds"]=new_embeds
                        try:
                            if was_archived:await state.edit(archived=False,reason="Temporarily reopen bot reference to repair obsolete links")
                            await fresh.edit(**kwargs)
                            m=await channel.fetch_message(m.id)
                            if m.content!=new_content or [(e.description,[(f.name,f.value) for f in e.fields]) for e in m.embeds]!=[(e.description,[(f.name,f.value) for f in e.fields]) for e in new_embeds]:
                                raise P.ProtectedResource("reference link readback differs")
                            fixed+=1
                        finally:
                            if was_archived:await state.edit(archived=True,locked=was_locked,reason="Restore original reference archive status")
                    except (discord.HTTPException,P.ProtectedResource) as exc:
                        scan_errors.append({"source":str(m.id),"channel":channel.name,"reason":"reference edit paused: "+str(exc)})
        for part,value in message_navigation_parts(m):
            if not value:continue
            # A non-Discord web address is recorded separately, not claimed
            # as reachable by every member or fetched by this Discord bot.
            external+=sum(1 for u in re.findall(r"https?://[^\s<>)]+",value) if not LINK_RE.match(u))
            for match in LINK_RE.finditer(value):
                links+=1
                cid=int(match.group("mention") or match.group("channel"))
                guild_id=int(match.group("guild") or g.id)
                mid=int(match.group("message")) if match.group("message") else None
                label_match=re.search(r"\[([^\]\n]{1,160})\]\($",value[:match.start()])
                label=label_match.group(1) if label_match else ""
                if guild_id!=g.id:
                    ok=False;why="cross-server link not verified";name=""
                else:
                    ok,why,name=await destination(cid)
                    if ok and mid:
                        if (cid,mid) not in permalink_cache:
                            try:
                                ch=await client.fetch_channel(cid)
                                if not isinstance(ch,(discord.TextChannel,discord.Thread)):raise P.ProtectedResource("link targets a forum instead of a message channel")
                                source=await ch.fetch_message(mid)
                                permalink_cache[(cid,mid)]=(source.channel.id==cid,"")
                            except (discord.NotFound,discord.Forbidden,discord.HTTPException,P.ProtectedResource) as exc:
                                permalink_cache[(cid,mid)]=(False,"message permalink missing or inaccessible")
                        ok,why=permalink_cache[(cid,mid)]
                    if ok and label:
                        known=aliases.get(audit_label(label),set())
                        if known and cid not in known and audit_label(label)!=audit_label(name):
                            ok=False;why="label points to a different known destination"
                if ok:valid+=1
                else:
                    issues.append({"source":str(m.id),"channel":channel.name,"part":part,"label":label,
                        "target":str(cid),"message":str(mid) if mid else None,"reason":why,
                        "replacement":str(routes[cid][0]) if cid in routes and not mid else None})
    # All bot-authored public reference messages in text channels, plus the
    # original reference starters in every current forum. In reference forums
    # also read bot-authored follow-up messages; member writing is not audited.
    for cid,row in public.items():
        try:
            ch=await client.fetch_channel(cid)
            if isinstance(ch,discord.TextChannel):
                async for m in ch.history(limit=None):
                    if m.author.id==client.user.id:await check_message(m,ch)
            elif isinstance(ch,discord.ForumChannel):
                forums+=1
                entries={t.id:t for t in active if t.parent_id==cid}
                async for t in ch.archived_threads(limit=None):
                    if t.parent_id==cid:entries[t.id]=t
                for t in entries.values():
                    try:
                        starter=await t.fetch_message(t.id)
                        if starter.author.id!=client.user.id:continue
                        await check_message(starter,t)
                        if cid in GUIDE_REFERENCE_FORUMS:
                            async for m in t.history(limit=None):
                                if m.id!=starter.id and m.author.id==client.user.id:await check_message(m,t)
                    except (discord.HTTPException,P.ProtectedResource) as exc:scan_errors.append({"channel":t.name,"reason":str(exc)[:220]})
        except (discord.HTTPException,P.ProtectedResource) as exc:scan_errors.append({"channel":row["name"],"reason":str(exc)[:220]})
    report={"channels":len(public),"forums":forums,"reference_messages":scanned,"discord_links":links,"verified":valid,
        "issues":issues,"other_web_links":external,"scan_errors":scan_errors,"repaired_messages":fixed,"safe_routes":len(routes)}
    print("NOCTAVIA LINK AUDIT SUMMARY "+json.dumps({k:v for k,v in report.items() if k not in ("issues","scan_errors")}|{"issues":len(issues),"scan_errors":len(scan_errors)},ensure_ascii=False),flush=True)
    for issue in issues:print("NOCTAVIA LINK AUDIT ISSUE "+json.dumps(issue,ensure_ascii=False),flush=True)
    for error in scan_errors:print("NOCTAVIA LINK AUDIT ERROR "+json.dumps(error,ensure_ascii=False),flush=True)
    return report

async def startup_noctavia_link_audit(client,W):
    try:
        g=client.get_guild(P.DESTINATION)
        if g:await audit_noctavia_links(g,client,W)
    except Exception as exc:
        print("NOCTAVIA LINK AUDIT STOPPED",type(exc).__name__,str(exc),flush=True)


# Curated cross-references into the existing ten-volume library. Only the
# original public location/house guides are edited, never member scene posts.
LORE_BY_GUIDE={
    "Guard Barracks":("X","IV"), "Military Council":("X","IV"),
    "Noble Parlour":("III","VI"), "Noble Assembly":("III","IV"),
    "The Capital":("V","VI"), "Capital Streets & Markets":("V","IX"),
    "Inns & Taverns":("VI","IX"), "Forest of Ostrahn":("V","II"),
    "Vauclaire Basin":("V","VI"), "Lake Orsanne":("V","II"),
    "Dravennic Range":("V","X"), "Coast of Merault":("V","IX"),
    "The Borderlands":("V","X"),
    "House D’Auvren":("III","IV"), "House Vardonne":("III","IV"),
    "House Draust":("III","IV"), "House Bellecour":("III","IV"),
    "House Mornavec":("III","IV"), "House Ordelain":("III","IV"),
    "Throne Room":("IV","I"), "Royal Ballroom":("III","VI"),
    "Council Chamber":("IV","III"), "Diplomatic Chambers":("IV","I"),
    "Cathedral & Temples":("II","V"), "Clerical Council":("II","IV"),
    "The Inquisition":("II","VII"),
    "Velvet Parlour":("VIII","VI"), "Velvet Salons":("VIII","VI"),
    "The Whisper Market":("VIII","IX"),
}
LORE_VOLUME_TITLES={
    "I":"History","II":"Religion","III":"Bloodlines and Noble Houses",
    "IV":"Government and Law","V":"Geography and Places",
    "VI":"Daily Life and Culture","VII":"Magic and Species",
    "VIII":"Underground Society","IX":"Commerce and Economy",
    "X":"Military and Defense",
}
LORE_LINK_FIELD="Read the lore"

async def link_noctavia_lore(g,client,W,actor):
    if g.id!=P.DESTINATION or not await W.A.may_import(g,actor):
        raise P.ProtectedResource("authorized Equinox staff only")
    roles={r.id:r for r in await g.fetch_roles()}
    default=roles[g.id];verified=roles.get(VERIFIED_ACCESS_ROLE)
    if not verified or verified.name!="Verified":
        raise P.ProtectedResource("existing Verified role unavailable")
    async def snapshot():
        return {int(r["id"]):r for r in await g._state.http.get_all_guild_channels(g.id)}
    def public_forum(raw,cid,key):
        row=raw.get(cid)
        parent=raw.get(int(row.get("parent_id") or 0)) if row else None
        return bool(row and row.get("type")==15 and not row.get("nsfw",False)
            and access_channel_key(row["name"])==key and parent and parent.get("type")==4
            and "noctavia" in normalized(parent["name"])
            and "legacy" not in normalized(parent["name"])
            and "administration" not in normalized(parent["name"])
            and access_effective(row,verified,default)&ACCESS_VIEW
            and access_effective(row,verified,default)&ACCESS_READ)
    raw=await snapshot()
    if not public_forum(raw,NAV_LIBRARY,"royal-library"):
        raise P.ProtectedResource("Royal Library no longer publicly readable")
    f=await client.fetch_channel(NAV_LIBRARY)
    if not isinstance(f,discord.ForumChannel) or f.guild.id!=g.id:
        raise P.ProtectedResource("Royal Library identity differs")
    library=await simple_forum_posts(g,f)
    async def find_reference(title):
        matches=[p for p in library.values() if post_title_key(p.name)==post_title_key(title)]
        if len(matches)!=1:
            raise P.ProtectedResource("library reference missing or ambiguous: "+title)
        t=matches[0];m=await t.fetch_message(t.id)
        if (t.guild.id!=g.id or t.parent_id!=NAV_LIBRARY or t.type==discord.ChannelType.private_thread
            or m.author.id!=client.user.id or m.channel.id!=t.id or not m.embeds):
            raise P.ProtectedResource("library reference identity differs: "+title)
        return t
    index=await find_reference("Start here · Library index")
    if index.id!=1583330081491787807:
        raise P.ProtectedResource("library index ID differs")
    volumes={}
    for key,title in LORE_VOLUME_TITLES.items():
        # Match the canonical titles already published by the library importer.
        vol=W.lib.VOLUMES.get(key)
        if not vol or audit_label(vol[0])!=audit_label(title):
            raise P.ProtectedResource("volume title differs: "+key+" · "+title)
        full_title=key+" · "+vol[0]
        volumes[key]=(full_title,(await find_reference(full_title)).id)
    def link(label,cid):
        return f"[{label}](https://discord.com/channels/{g.id}/{cid})"
    # Resolve everything before the first edit, so missing targets do not
    # create broken links or cause an avoidable partially linked directory.
    plan=[];skips=[]
    forum_keys={cid:key for _,items in CLEAN_DIRECTORY for _,cid,key in items}
    for _,(tid,parent,title) in LEGACY_LINK_GUIDES.items():
        if title not in LORE_BY_GUIDE:raise P.ProtectedResource("missing lore selection: "+title)
        if not public_forum(raw,parent,forum_keys.get(parent,"")):
            skips.append(title+" (forum not publicly readable)");continue
        try:
            t=await client.fetch_channel(tid)
            if (not isinstance(t,discord.Thread) or t.guild.id!=g.id or t.parent_id!=parent
                or t.type==discord.ChannelType.private_thread or post_title_key(t.name)!=post_title_key(title)):
                skips.append(title+" (reference identity differs)");continue
            m=await t.fetch_message(t.id)
            if (m.author.id!=client.user.id or m.channel.id!=t.id or len(m.embeds)!=1
                or m.embeds[0].title!="❦  "+title):
                skips.append(title+" (not original guide)");continue
            old=m.embeds[0];e=old.copy()
            value=" · ".join(link(*volumes[key]) for key in LORE_BY_GUIDE[title])
            value+="\n"+link("Start here · Library index",index.id)
            matches=[i for i,v in enumerate(e.fields) if v.name==LORE_LINK_FIELD]
            if len(matches)>1:
                skips.append(title+" (duplicate lore fields)");continue
            if matches:e.set_field_at(matches[0],name=LORE_LINK_FIELD,value=value,inline=False)
            else:e.add_field(name=LORE_LINK_FIELD,value=value,inline=False)
            # Do not imply that a removed legacy room necessarily still exists.
            if e.description:
                e.description=e.description.replace(
                    "Earlier writing remains preserved in Legacy RP. Ask staff if you need access to the archived room.",
                    "For earlier scenes, ask staff about historical records.")
            if len(e)>6000 or len(e.fields)>25 or len(value)>1024:
                skips.append(title+" (guide embed is full)");continue
            plan.append((t,m,e,title,value))
        except discord.HTTPException as exc:
            skips.append(title+" (reference unavailable)")
    if not plan:raise P.ProtectedResource("no original public location guides could be verified")
    changed=0;already=0;verified_count=0
    for t,m,e,title,value in plan:
        current=await snapshot()
        if not public_forum(current,NAV_LIBRARY,"royal-library") or not public_forum(current,t.parent_id,forum_keys[t.parent_id]):
            raise P.ProtectedResource("forum visibility changed during cross-linking")
        fresh=await t.fetch_message(m.id)
        if fresh.author.id!=client.user.id or [x.to_dict() for x in fresh.embeds]!=[x.to_dict() for x in m.embeds]:
            skips.append(title+" (guide changed while reviewing)");continue
        if m.embeds[0].to_dict()==e.to_dict():
            already+=1
        else:
            back=await simple_edit_reference(client,t,fresh,e)
            if len(back.embeds)!=1 or not any(v.name==LORE_LINK_FIELD and v.value==value for v in back.embeds[0].fields):
                raise P.ProtectedResource("lore link readback differs: "+title)
            changed+=1
        verified_count+=1
        print("NOCTAVIA LORE GUIDE LINKED",t.id,title,"volumes",*LORE_BY_GUIDE[title],flush=True)
    report=await audit_noctavia_links(g,client,W,actor,repair=False)
    print("NOCTAVIA LORE LINKS COMPLETE",json.dumps({"guides":verified_count,"changed":changed,"already":already,
        "skipped":skips,"verified_links":report["verified"],"links":report["discord_links"],
        "issues":len(report["issues"]),"scan_errors":len(report["scan_errors"])},ensure_ascii=False),flush=True)
    return verified_count,changed,already,skips,report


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
    @app_commands.command(name="erriad-layout-finish",description="Position only the four already-created Erriad categories above Noctavia")
    @app_commands.default_permissions(manage_messages=True)
    async def finish_command(i:discord.Interaction):
        if i.guild_id!=P.DESTINATION or i.guild is None:return await i.response.send_message("Wrong server.",ephemeral=True)
        await i.response.defer(ephemeral=True,thinking=True)
        if W.LOCK.locked():return await i.followup.send("Another operation is running; do not retry yet.",ephemeral=True)
        async with W.LOCK:
            try:
                await finish_placement(i.guild,client,W,i.user.id)
                await i.followup.send("Erriad is complete: four new categories, 26 forums, three text channels, above Noctavia and below the existing server. All original content and order verified unchanged.",ephemeral=True)
            except Exception as e:
                print("ERRIAD LAYOUT FINISH STOPPED",type(e).__name__,str(e),flush=True)
                await i.followup.send("Placement stopped: "+str(e)+". No deletion or recreation performed.",ephemeral=True)
    @app_commands.command(name="erriad-forum-posts",description="Add Lana's requested starter threads inside the new Erriad forums only")
    @app_commands.default_permissions(manage_messages=True)
    async def forum_posts_command(i:discord.Interaction):
        if i.guild_id!=P.DESTINATION or i.guild is None:return await i.response.send_message("Wrong server.",ephemeral=True)
        await i.response.defer(ephemeral=True,thinking=True)
        if W.LOCK.locked():return await i.followup.send("Another operation is running; do not retry yet.",ephemeral=True)
        async with W.LOCK:
            try:
                created,skipped,total=await publish_forum_posts(i.guild,client,W,i.user.id)
                await i.followup.send(f"Erriad forum posts verified: {total} requested titles, {created} created, {skipped} existing retained. No existing channels or messages modified.",ephemeral=True)
            except Exception as e:
                print("ERRIAD FORUM POSTS STOPPED",type(e).__name__,str(e),flush=True)
                await i.followup.send("Stopped: "+str(e)+". Existing forum posts were not deleted or edited. The command skips matching titles on retry.",ephemeral=True)
    @app_commands.command(name="shared-systems-create",description="Create the shared currency/combat category and five channels; additions only")
    @app_commands.describe(member_role="Optional first member role with read-only access",second_member_role="Optional second kingdom member role with read-only access")
    @app_commands.default_permissions(manage_messages=True)
    async def shared_command(i:discord.Interaction,member_role:discord.Role=None,second_member_role:discord.Role=None):
        if i.guild_id!=P.DESTINATION or i.guild is None:return await i.response.send_message("Wrong server.",ephemeral=True)
        await i.response.defer(ephemeral=True,thinking=True)
        if W.LOCK.locked():return await i.followup.send("Another operation is running; do not retry yet.",ephemeral=True)
        async with W.LOCK:
            try:
                cid,placed,readers=await create_shared(i.guild,client,W,i.user.id,(member_role,second_member_role))
                access=f"{readers} selected member role(s) have read-only access." if readers else "Staff-only until member access is configured."
                where="Positioned between Erriad and Noctavia." if placed else "Created; review placement in the sidebar."
                await i.followup.send(f"Shared Systems created: <#{cid}> with two forums and three text channels. {where} {access} All existing server resources preserved.",ephemeral=True)
            except Exception as e:
                print("SHARED SYSTEMS STOPPED",type(e).__name__,str(e),flush=True)
                await i.followup.send("Stopped: "+str(e)+". No existing channels deleted or edited. If the category exists, do not retry before review.",ephemeral=True)
    @app_commands.command(name="noctavia-condense-preview",description="Preview six Noctavia categories; preserve every existing channel and message")
    @app_commands.default_permissions(manage_messages=True)
    async def condense_preview_command(i:discord.Interaction):
        if i.guild_id!=P.DESTINATION or i.guild is None:return await i.response.send_message("Wrong server.",ephemeral=True)
        await i.response.defer(ephemeral=True,thinking=True)
        try:
            if not await W.A.may_import(i.guild,i.user.id):raise P.ProtectedResource("authorized Equinox staff only")
            _,plan,_,_=await condense_preview(i.guild,client,W)
            detail="\\n".join("• "+name for name in plan["retained"])
            retired="; ".join(x["name"] for x in plan["retire"])
            await i.followup.send("**Read-only preview: nothing changed.**\\n"+detail+
                f"\\n{len(plan['moves'])} existing channels/forums move in place with unchanged permissions and history. Seven empty category containers retired only after every child is safely moved: {retired}."+
                "\\nErriad and Shared Systems are protected. No channel, thread, message, or role will be deleted.\\nApproval digest: `"+P.digest(plan)+"`\\nUse /noctavia-condense with this digest.",
                file=discord.File(io.BytesIO(P.canonical(plan)),filename="Noctavia-Consolidation-Preview.json"),ephemeral=True)
            print("NOCTAVIA CONDENSE PREVIEW",len(plan["moves"]),P.digest(plan),"no writes",flush=True)
        except Exception as e:
            print("NOCTAVIA CONDENSE PREVIEW STOPPED",type(e).__name__,str(e),flush=True)
            await i.followup.send("Read-only preview blocked: "+str(e)+". No writes.",ephemeral=True)
    @app_commands.command(name="noctavia-condense",description="Move owned Noctavia channels in place and retire only seven verified empty categories")
    @app_commands.default_permissions(manage_messages=True)
    async def condense_command(i:discord.Interaction,approval_digest:str):
        if i.guild_id!=P.DESTINATION or i.guild is None:return await i.response.send_message("Wrong server.",ephemeral=True)
        await i.response.defer(ephemeral=True,thinking=True)
        if W.LOCK.locked():return await i.followup.send("Another operation is running; do not retry yet.",ephemeral=True)
        async with W.LOCK:
            try:
                moved,retired=await condense_execute(i.guild,client,W,i.user.id,approval_digest.strip())
                await i.followup.send(f"Noctavia consolidated into six categories. {moved} existing channels and forums moved in place; {retired} verified empty category containers retired. All channel IDs, permissions, messages, lore and roles preserved. Erriad and Shared Systems untouched.",ephemeral=True)
            except Exception as e:
                print("NOCTAVIA CONDENSE STOPPED",type(e).__name__,str(e),flush=True)
                await i.followup.send("Consolidation stopped: "+str(e)+". No channel, role, thread, or message deletion performed. Review before retrying.",ephemeral=True)
    @app_commands.command(name="noctavia-species-guide",description="Create Noctavia's species guide and link it inside the existing Character Register")
    @app_commands.default_permissions(manage_messages=True)
    async def species_command(i:discord.Interaction):
        if i.guild_id!=P.DESTINATION or i.guild is None:return await i.response.send_message("Wrong server.",ephemeral=True)
        await i.response.defer(ephemeral=True,thinking=True)
        if W.LOCK.locked():return await i.followup.send("Another operation is running; do not retry yet.",ephemeral=True)
        async with W.LOCK:
            try:
                fid,gid,created,total,illustrated,pending_art=await create_species_guide(i.guild,client,W,i.user.id)
                await i.followup.send(f"Species guide verified: <#{fid}> — {total} reference posts ({created} newly created), {illustrated}/13 illustrations verified. Linked inside <#{gid}>. Existing server channels and all other messages preserved; All thirteen listed species are available; unconfirmed mechanics still require lore review." + (" Portraits pending: "+", ".join(pending_art)+". Retry to resume missing art." if pending_art else ""),ephemeral=True)
            except Exception as e:
                print("NOCTAVIA SPECIES GUIDE STOPPED",type(e).__name__,str(e),flush=True)
                await i.followup.send("Species guide stopped: "+str(e)+". No deletions performed. Review any new forum before retrying.",ephemeral=True)
    @app_commands.command(name="noctavia-clutter-audit",description="Read-only review of related Noctavia channels that might become forums")
    @app_commands.default_permissions(manage_messages=True)
    async def clutter_command(i:discord.Interaction):
        if i.guild_id!=P.DESTINATION or i.guild is None:return await i.response.send_message("Wrong server.",ephemeral=True)
        await i.response.defer(ephemeral=True,thinking=True)
        if W.LOCK.locked():return await i.followup.send("Another operation is running; retry after it completes.",ephemeral=True)
        async with W.LOCK:
            try:
                report=await audit_noctavia_clutter(i.guild,client,W,i.user.id)
                detail="\n".join(f"• **{r['group']}** ({len(r['channels'])}): {r['verdict']}" for r in report)
                await i.followup.send("**Noctavia clutter audit — no writes.**\n"+detail+
                    "\nCandidate groups can be reviewed for a single forum with separate location posts. Other channels stay intact. No existing messages or permissions were changed.",ephemeral=True)
            except Exception as e:
                print("NOCTAVIA CLUTTER AUDIT STOPPED",type(e).__name__,str(e),flush=True)
                await i.followup.send("Audit stopped: "+str(e)+". No writes.",ephemeral=True)
    @app_commands.command(name="noctavia-rp-forums",description="Organize Noctavia RP like Erriad, create Discover and rosters, and preserve original scene channels")
    @app_commands.default_permissions(manage_messages=True)
    async def rp_forums_command(i:discord.Interaction):
        if i.guild_id!=P.DESTINATION or i.guild is None:return await i.response.send_message("Wrong server.",ephemeral=True)
        await i.response.defer(ephemeral=True,thinking=True)
        if W.LOCK.locked():return await i.followup.send("Another operation is running; retry after it completes.",ephemeral=True)
        async with W.LOCK:
            try:
                did,rid,nid,count,moved,skipped=await noctavia_rp_reorganize(i.guild,client,W,i.user.id)
                await i.followup.send(f"**Noctavia reorganized.**\nDiscover: <#{did}>\nRosters: <#{rid}>\nNPC encounters: <#{nid}>\n{count} related location forums verified; {moved} original channels moved to Legacy RP with their original IDs, history and permissions. No channels or messages deleted. Erriad unchanged."+
                    ("\nKept separate for safety: "+ "; ".join(skipped)+". Private or differently restricted channels were not combined." if skipped else ""),ephemeral=True)
            except Exception as e:
                print("NOCTAVIA RP REORGANIZE STOPPED",type(e).__name__,str(e),flush=True)
                await i.followup.send("Noctavia reorganization paused: "+str(e)+". No deletions. Existing history remains intact; review the new channels before retrying.",ephemeral=True)
    @app_commands.command(name="noctavia-rp-finish",description="Finish private RP forum grouping and retire verified setup-only Noctavia rooms")
    @app_commands.default_permissions(manage_messages=True)
    async def rp_finish_command(i:discord.Interaction):
        if i.guild_id!=P.DESTINATION or i.guild is None:return await i.response.send_message("Wrong server.",ephemeral=True)
        await i.response.defer(ephemeral=True,thinking=True)
        if W.LOCK.locked():return await i.followup.send("Another operation is running; retry afterward.",ephemeral=True)
        async with W.LOCK:
            try:
                forums,posts,deleted,archived,edits,kept,skips,unavailable=await noctavia_finish_rp(i.guild,client,W,i.user.id)
                detail=f"**Noctavia cleanup complete.**\n{forums} additional permission-matched forums, {posts} location posts, {deleted} old setup-only rooms removed, {edits} bot reference messages updated, {archived} channels with history moved intact to Legacy RP. No player writing deleted. Erriad unchanged."
                if kept:detail+="\nPreserved because history or verification requires it: "+", ".join(kept)+"."
                if skips or unavailable:detail+="\nNeeds manual review: "+", ".join(skips+unavailable)+"."
                await i.followup.send(detail[:1950],ephemeral=True)
            except Exception as e:
                print("NOCTAVIA RP FINISH STOPPED",type(e).__name__,str(e),flush=True)
                await i.followup.send("Cleanup paused: "+str(e)+". Only verified setup-only rooms could have been retired before this pause. Existing writing and protected channels were not intentionally removed; review before retrying.",ephemeral=True)

    @app_commands.command(name="noctavia-access-audit",description="Review Noctavia's actual channel visibility and existing role gates; no writes")
    @app_commands.default_permissions(manage_messages=True)
    async def access_audit_command(i:discord.Interaction):
        if i.guild_id!=P.DESTINATION or i.guild is None:return await i.response.send_message("Wrong server.",ephemeral=True)
        await i.response.defer(ephemeral=True,thinking=True)
        try:
            try:
                report=await noctavia_access_audit(i.guild,client,W,i.user.id)
            except P.ProtectedResource:
                report=await noctavia_live_access_audit(i.guild,client,W,i.user.id)
            detail=f"**Noctavia access audit — no changes.**\n{report['public']} public channels/forums; {report['restricted']} restricted or review-only channels left untouched. {report['everyone_visible']} public channels visible without any role."
            detail+="\nExisting roles and current public channel visibility:\n"+"\n".join(f"• {r['name']}: {r['visible']}/{report['public']}" for r in report["existing_roles"])
            await i.followup.send(detail[:1700]+("\nRegistry verified. Use /noctavia-open-access (automatically uses Verified)." if report.get("registry_verified",True) else "\nOwnership registry unavailable. The nine specifically audited hidden member-facing channels can be repaired using /noctavia-open-access (automatically uses Verified). All other writes remain blocked."),file=discord.File(io.BytesIO(json.dumps(report,indent=2,ensure_ascii=False).encode()),filename="Noctavia-Access-Audit.json"),ephemeral=True)
        except Exception as exc:
            await i.followup.send("Audit stopped: "+str(exc)+". No writes.",ephemeral=True)

    @app_commands.command(name="noctavia-open-access",description="Allow the existing rules-accepted role to read Noctavia's public channels")
    @app_commands.default_permissions(manage_messages=True)
    async def access_open_command(i:discord.Interaction):
        if i.guild_id!=P.DESTINATION or i.guild is None:return await i.response.send_message("Wrong server.",ephemeral=True)
        await i.response.defer(ephemeral=True,thinking=True)
        if W.LOCK.locked():return await i.followup.send("Another operation is running; retry afterward.",ephemeral=True)
        async with W.LOCK:
            try:
                roles=await i.guild.fetch_roles()
                verified_role=next((r for r in roles if r.id==VERIFIED_ACCESS_ROLE and r.name=="Verified" and not r.managed and not r.permissions.administrator),None)
                if verified_role is None:raise P.ProtectedResource("the audited Verified role is missing or changed; no permissions modified")
                opened,already,skipped=await noctavia_access_open(i.guild,client,W,i.user.id,verified_role)
                await i.followup.send(f"**Noctavia visibility updated for {verified_role.name}.** {len(opened)} member-facing channels/forums opened; {len(already)} already visible. References are read-only; the three original submission/plotting portals allow member posts. Staff/private rooms, existing roles, Erriad, and all messages unchanged."+
                    ("\nNeeds review: "+ "; ".join(skipped) if skipped else ""),ephemeral=True,allowed_mentions=discord.AllowedMentions.none())
            except Exception as exc:
                print("NOCTAVIA ACCESS OPEN STOPPED",type(exc).__name__,str(exc),flush=True)
                await i.followup.send("Access update paused: "+str(exc)+". Prior verified updates may be applied; no roles or channels deleted.",ephemeral=True)

    @app_commands.command(name="noctavia-fix-links",description="Rebuild the Royal Library index from verified live channels and all ten volumes")
    @app_commands.default_permissions(manage_messages=True)
    async def fix_nav_command(i:discord.Interaction):
        if i.guild_id!=P.DESTINATION or i.guild is None:return await i.response.send_message("Wrong server.",ephemeral=True)
        await i.response.defer(ephemeral=True,thinking=True)
        if W.LOCK.locked():return await i.followup.send("Another operation is running; retry afterward.",ephemeral=True)
        async with W.LOCK:
            try:
                tid,volumes,links,skips=await clean_noctavia_index(i.guild,client,W,i.user.id)
                await i.followup.send(f"**Royal Library index refreshed.** <#{tid}> — {volumes}/10 manuscript links and {links} current navigation links. Dead/archived room references removed; no channels, roles, permissions, manuscripts or player posts changed."+
                   ("\nNeeds manual review: "+"; ".join(skips) if skips else ""),ephemeral=True)
            except Exception as exc:
                print("NOCTAVIA CLEAN INDEX STOPPED",type(exc).__name__,str(exc),flush=True)
                await i.followup.send("Navigation repair paused: "+str(exc)+". No channels, roles or player posts removed; prior reference edits may have completed.",ephemeral=True)
    client.tree.add_command(fix_nav_command,guild=target)

    @app_commands.command(name="noctavia-verify-links",description="Check Noctavia's guide links and repair verified obsolete location references")
    @app_commands.default_permissions(manage_messages=True)
    async def verify_links_command(i:discord.Interaction):
        if i.guild_id!=P.DESTINATION or i.guild is None:return await i.response.send_message("Wrong server.",ephemeral=True)
        await i.response.defer(ephemeral=True,thinking=True)
        if W.LOCK.locked():return await i.followup.send("Another operation is running; retry afterward.",ephemeral=True)
        async with W.LOCK:
            try:
                report=await audit_noctavia_links(i.guild,client,W,i.user.id,repair=True)
                await i.followup.send(f"**Noctavia link audit complete.** Verified {report['verified']}/{report['discord_links']} Discord links across {report['reference_messages']} Architect reference messages. {report['repaired_messages']} messages repaired. {len(report['issues'])} links and {len(report['scan_errors'])} scans need review; {report['other_web_links']} external web URLs not tested. No roles, channels, permissions or member posts changed.",
                    file=discord.File(io.BytesIO(json.dumps(report,ensure_ascii=False,indent=2).encode()),filename="Noctavia-Link-Verification.json"),ephemeral=True)
            except Exception as exc:
                print("NOCTAVIA LINK AUDIT STOPPED",type(exc).__name__,str(exc),flush=True)
                await i.followup.send("Link audit paused: "+str(exc)+". No channels, roles or player posts deleted; any completed reference edits remain intact.",ephemeral=True)
    client.tree.add_command(verify_links_command,guild=target)

    @app_commands.command(name="noctavia-link-lore",description="Link each public location and house guide to the relevant lore and Royal Library index")
    @app_commands.default_permissions(manage_messages=True)
    async def link_lore_command(i:discord.Interaction):
        if i.guild_id!=P.DESTINATION or i.guild is None:return await i.response.send_message("Wrong server.",ephemeral=True)
        await i.response.defer(ephemeral=True,thinking=True)
        if W.LOCK.locked():return await i.followup.send("Another operation is running; retry afterward.",ephemeral=True)
        async with W.LOCK:
            try:
                n,changed,already,skips,report=await link_noctavia_lore(i.guild,client,W,i.user.id)
                await i.followup.send(f"**Noctavia lore links refreshed.** {n}/29 public location and house guides now link to the relevant volumes and library index ({changed} edited, {already} already correct). {report['verified']}/{report['discord_links']} total Discord links verified; {len(report['issues'])} link issues and {len(report['scan_errors'])} scan errors. No channels, roles, permissions, manuscripts or player posts changed."+
                    ("\nNeeds review: "+"; ".join(skips) if skips else ""),ephemeral=True,allowed_mentions=discord.AllowedMentions.none())
            except Exception as exc:
                print("NOCTAVIA LORE LINKS STOPPED",type(exc).__name__,str(exc),flush=True)
                await i.followup.send("Lore cross-linking paused: "+str(exc)+". Prior link edits may be complete; no channels, permissions, manuscripts or player posts removed.",ephemeral=True)
    client.tree.add_command(link_lore_command,guild=target)



    @app_commands.command(name="noctavia-simplify",description="Organize Noctavia like Erriad, preserve lore, create public application forms and update navigation")
    @app_commands.default_permissions(manage_messages=True)
    async def simplify_command(i:discord.Interaction):
        if i.guild_id!=P.DESTINATION or i.guild is None:return await i.response.send_message("Wrong server.",ephemeral=True)
        await i.response.defer(ephemeral=True,thinking=True)
        if W.LOCK.locked():return await i.followup.send("Another operation is running; retry afterward.",ephemeral=True)
        async with W.LOCK:
            try:
                f,a,p,forms,images,added,n,skips=await simple_noctavia(i.guild,client,W,i.user.id)
                summary="**Noctavia reorganized.**\n"+ "\n".join(f"• {name}: <#{rid}>" for name,rid in f)
                summary+=f"\n{len(a)} setup-only rooms in the private Legacy archive; {len(p)} rooms with writing or extra lore preserved with original access. {forms} application guides with working buttons. {images} species starters with portraits ({added} newly attached). {n} navigation references refreshed. No roles, player messages or lore deleted. Erriad untouched."
                if skips:summary+="\nNeeds review: "+"; ".join(skips)
                await i.followup.send(summary[:1950],ephemeral=True,allowed_mentions=discord.AllowedMentions.none())
            except Exception as exc:
                print("NOCTAVIA SIMPLE STOPPED",type(exc).__name__,str(exc),flush=True)
                await i.followup.send("Noctavia simplification paused: "+str(exc)+". Any completed forums or archived rooms remain intact; no writing or roles were deleted.",ephemeral=True)
    client.tree.add_command(simplify_command,guild=target)
    client.add_view(NoctaviaApplicationView())


    client.tree.add_command(access_audit_command,guild=target)
    client.tree.add_command(access_open_command,guild=target)
    asyncio.create_task(startup_noctavia_access_audit(client,W))
    # Run the read-only navigation audit; avoid concurrent large format samples.
    asyncio.create_task(startup_noctavia_link_audit(client,W))

    client.tree.add_command(rp_finish_command,guild=target)
    client.tree.add_command(rp_forums_command,guild=target)
    client.tree.add_command(clutter_command,guild=target)
    client.tree.add_command(species_command,guild=target)
    client.tree.add_command(condense_preview_command,guild=target)
    client.tree.add_command(condense_command,guild=target)
    client.tree.add_command(shared_command,guild=target)
    client.tree.add_command(forum_posts_command,guild=target)
    client.tree.add_command(finish_command,guild=target)
    client.tree.add_command(preview_command,guild=target)
    client.tree.add_command(create_command,guild=target)
    print("ERRIAD LAYOUT COMMANDS REGISTERED; no automatic creation",flush=True)

