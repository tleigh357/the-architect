"""Read-only preview pass for the explicitly identified Erriad expansion.
No creation, edits, permission changes, or deletion are available in this module.
"""
from collections import Counter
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
    # Do not read messages, member assignments or private content.
    cdata={}; rdata={}; orders={}
    for c in channels:
        over=sorted((r.id,*[b.value for b in p.pair()]) for r,p in c.overwrites.items())
        tags=[(t.id,t.name,t.moderated,str(t.emoji or "")) for t in getattr(c,"available_tags",[])]
        cdata[str(c.id)]={"type":str(c.type),"name":c.name,"parent":getattr(c,"category_id",None),
            "topic":getattr(c,"topic",None),"nsfw":getattr(c,"nsfw",False),
            "slowmode":getattr(c,"slowmode_delay",None),"thread_slowmode":getattr(c,"default_thread_slowmode_delay",None),
            "default_auto_archive":getattr(c,"default_auto_archive_duration",None),
            "layout":str(getattr(c,"default_layout",None)),"sort_order":str(getattr(c,"default_sort_order",None)),
            "bitrate":getattr(c,"bitrate",None),"user_limit":getattr(c,"user_limit",None),
            "flags":getattr(getattr(c,"flags",None),"value",None),
            "overwrites":over,"tags":tags}
    # The existing relative order must remain unchanged even if Discord
    # assigns new position numbers to insert a newly created resource.
    groups={}
    for c in channels:
        key="channels:"+str(getattr(c,"category_id",None))+":"+str(c.type)
        groups.setdefault(key,[]).append(c)
    for k,items in groups.items():orders[k]=[c.id for c in sorted(items,key=lambda c:(c.position,c.id))]
    for r in roles:
        rdata[str(r.id)]={"name":r.name,"permissions":r.permissions.value,"color":r.colour.value,
            "hoist":r.hoist,"mentionable":r.mentionable,"managed":r.managed}
    orders["roles"]=[r.id for r in sorted(roles,key=lambda r:(r.position,-r.id))]
    return {"channels":cdata,"roles":rdata,"order":orders}

async def preview(client,destination):
    if destination.id!=DESTINATION or SOURCE==DESTINATION:
        raise policy.ProtectedResource("wrong destination")
    source=client.get_guild(SOURCE)
    if source is None or source.id!=SOURCE:raise RuntimeError("source unavailable")
    dest_ch=await destination.fetch_channels()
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
    existing_names={c.name.casefold() for c in dest_ch}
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
    volumes={key:len(library.payload(key) or b"") for key in library.VOLUMES}
    if not all(volumes.values()):blockers.append("one or more manuscript payloads missing")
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
              "category count",sum(v["type"]=="category" for v in base["channels"].values()),
              "channel types",dict(Counter(v["type"] for v in base["channels"].values())),
              "baseline",plan["baseline_digest"],flush=True)
        for row in plan["categories"]:
            print("ERRIAD PREVIEW CATEGORY",row["name"],"children",len(row["channels"]),flush=True)
        print("ERRIAD PREVIEW COMPLETE","new categories",len(plan["categories"]),"new channels including categories",plan["new_channel_count"],
              "new roles",len(plan["roles"]),"manuscripts",sum(v>0 for v in plan["manuscripts"].values()),
              "blockers",plan["blockers"],"digest",policy.digest(plan),"writes",0,
              "IMPORT DISABLED pending owner-reviewed plan and guarded adapter",flush=True)
    except Exception as exc:
        print("ERRIAD AUDIT BLOCKED",type(exc).__name__,str(exc),"zero writes",flush=True)
