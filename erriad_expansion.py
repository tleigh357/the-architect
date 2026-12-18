"""Read-only preview pass for the explicitly identified Erriad expansion.
No creation, edits, permission changes, or deletion are available in this module.
"""
from collections import Counter
import hashlib
import re
import discord
import expansion_policy as policy
import location_topics as locations
import scene_channels as scenes
import redesign_noctavia as v2
import rename_noctavia as rename
import library_forum as library
from bestiary_catalog import BEASTS

DESTINATION=policy.DESTINATION
SOURCE=policy.SOURCE
# Role colors are varied within the same crimson/wine family, light enough
# to read on Discord's dark theme. Black is reserved for the embed accents.
ROLE_COLOR={
"Access":0xB97785,"Noctavian Citizen":0xB46876,"Foreign Visitor":0xAD8B93,
"Royal Family":0xD25C72,"Royal Council":0xB85067,"Nobility":0xAD536D,
"Clergy":0xC39CA5,"Inquisitor":0xA65C79,"Royal Guard":0xA4535E,
"Veil Initiate":0x915268,"Diplomat":0xC98A94,"Lorekeeper":0xBE8796,
"Staff":0xDD6B77,"House D'Auvren":0xB06B82,"House Vardonne":0xC891A2,
"House Draust":0xBB5863,"House Bellecour":0xCF7D8D,
"House Mornavec":0xA88E9D,"House Ordelain":0xD0A3AD}
THEME={"name":"Blackened Burgundy","claret":0x722638,"crimson":0xA3354C,
       "black_wine":0x2B1421,"charcoal":0x211C23,"antique_rose":0x9D596B}


def staff_roles(roles):
    return [r for r in roles if policy.existing_staff_role(r.id,r.name,managed=r.managed,
        administrator=r.permissions.administrator,manage_messages=r.permissions.manage_messages,
        moderate_members=r.permissions.moderate_members)]

async def may_import(g,actor_id):
    if g.id!=DESTINATION:return False
    if actor_id==g.owner_id:return True
    member=await g.fetch_member(actor_id)
    if member.bot:return False
    eligible={r.id for r in staff_roles(await g.fetch_roles())}
    return bool(eligible & {r.id for r in member.roles})

def category_name(index):
    name=v2.CATS[index][0].split(" ── ",1)[1]
    return "〘 "+v2.small("NOCTAVIA — "+name)+" 〙"

def snapshot_channels(channels,roles):
    # Preserve unknown/new channel types as raw REST records instead of
    # asking discord.py to instantiate a potentially unsupported class.
    # Exclude volatile message/activity counters only, not configuration.
    cdata={};rdata={};orders={};groups={}
    transient={"last_message_id","last_pin_timestamp","message_count","member_count","total_message_sent","position"}
    for raw in channels:
        cid=str(raw["id"])
        stable={k:v for k,v in raw.items() if k not in transient}
        if "permission_overwrites" in stable:
            stable["permission_overwrites"]=sorted(stable["permission_overwrites"],key=lambda x:(str(x["id"]),str(x["type"])))
        cdata[cid]=stable
        key="channels:"+str(raw.get("parent_id"))+":"+str(4 if raw["type"]==4 else 2 if raw["type"] in (2,13) else 0)
        groups.setdefault(key,[]).append(raw)
    for k,items in groups.items():orders[k]=[int(c["id"]) for c in sorted(items,key=lambda c:(c.get("position",0),int(c["id"])))]
    for r in roles:
        rdata[str(r.id)]={"name":r.name,"permissions":r.permissions.value,"color":r.colour.value,
            "hoist":r.hoist,"mentionable":r.mentionable,"managed":r.managed}
    orders["roles"]=[r.id for r in sorted(roles,key=lambda r:(r.position,-r.id))]
    return {"channels":cdata,"roles":rdata,"order":orders}

