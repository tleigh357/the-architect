"""Private submission forms and a narrowly scoped, post-import consolidation.
No startup mutation. Only the signed, completed Erriad expansion is eligible.
"""
import io
import re
import discord
from discord import app_commands
import expansion_policy as P

# Each surviving forum receives a persistent form on its existing Start Here post.
# The values are the ONLY redundant channels eligible for retirement.
FORMS={
    "bestiary-field-guide":(
        "Submit a discovery","Creature, plant, phenomenon, mineral, ruin, folklore or other discovery.",
        "Include appearance, habitat, behavior, properties, provenance, and what is known versus rumored.",
        ("field-observations",)),
    "guilds-and-organizations":(
        "Propose an organization","Guild, order, association, or faction.",
        "Include purpose, location, leadership, membership, affiliations, obligations, plot hooks and unsettled lore.",
        ("organization-proposals",)),
    "chronicles":(
        "Submit a chronicle","A completed event, historical finding, or proposed development.",
        "Include chronology, location, participants, outcome, unresolved facts and effects on canon.",
        ("chronicle-submissions",)),
    "character-dossiers":(
        "Apply for a character","Name, species, occupation and affiliation of your proposed character.",
        "Include age/apparent age, pronouns, origin, residence, appearance, temperament, history, titles, "
        "innate magic/limits, relationships and plot hooks. Check the royal registry before claiming a seat.",
        ("character-guide","character-applications")),
}
CUSTOM_PREFIX="noctavia:form:v1:"
INTRO="\n\n**❦ Submit for staff review**\n"
REVIEW_MARK="Noctavia submission · "

def known_retirements():
    return {old:new for new,(_,_,_,olds) in FORMS.items() for old in olds}

def replace_links(value, replacements):
    if not value:return value
    for old,new in replacements.items():
        value=value.replace(f"<#{old}>",f"<#{new}>")
        value=value.replace(f"https://discord.com/channels/{P.DESTINATION}/{old}",f"https://discord.com/channels/{P.DESTINATION}/{new}")
    return value

def verify_owned(r,data,key,kind):
    cid=data["channel_ids"].get(key)
    if cid is None:raise P.ProtectedResource("registered channel missing: "+key)
    r.authorize(P.DESTINATION,"edit",rid=cid,kind=kind)
    return cid

