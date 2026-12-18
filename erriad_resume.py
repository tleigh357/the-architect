"""Explicit recovery of the signed Noctavia expansion; no adoption by name."""
import hmac
import io
import time
import discord
from discord import app_commands
import expansion_policy as P

COLLISION_BLOCKERS={
    "matching expansion category already exists; never adopt by name",
    "matching expansion role already exists; never adopt by name",
}

async def pending_receipt(g,client,W):
    if g.id!=P.DESTINATION:raise P.ProtectedResource("wrong guild")
    raw=await g._state.http.get_all_guild_channels(g.id)
    candidates=[c for c in raw if c.get("type")==0 and c.get("name")==W.CONTROL_NAME]
    if len(candidates)!=1:raise P.ProtectedResource("missing or ambiguous control")
    control=await client.fetch_channel(int(candidates[0]["id"]))
    if control.guild.id!=g.id:raise P.ProtectedResource("wrong control guild")
    async for m in control.history(limit=100):
        if m.author.id!=client.user.id or m.content not in (W.CONTROL_MARK+"pending",W.CONTROL_MARK+"complete"):continue
        if len(m.attachments)!=1 or m.attachments[0].filename!=W.FILENAME:raise P.ProtectedResource("receipt missing")
        r,data=W.unpack(await m.attachments[0].read(),require_complete=False)
        if r.complete:raise P.ProtectedResource("Noctavia is already complete")
        if data["control"]!=control.id or r.owned.get(control.id)!={"kind":"channel","parent":control.category_id}:
            raise P.ProtectedResource("control ID/parent mismatch")
        ids=frozenset(int(x) for section in ("channels","roles") for x in data["baseline"][section])
        if ids!=r.protected:raise P.ProtectedResource("receipt baseline mismatch")
        return control,r,data,m.id
    raise P.ProtectedResource("no valid pending receipt")

def owned_maps(snapshot,r,data,plan):
    """Derive mappings ONLY from authenticated owned IDs, never from name alone."""
    category_names={c["name"] for c in plan["categories"]}
    category_folds={name.casefold() for name in category_names}
    catmap={}
    for cid,rec in r.owned.items():
        if rec["kind"]!="category":continue
        live=snapshot["channels"].get(str(cid))
        if not live or live["type"]!=4 or live["name"] not in category_names or live["name"] in catmap:
            raise P.ProtectedResource("registered category missing, renamed or ambiguous")
        catmap[live["name"]]=cid
    specs={s["name"]:s for s in plan["roles"]}
    rolemap=data["role_ids"]
    for name,rid in rolemap.items():
        live=snapshot["roles"].get(str(rid))
        if name not in specs or r.owned.get(rid)!={"kind":"role","parent":None} or not live or live["name"]!=name or live["permissions"]!=0 or live["managed"]:
            raise P.ProtectedResource("registered role missing, renamed, or privileged")
    if set(rolemap.values())!={rid for rid,rec in r.owned.items() if rec["kind"]=="role"}:
        raise P.ProtectedResource("role receipt mismatch")
    channelmap=data["channel_ids"]
    by_key={ch["key"]:(cat,ch) for cat in plan["categories"] for ch in cat["channels"]}
    for key,cid in channelmap.items():
        if key not in by_key:raise P.ProtectedResource("unrecognized owned channel key")
        cat,spec=by_key[key]
        live=snapshot["channels"].get(str(cid))
        kind="forum" if spec["type"]=="forum" else "channel"
        parent=catmap.get(cat["name"])
        if parent is None or r.owned.get(cid)!={"kind":kind,"parent":parent} or not live or live["type"]!=(15 if kind=="forum" else 0) or live["name"]!=spec["name"] or int(live.get("parent_id",0))!=parent:
            raise P.ProtectedResource("registered channel missing, renamed, or moved")
    if set(channelmap.values())!={cid for cid,rec in r.owned.items() if rec["kind"] in ("channel","forum")}:
        raise P.ProtectedResource("channel receipt mismatch")
    # All name collisions outside the signed registry block (never adopt).
    for c in snapshot["channels"].values():
        if c.get("type")==4 and c["name"].casefold() in category_folds and int(c["id"]) not in catmap.values():
            raise P.ProtectedResource("unowned Noctavia category collision")
        if c.get("parent_id") and int(c["parent_id"]) in catmap.values():
            if int(c["id"]) not in channelmap.values():raise P.ProtectedResource("unregistered channel under owned category; manual review")
    role_folds={name.casefold() for name in specs}
    for rid,live in snapshot["roles"].items():
        if live["name"].casefold() in role_folds and int(rid) not in rolemap.values():raise P.ProtectedResource("unowned role collision")
    return catmap,dict(rolemap),dict(channelmap)