async def public_manuscripts(source,client,src_ch,*,include_bytes=False):
    # Explicitly read only bot-authored, publicly published realm volumes.
    # Never call library.attachment(), which can upload a missing document.
    matches=[c for c in src_ch if isinstance(c,discord.ForumChannel) and library.is_name(c.name)]
    if len(matches)!=1:raise RuntimeError("source royal library missing or ambiguous")
    records={}
    for t in await library.threads(matches[0]):
        m=await t.fetch_message(t.id)
        marker=library.recognized(m,client)
        if not marker:continue
        key=marker.removeprefix(library.MARK)
        if key not in library.VOLUMES:continue
        if key in records:raise RuntimeError("duplicate source volume "+key)
        candidates=[]
        async for msg in t.history(limit=None):
            if msg.author.id!=client.user.id:continue
            match=re.search(re.escape(library.FILE_MARK+key+" / ")+r"([a-f0-9]{64})(?:\s|$)",msg.content)
            if match:candidates.append((msg,match.group(1)))
        if len(candidates)!=1:raise RuntimeError("missing/ambiguous public manuscript "+key)
        msg,expected=candidates[0]
        filename=f"Noctavia-Volume-{key}-Full-Manuscript.txt"
        if len(msg.attachments)!=1 or msg.attachments[0].filename!=filename or msg.attachments[0].size<=0:
            raise RuntimeError("invalid public manuscript "+key)
        data=await msg.attachments[0].read()
        digest=hashlib.sha256(data).hexdigest()
        if digest!=expected or len(data)!=msg.attachments[0].size:
            raise RuntimeError("manuscript integrity check failed "+key)
        record={"size":len(data),"sha256":digest,"filename":filename}
        if include_bytes:record["data"]=data
        records[key]=record
    if set(records)!=set(library.VOLUMES):raise RuntimeError("public volume set incomplete")
    return records

async def preview(client,destination):
    if destination.id!=DESTINATION or SOURCE==DESTINATION:
        raise policy.ProtectedResource("wrong destination")
    source=client.get_guild(SOURCE)
    if source is None or source.id!=SOURCE:raise RuntimeError("source unavailable")
    dest_ch=await destination._state.http.get_all_guild_channels(destination.id)
    dest_roles=await destination.fetch_roles()
    src_ch=await source.fetch_channels()
    src_roles=await source.fetch_roles()
    base=snapshot_channels(dest_ch,dest_roles)
    cat_ids={c.id:c.name for c in src_ch if isinstance(c,discord.CategoryChannel)}
    wanted={rename.NAMES.get(n,n) for n in v2.DATA["roles"]}|{"Rules Accepted"}
    role_map={}
    for name in sorted(wanted):
        found=[r for r in src_roles if r.name==name]
        if len(found)!=1:raise RuntimeError("missing/ambiguous source role: "+name)
        role_map["Noctavia · "+("Access" if name=="Rules Accepted" else name)]=found[0]
    access_flags=("view_channel","read_message_history","send_messages","send_messages_in_threads","create_public_threads","create_private_threads")
    def acl(c):
        result={}
        for name,role in role_map.items():
            perms=c.permissions_for(role)
            if perms.view_channel:
                result[name]={flag:bool(getattr(perms,flag)) for flag in access_flags}
        return result
    region_categories={}
    for index,items in locations.LOCATIONS.items():
        channels=[]
        for key in items:
            found=[c for c in src_ch if isinstance(c,discord.TextChannel) and scenes.canonical(c.name)==key
                   and cat_ids.get(c.category_id)==v2.category_style(v2.CATS[index][0])]
            if len(found)!=1:raise RuntimeError("missing/ambiguous source location: "+key)
            c=found[0]
            channels.append({"key":key,"source":c.id,"type":"text","name":c.name,"topic":c.topic,
                             "nsfw":c.nsfw,"access":acl(c)})
        region_categories[index]=channels
    # Keep the exact requested headings/order, while retaining the protected
    # destination baseline and the source guild unchanged.
    def resource(key,kind,topic,policy="reference"):
        return {"key":key,"type":kind,"name":scenes.styled(key,prefix="✦・" if kind=="forum" else "✧・"),
                "topic":topic,"policy":policy}
    def category(title,channels):
        return {"name":"☾ ɴᴏᴄᴛᴀᴠɪᴀ | "+title,"channels":channels}
    categories=[
        category("Royal Library",[
            {"key":"royal-library","type":"forum","name":scenes.styled("royal-library",prefix="✦・"),"volumes":list(library.VOLUMES)}]),
        category("Field Guide",[
            resource("bestiary-field-guide","forum","Wildlife and natural history of Noctavia's own continent: day, night, rare and disputed creatures."),
            resource("field-observations","text","Submit sightings, illustrations and proposed species here for staff review. A sighting is not established canon.","member-post")]),
        category("Sacred Crown",region_categories[5]),
        category("High Sanctum",region_categories[6]),
        category("Royal Guard",region_categories[7]),
        category("Ancient Houses",region_categories[8]),
        category("Inhabitants",[
            resource("character-guide","text","Create a Noctavian character: templates, canon boundaries and approval steps."),
            resource("character-applications","forum","Submit a character sheet for staff review. Posts are visible to members with access.","member-post"),
            resource("character-dossiers","forum","The registry of staff-approved Noctavian characters."),
            resource("royal-registry","text","The twelve fixed royal dignities and their current availability."),
            resource("plotting-and-connections","text","Find writing partners and discuss prospective scenes.","member-post")]),
        category("Guilds & Organizations",[
            resource("guilds-and-organizations","forum","The seven high fellowships, regional guilds and reviewed associations."),
            resource("organization-proposals","text","Propose or develop a guild, order, organization or association for staff review.","member-post")]),
        category("Crownlands",region_categories[3]),
        category("Outlying Lands",region_categories[4]),
        category("Behind the Veil",region_categories[9]),
        category("Chronicles",[
            resource("chronicles","forum","Reviewed events, historical records and ongoing story arcs of Noctavia."),
            resource("chronicle-submissions","text","Submit events or lore developments for staff review; submissions are not automatic canon.","member-post")]),
        category("Administration",[
            {"key":"expansion-control","type":"text","name":scenes.styled("expansion-control")},
            resource("staff-desk","text","Noctavian moderation, application review, and expansion maintenance.","staff")])
    ]
    newroles=[{"name":name,"color":ROLE_COLOR.get(name.removeprefix("Noctavia · "),0xB16B7F)} for name in role_map]
    total_new=len(categories)+sum(len(c["channels"]) for c in categories)
    blockers=[]
    moderator_roles=staff_roles(dest_roles)
    if {r.id for r in moderator_roles}!=set(policy.ERRIAD_STAFF):
        blockers.append("an explicitly designated Erriad moderator role changed or is missing")
    existing_names={str(c.get("name","")).casefold() for c in dest_ch}
    existing_roles={r.name.casefold() for r in dest_roles}
    if any(c["name"].casefold() in existing_names for c in categories):blockers.append("matching expansion category already exists; never adopt by name")
    if any(r["name"].casefold() in existing_roles for r in newroles):blockers.append("matching expansion role already exists; never adopt by name")
    if len(dest_ch)+total_new>500:blockers.append("server channel limit")
    if len(dest_roles)+len(newroles)>250:blockers.append("server role limit")
    if "COMMUNITY" not in destination.features:blockers.append("forum requires Community; do not change server setting automatically")
    member=await destination.fetch_member(client.user.id)
    perms=member.guild_permissions
    required=("manage_channels","manage_roles","view_channel","send_messages","embed_links","attach_files","read_message_history","manage_threads","create_public_threads","send_messages_in_threads")
    missing=[key for key in required if not getattr(perms,key,False)]
    if missing:blockers.append("missing permissions: "+", ".join(missing))
    # The ten full manuscripts are server-side, not user messages or staff appendices.
    volumes=await public_manuscripts(source,client,src_ch)
    plan={"version":3,"destination":DESTINATION,"source":SOURCE,
          "baseline_digest":policy.digest(base),"theme":THEME,"categories":categories,"roles":newroles,
          "moderators":[{"id":r.id,"name":r.name,"administrator":r.permissions.administrator} for r in sorted(moderator_roles,key=lambda r:r.id)],
          "manuscripts":volumes,"proposed_beasts":BEASTS,"new_channel_count":total_new,"blockers":blockers}
    return base,plan

