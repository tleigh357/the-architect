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

DESTINATION=policy.DESTINATION
SOURCE=policy.SOURCE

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
        key="channels:"+str(raw.get("parent_id"))+":"+str(raw["type"])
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
    categories=[]
    for index,items in locations.LOCATIONS.items():
        channels=[]
        for key in items:
            found=[c for c in src_ch if isinstance(c,discord.TextChannel) and scenes.canonical(c.name)==key
                   and cat_ids.get(c.category_id)==v2.category_style(v2.CATS[index][0])]
            if len(found)!=1:raise RuntimeError("missing/ambiguous source location: "+key)
            c=found[0]
            channels.append({"key":key,"source":c.id,"type":"text","name":c.name,"topic":c.topic,
                             "nsfw":c.nsfw})
        categories.append({"name":category_name(index),"channels":channels})
    categories.insert(0,{"name":category_name(1),"channels":[{"key":"royal-library","type":"forum","name":scenes.styled("royal-library",prefix="✦・"),"volumes":list(library.VOLUMES)}]})
    # Keep general community, rules, character applications, and shared channels
    # in their existing server; add only realm-specific administrative spaces.
    categories.append({"name":"〘 "+v2.small("NOCTAVIA — ADMINISTRATION")+" 〙","channels":[
        {"key":"royal-registry","type":"text","name":scenes.styled("royal-registry")},
        {"key":"expansion-control","type":"text","name":scenes.styled("expansion-control")} ]})
    wanted={rename.NAMES.get(n,n) for n in v2.DATA["roles"]}|{"Rules Accepted"}
    newroles=[]
    for name in sorted(wanted):
        if len([r for r in src_roles if r.name==name])!=1:
            raise RuntimeError("missing/ambiguous source role: "+name)
        newroles.append("Noctavia · "+("Access" if name=="Rules Accepted" else name))
    total_new=len(categories)+sum(len(c["channels"]) for c in categories)
    blockers=[]
    existing_names={str(c.get("name","")).casefold() for c in dest_ch}
    existing_roles={r.name.casefold() for r in dest_roles}
    if any(c["name"].casefold() in existing_names for c in categories):blockers.append("matching expansion category already exists; never adopt by name")
    if any(r.casefold() in existing_roles for r in newroles):blockers.append("matching expansion role already exists; never adopt by name")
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
    plan={"version":1,"destination":DESTINATION,"source":SOURCE,
          "baseline_digest":policy.digest(base),"categories":categories,"roles":newroles,
          "manuscripts":volumes,"new_channel_count":total_new,"blockers":blockers}
    return base,plan

async def audit(client):
    destination=client.get_guild(DESTINATION)
    if destination is None:
        print("ERRIAD AUDIT WAITING bot not in configured destination; zero writes",flush=True)
        return
    try:
        base,plan=await preview(client,destination)
        print("ERRIAD AUDIT VERIFIED",destination.id,"owner",destination.owner_id,
              "protected channels",len(base["channels"]),"protected roles",len(base["roles"]),
              "category count",sum(v["type"]==4 for v in base["channels"].values()),
              "channel types",dict(Counter(v["type"] for v in base["channels"].values())),
              "baseline",plan["baseline_digest"],flush=True)
        for row in plan["categories"]:
            print("ERRIAD PREVIEW CATEGORY",row["name"],"children",len(row["channels"]),flush=True)
        print("ERRIAD PREVIEW COMPLETE","new categories",len(plan["categories"]),"new channels including categories",plan["new_channel_count"],
              "new roles",len(plan["roles"]),"manuscripts",len(plan["manuscripts"]),
              "blockers",plan["blockers"],"digest",policy.digest(plan),"writes",0,
              "IMPORT DISABLED pending owner-reviewed plan and guarded adapter",flush=True)
    except Exception as exc:
        print("ERRIAD AUDIT BLOCKED",type(exc).__name__,str(exc),"zero writes",flush=True)