async def preview(g,client,W):
    control,r,data,receipt_id=await pending_receipt(g,client,W)
    snapshot,plan=await W.A.preview(client,g)
    cats,roles,channels=owned_maps(snapshot,r,data,plan)
    blockers=[x for x in plan["blockers"] if x not in COLLISION_BLOCKERS]
    if blockers:raise P.ProtectedResource("; ".join(blockers))
    protected=W.protected_only(snapshot,r.owned)
    if P.digest(protected)==P.digest(data["baseline"]):changes={"channels":[],"roles":[]}
    else:changes={section:[rid for rid,old in data["baseline"][section].items() if protected[section].get(rid)!=old] for section in ("channels","roles")}
    # New authorization binds the current unaffected server snapshot, not
    # deleted original roles. The previous signed receipts remain intact.
    plan["baseline_digest"]=P.digest(protected)
    plan["blockers"]=[]
    review={"resume_version":1,"receipt_id":receipt_id,"prior_plan":data["plan"],"new_plan":plan,
            "protected_digest":P.digest(protected),"prior_registered_ids":sorted(r.owned),
            "protected_changes_since_original_receipt":changes,"categories":cats,"roles":roles,"channels":channels,
            "remaining_categories":len(plan["categories"])-len(cats),
            "remaining_roles":len(plan["roles"])-len(roles),
            "remaining_channels":sum(len(c["channels"]) for c in plan["categories"])-len(channels)}
    return review,protected,r,data,control

async def execute(g,client,W,actor,approval):
    if g.id!=P.DESTINATION or not await W.A.may_import(g,actor):raise P.ProtectedResource("authorized Erriad staff only")
    review,baseline,r,data,control=await preview(g,client,W)
    if not hmac.compare_digest(P.digest(review),approval):raise P.ProtectedResource("resume review changed")
    plan=review["new_plan"]
    source=client.get_guild(P.SOURCE)
    docs=await W.A.public_manuscripts(source,client,await source.fetch_channels(),include_bytes=True)
    if {k:{a:b for a,b in v.items() if a!="data"} for k,v in docs.items()}!=plan["manuscripts"]:
        raise P.ProtectedResource("manuscript set changed")
    class ResumeWriter(W.Writer):
        """Persist signed checkpoints, throttle repeated global readback, reuse
        only positively recognized existing bot-owned resources."""
        last_check=0.0
        async def verify(self,force=False):
            now=time.monotonic()
            if force or now-self.last_check>=15:
                await super().verify()
                self.last_check=now
        async def receipt(self):
            await super().receipt()
            print("ERRIAD RESUME CHECKPOINT",len(self.r.owned),"owned records",flush=True)
        async def category(self,name,access=None):
            if name in self.categories:
                c=g.get_channel(self.categories[name]) or await client.fetch_channel(self.categories[name])
                self.verify_overwrites(c,self.perms(access))
                return c
            return await super().category(name,access)
        async def role(self,spec):
            if spec["name"] in self.roles:return self.roles[spec["name"]]
            return await super().role(spec)
        async def channel(self,category,spec,access=None):
            if spec["key"] in self.channels:
                c=self.channels[spec["key"]]
                if c.category_id!=category.id:raise P.ProtectedResource("registered channel parent changed")
                self.verify_overwrites(c,self.perms(access,moderators=spec["key"]!="expansion-control"))
                return c
            return await super().channel(category,spec,access)
        async def post(self,forum,name,embed):
            if not hasattr(self,"_post_cache"):self._post_cache={}
            if forum.id not in self._post_cache:
                entries={}
                for cid,rec in self.r.owned.items():
                    if rec!={"kind":"thread","parent":forum.id}:continue
                    t=g.get_thread(cid) or await client.fetch_channel(cid)
                    if t.guild.id!=g.id or t.parent_id!=forum.id:raise P.ProtectedResource("registered forum thread moved")
                    entries.setdefault(t.name,[]).append(t)
                self._post_cache[forum.id]=entries
            found=self._post_cache[forum.id].get(name,[])
            if len(found)>1:raise P.ProtectedResource("duplicate registered forum starter")
            if found:
                t=found[0]
                m=await t.fetch_message(t.id)
                if m.author.id!=client.user.id or not m.embeds or m.embeds[0].title!=embed.title:
                    raise P.ProtectedResource("registered thread starter changed")
                return t
            await self.verify()
            t=await super().post(forum,name,embed)
            self._post_cache[forum.id][name]=[t]
            return t
        async def message(self,c,**kwargs):
            found=[mid for mid,rec in self.r.owned.items() if rec=={"kind":"message","parent":c.id}]
            if len(found)>1:raise P.ProtectedResource("multiple registered seed messages; manual review")
            if found:
                m=await c.fetch_message(found[0])
                if m.author.id!=client.user.id:raise P.ProtectedResource("seed message authorship changed")
                f=kwargs.get("file")
                if f:
                    if len(m.attachments)!=1 or m.attachments[0].filename!=f.filename or m.content!=kwargs.get("content"):
                        raise P.ProtectedResource("registered manuscript message changed")
                else:
                    embeds=kwargs.get("embeds") or ([kwargs["embed"]] if "embed" in kwargs else [])
                    if [e.title for e in m.embeds]!=[e.title for e in embeds]:raise P.ProtectedResource("registered seed changed")
                return m
            await self.verify()
            return await super().message(c,**kwargs)
        async def finalize_category_order(self):
            await self.verify(force=True)
            await super().finalize_category_order()
            await self.verify(force=True)
    w=ResumeWriter(g,client,baseline,plan,W.A.staff_roles(await g.fetch_roles()))
    w.plan_hash=P.digest(review)
    w.r=P.Ownership(g.id,frozenset(int(rid) for section in ("channels","roles") for rid in baseline[section]),
                    dict(r.owned),False)
    w.control=control
    w.categories.update(review["categories"])
    live_roles={role.id:role for role in await g.fetch_roles()}
    for name,rid in review["roles"].items():w.roles[name]=live_roles[rid]
    for key,cid in review["channels"].items():
        ch=g.get_channel(cid) or await client.fetch_channel(cid)
        if ch.guild.id!=g.id:raise P.ProtectedResource("registered channel wrong guild")
        w.channels[key]=ch
    await w.verify(force=True)
    await w.receipt()
    print("ERRIAD RESUME STARTED",actor,"digest",P.digest(review),"prior",len(r.owned),flush=True)
    admin=plan["categories"][-1]
    # Control already exists. Reuse every verified category and channel.
    c=await w.category(admin["name"])
    for spec in plan["roles"]:await w.role(spec)
    for spec in admin["channels"]:
        if spec["key"]!="expansion-control":await w.channel(c,spec,W.resource_access(spec,w.roles))
    for cat in plan["categories"][:-1]:
        access={}
        for spec in cat["channels"]:
            for name in W.resource_access(spec,w.roles):access[name]={"view_channel":True}
        access["Noctavia · Staff"]={"view_channel":True}
        newcat=await w.category(cat["name"],access)
        for spec in cat["channels"]:await w.channel(newcat,spec,W.resource_access(spec,w.roles))
    return await W.publish_and_finalize(w,docs)