async def audit(client):
    destination=client.get_guild(DESTINATION)
    if destination is None:
        print("ERRIAD AUDIT WAITING bot not in configured destination; zero writes",flush=True)
        return
    try:
        base,plan=await preview(client,destination)
        print("ERRIAD DELEGATED MODERATOR ROLES",[(r["id"],r["name"]) for r in plan["moderators"]],flush=True)
        print("ERRIAD AUDIT VERIFIED",destination.id,"owner",destination.owner_id,
              "protected channels",len(base["channels"]),"protected roles",len(base["roles"]),
              "category count",sum(v["type"]==4 for v in base["channels"].values()),
              "channel types",dict(Counter(v["type"] for v in base["channels"].values())),
              "baseline",plan["baseline_digest"],flush=True)
        for row in plan["categories"]:
            print("ERRIAD PREVIEW CATEGORY",row["name"],"children",len(row["channels"]),flush=True)
        print("ERRIAD PREVIEW COMPLETE","new categories",len(plan["categories"]),"new channels including categories",plan["new_channel_count"],
              "new roles",len(plan["roles"]),"manuscripts",len(plan["manuscripts"]),"proposed beasts",len(plan["proposed_beasts"]),
              "blockers",plan["blockers"],"digest",policy.digest(plan),"writes",0,
              "No writes at startup; owner or explicitly designated moderator confirmation required",flush=True)
    except Exception as exc:
        print("ERRIAD AUDIT BLOCKED",type(exc).__name__,str(exc),"zero writes",flush=True)