async def register(client, W):
    """Called on ready; registration only. Form installation requires staff action."""
    mentions=discord.AllowedMentions.none()
    reason="Noctavia approved post-import form consolidation"
    async def owned_channel(g,r,data,key,kind):
        cid=verify_owned(r,data,key,kind)
        ch=await client.fetch_channel(cid)
        if ch.guild.id!=P.DESTINATION or ch.category_id!=r.owned[cid]["parent"]:
            raise P.ProtectedResource("channel ownership or parent mismatch")
        return ch

    async def starter(g,r,data,key):
        forum=await owned_channel(g,r,data,key,"forum")
        # Locate the exact owned bot-authored Start Here starter.
        candidates=[]
        active=[t for t in await g.active_threads() if t.parent_id==forum.id]
        archived=[t async for t in forum.archived_threads(limit=None)]
        threads={t.id:t for t in active+archived}
        for tid,t in threads.items():
            if r.owned.get(tid)!={"kind":"thread","parent":forum.id}:continue
            if t.guild.id!=P.DESTINATION or t.parent_id!=forum.id:raise P.ProtectedResource("thread escaped its parent")
            if t.name.casefold().startswith("start here"):
                m=await t.fetch_message(t.id)
                if m.author.id!=client.user.id or len(m.embeds)!=1 or m.attachments:
                    raise P.ProtectedResource("starter is not the registered reference")
                candidates.append((t,m))
        if len(candidates)!=1:raise P.ProtectedResource("ambiguous forum introduction: "+key)
        return forum,*candidates[0]

    async def verified_member(i,r,data,forum):
        if i.guild_id!=P.DESTINATION or i.guild is None or i.channel is None:
            raise P.ProtectedResource("wrong server")
        if getattr(i.channel,"parent_id",None)!=forum.id:
            raise P.ProtectedResource("form must be opened in its Noctavia forum")
        member=await i.guild.fetch_member(i.user.id)
        if member.bot or not forum.permissions_for(member).view_channel:
            raise P.ProtectedResource("no forum access")
        role_ids={rid for rid in data["role_ids"].values() if r.owned.get(rid,{}).get("kind")=="role"}
        if not (role_ids & {role.id for role in member.roles}) and not await W.A.may_import(i.guild,i.user.id):
            raise P.ProtectedResource("no Noctavian access")

    class SubmissionModal(discord.ui.Modal):
        def __init__(self,key):
            caption,subject,prompt,_=FORMS[key]
            super().__init__(title=caption,timeout=600)
            self.key=key
            self.record_title=discord.ui.TextInput(label="Name or title",placeholder=subject[:100],max_length=150)
            self.description=discord.ui.TextInput(label="Details",style=discord.TextStyle.paragraph,placeholder=prompt[:100],max_length=4000)
            self.reference=discord.ui.TextInput(label="Sources or scene links (optional)",style=discord.TextStyle.paragraph,required=False,max_length=1000)
            self.unresolved=discord.ui.TextInput(label="Questions or unresolved canon (optional)",style=discord.TextStyle.paragraph,required=False,max_length=1500)
            for item in (self.record_title,self.description,self.reference,self.unresolved):self.add_item(item)
        async def on_submit(self,i):
            await i.response.defer(ephemeral=True,thinking=True)
            async with W.LOCK:
                try:
                    r,data=await W.registry_for(i.guild,client)
                    forum=await owned_channel(i.guild,r,data,self.key,"forum")
                    await verified_member(i,r,data,forum)
                    staff=await owned_channel(i.guild,r,data,"staff-desk","channel")
                    r.authorize(P.DESTINATION,"create",kind="message",parent=staff.id)
                    # Full text is attached so no Discord embed field can truncate it.
                    title=str(self.record_title.value).strip()
                    body=f"Title: {title}\nSubmitted by Discord user ID: {i.user.id}\nForum: {self.key}\n\nDetails:\n{self.description.value}\n\nSources:\n{self.reference.value or 'None supplied'}\n\nUnresolved:\n{self.unresolved.value or 'None supplied'}"
                    e=discord.Embed(title=REVIEW_MARK+FORMS[self.key][0],description=f"**{discord.utils.escape_markdown(title)}**\nPending review · <@{i.user.id}>\n\n{str(self.description.value)[:1200]}\n\nFull submission is attached. Staff may discuss it with the writer before publishing an approved entry in <#{forum.id}>.",color=W.ROSE)
                    await staff.send(embed=e,file=discord.File(io.BytesIO(body.encode()),filename="Noctavia-Submission.txt"),allowed_mentions=mentions)
                    await i.followup.send("Your submission has been sent privately to Noctavian staff. It is not approved canon yet.",ephemeral=True)
                except Exception as exc:
                    print("ERRIAD FORM REFUSED",type(exc).__name__,str(exc),flush=True)
                    await i.followup.send("Submission could not be delivered. Contact Noctavian staff.",ephemeral=True)

    class FormView(discord.ui.View):
        def __init__(self,key):
            super().__init__(timeout=None)
            button=discord.ui.Button(label=FORMS[key][0],style=discord.ButtonStyle.secondary,custom_id=CUSTOM_PREFIX+key)
            async def open_form(i):
                if i.guild_id!=P.DESTINATION or i.guild is None:
                    return await i.response.send_message("Wrong server.",ephemeral=True)
                # The modal must be sent promptly. The actual submission performs
                # signed ownership, location and member authorization before writes.
                await i.response.send_modal(SubmissionModal(key))
            button.callback=open_form
            self.add_item(button)

    for key in FORMS:client.add_view(FormView(key))

    async def retirement_candidate(g,r,data,key):
        """Return an owned redundant channel only when its entire contents are bot seeds."""
        kind="forum" if key=="character-applications" else "channel"
        ch=await owned_channel(g,r,data,key,kind)
        active=[t for t in await g.active_threads() if t.parent_id==ch.id]
        archived=[]
        if kind=="forum":
            archived=[t async for t in ch.archived_threads(limit=None)]
        else:
            archived=[t async for t in ch.archived_threads(limit=None)]
            # Text channels can contain private threads too. Fail closed if
            # Discord does not permit complete inspection.
            archived.extend([t async for t in ch.archived_threads(limit=None,private=True)])
        threads={t.id:t for t in active+archived}
        if kind=="channel":
            if threads:return None
            async for m in ch.history(limit=None):
                if m.author.id!=client.user.id or r.owned.get(m.id)!={"kind":"message","parent":ch.id} or m.attachments:return None
        else:
            for t in threads.values():
                if r.owned.get(t.id)!={"kind":"thread","parent":ch.id}:return None
                async for m in t.history(limit=None):
                    if m.id!=t.id or m.author.id!=client.user.id or m.attachments:return None
        return ch

    async def persist(g,r,data):
        control=await client.fetch_channel(data["control"])
        if control.guild.id!=P.DESTINATION or r.owned.get(control.id,{}).get("kind")!="channel":
            raise P.ProtectedResource("wrong control")
        raw=W.pack(r,data["baseline"],control.id,data["role_ids"],data["channel_ids"],data["plan"])
        m=await control.send(content=W.CONTROL_MARK+"complete",file=discord.File(io.BytesIO(raw),filename=W.FILENAME),allowed_mentions=mentions)
        fresh=await control.fetch_message(m.id)
        if fresh.author.id!=client.user.id or len(fresh.attachments)!=1 or await fresh.attachments[0].read()!=raw:
            raise P.ProtectedResource("receipt readback failed")

    @app_commands.command(name="noctavia-consolidate",description="Install private forum forms; remove only redundant, empty owned submission channels")
    @app_commands.describe(apply="False previews safely. True installs the forms and removes eligible empty channels.")
    @app_commands.default_permissions(manage_messages=True)
    async def consolidate(i:discord.Interaction,apply:bool=False):
        if i.guild_id!=P.DESTINATION or i.guild is None:return await i.response.send_message("Wrong server.",ephemeral=True)
        await i.response.defer(ephemeral=True,thinking=True)
        async with W.LOCK:
            try:
                r,data=await W.registry_for(i.guild,client)
                await W.allowed_editor(i,r,data)
                before=W.protected_only(await W.raw_snapshot(i.guild),r.owned)
                intros={key:await starter(i.guild,r,data,key) for key in FORMS}
                replacements={}
                pending=[]
                retained=[]
                for old,new in known_retirements().items():
                    if old not in data["channel_ids"]:continue
                    cid=data["channel_ids"][old]
                    # Refuse an alias or mistaken target before any writes.
                    if cid==data["control"] or cid==intros[new][0].id or cid in [x[0].id for x in intros.values()]:
                        raise P.ProtectedResource("retirement target aliases protected resource")
                    ch=await retirement_candidate(i.guild,r,data,old)
                    if ch is None:retained.append(old)
                    else:pending.append((old,new,ch));replacements[cid]=intros[new][0].id
                if not apply:
                    return await i.followup.send("Read-only preview. Forms in: "+", ".join(FORMS)+
                        "\nEligible channels: "+(", ".join(old for old,_,_ in pending) or "none")+
                        "\nPreserved (contain content or threads): "+(", ".join(retained) or "none")+
                        "\nUse /noctavia-consolidate apply:True only when ready.",ephemeral=True)

                # Install forms on existing surviving starters and update only
                # expansion-owned bot references. No replacement channel is created.
                for key,(forum,t,m) in intros.items():
                    r.authorize(P.DESTINATION,"edit",rid=t.id,kind="thread")
                    e=discord.Embed.from_dict(m.embeds[0].to_dict())
                    e.description=replace_links((e.description or "").split(INTRO,1)[0],replacements)
                    if key=="character-dossiers":
                        e.description="This forum holds reviewed character sheets. Apply privately through the form below. Staff publish approved dossiers; significant changes require review."
                    e.description+=INTRO+FORMS[key][2]+" Use the button below; the full submission is delivered privately to staff. No automatic approval."
                    if key=="character-dossiers":
                        e.description+=f"\nCheck <#{data['channel_ids']['royal-registry']}> before claiming any limited title. Other players' choices require consent; magic is innate and finite."
                    if len(e)>6000 or len(e.description)>4096:raise P.ProtectedResource("form starter too long")
                    # Archived threads cannot be edited until reopened; only owned thread may be edited.
                    if t.archived:await t.edit(archived=False,reason=reason)
                    await m.edit(embed=e,view=FormView(key),allowed_mentions=mentions)
                    checked=await t.fetch_message(t.id)
                    if not checked.components or checked.embeds[0].description!=e.description:
                        raise P.ProtectedResource("form readback failed")
                # Only the Royal Library volume and index starters contain
                # other generated references to the retiring channels.
                library_id=verify_owned(r,data,"royal-library","forum")
                for rid,rec in list(r.owned.items()):
                    if rec!={"kind":"thread","parent":library_id}:continue
                    ch=await client.fetch_channel(rid)
                    if ch.guild.id!=P.DESTINATION or ch.parent_id!=library_id:raise P.ProtectedResource("reference escaped destination")
                    m=await ch.fetch_message(rid)
                    if m.author.id!=client.user.id or len(m.embeds)!=1 or m.attachments:raise P.ProtectedResource("library reference changed")
                    e=discord.Embed.from_dict(m.embeds[0].to_dict())
                    changed=replace_links(e.description,replacements)!=e.description
                    e.description=replace_links(e.description,replacements)
                    for ix,f in enumerate(e.fields):
                        value=replace_links(f.value,replacements)
                        if value!=f.value:
                            e.set_field_at(ix,name=f.name,value=value,inline=f.inline);changed=True
                    if not changed:continue
                    r.authorize(P.DESTINATION,"edit",rid=rid,kind="thread")
                    if ch.archived:await ch.edit(archived=False,reason=reason)
                    await m.edit(embed=e,allowed_mentions=mentions)
                # Deletion is scoped to the five known, registered, bot-only
                # redundant channels, with a fresh content check immediately before it.
                removed=[]
                for old,new,ch in pending:
                    verified=await retirement_candidate(i.guild,r,data,old)
                    if verified is None or verified.id!=ch.id:
                        retained.append(old);continue
                    r.authorize(P.DESTINATION,"edit",rid=ch.id,kind="forum" if old=="character-applications" else "channel")
                    P.verify_protected(before,W.protected_only(await W.raw_snapshot(i.guild),r.owned))
                    await ch.delete(reason=reason)
                    raw=await i.guild._state.http.get_all_guild_channels(P.DESTINATION)
                    if any(int(x["id"])==ch.id for x in raw):raise P.ProtectedResource("retirement did not read back")
                    del data["channel_ids"][old]
                    removed.append(old)
                    await persist(i.guild,r,data)
                P.verify_protected(before,W.protected_only(await W.raw_snapshot(i.guild),r.owned))
                print("ERRIAD FORMS COMPLETE",len(FORMS),"removed",removed,"retained",retained,flush=True)
                await i.followup.send("Forms installed. Removed: "+(", ".join(removed) or "none")+"; preserved: "+(", ".join(retained) or "none")+". Original Erriad resources verified unchanged.",ephemeral=True)
            except Exception as exc:
                print("ERRIAD FORMS STOPPED",type(exc).__name__,str(exc),flush=True)
                await i.followup.send("Consolidation stopped safely. Check the expansion registry and retained channels before retrying.",ephemeral=True)
    client.tree.add_command(consolidate,guild=W.TARGET)