async def register(client,W):
    target=discord.Object(id=P.DESTINATION)
    @app_commands.command(name="noctavia-resume-preview",description="Review the existing signed partial Noctavia import; no new writes")
    @app_commands.default_permissions(manage_messages=True)
    async def resume_preview(i:discord.Interaction):
        if i.guild_id!=P.DESTINATION or i.guild is None:return await i.response.send_message("Wrong server.",ephemeral=True)
        await i.response.defer(ephemeral=True,thinking=True)
        try:
            if not await W.A.may_import(i.guild,i.user.id):raise P.ProtectedResource("authorized staff only")
            review,_,_,_,_=await preview(i.guild,client,W)
            print("ERRIAD RESUME PREVIEW",review["remaining_categories"],review["remaining_channels"],review["remaining_roles"],"zero writes",flush=True)
            await i.followup.send(f"**Resume only; no writes.**\nReuse {len(review['categories'])} categories, {len(review['channels'])} channels, {len(review['roles'])} roles.\n"
                f"Remaining: {review['remaining_categories']} categories, {review['remaining_channels']} channels, {review['remaining_roles']} roles plus unpublished lore.\n"
                "This explicitly accepts the currently observed Erriad configuration as the protected baseline; does not restore deleted resources. "
                "Do not alter existing channels/roles while import runs.\nApproval digest: `"+P.digest(review)+"`\nUse /noctavia-resume with this digest.",
                file=discord.File(io.BytesIO(P.canonical(review)),filename="Noctavia-Resume-Preview.json"),ephemeral=True)
        except Exception as exc:
            print("ERRIAD RESUME PREVIEW BLOCKED",type(exc).__name__,str(exc),flush=True)
            await i.followup.send("Resume blocked: "+str(exc)+"; no change.",ephemeral=True)
    @app_commands.command(name="noctavia-resume",description="Finish only the verified Noctavian partial import; approval digest required")
    @app_commands.default_permissions(manage_messages=True)
    async def resume_command(i:discord.Interaction,approval_digest:str):
        if i.guild_id!=P.DESTINATION or i.guild is None:return await i.response.send_message("Wrong server.",ephemeral=True)
        await i.response.defer(ephemeral=True,thinking=True)
        if W.LOCK.locked():return await i.followup.send("Another expansion operation is running.",ephemeral=True)
        async with W.LOCK:
            try:
                count=await execute(i.guild,client,W,i.user.id,approval_digest.strip())
                try:await i.followup.send(f"Noctavia complete; {count} registered records. Existing Erriad remains protected.",ephemeral=True)
                except discord.HTTPException:pass
            except Exception as exc:
                print("ERRIAD RESUME STOPPED",type(exc).__name__,str(exc),flush=True)
                try:await i.followup.send("Resume stopped safely. Review the latest receipt before retrying: "+str(exc),ephemeral=True)
                except discord.HTTPException:pass
    client.tree.add_command(resume_preview,guild=target)
    client.tree.add_command(resume_command,guild=target)
    print("ERRIAD RESUME COMMANDS REGISTERED; no automatic writes",flush=True)
    try:
        rev,_,_,_,_=await preview(client.get_guild(P.DESTINATION),client,W)
        print("ERRIAD RESUME READONLY READY",rev["remaining_categories"],rev["remaining_channels"],rev["remaining_roles"],"zero writes",flush=True)
    except Exception as exc:
        print("ERRIAD RESUME READONLY BLOCKED",type(exc).__name__,str(exc),"zero writes",flush=True)
