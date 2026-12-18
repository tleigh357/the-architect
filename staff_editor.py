"""Persistent Noctavia staff controls. Guild-scoped; no message observation."""
import asyncio
import os
import re
import time
import discord
from discord import app_commands
import royal_registry as royal
import redesign_noctavia as v2
import entry_gate
import community_roles
import polish_lore
import rename_noctavia
import publish_volumes
import library_forum
import scene_channels
import server_language
import location_topics
import clean_scene_posts
import erriad_expansion
import erriad_writer

TARGET=discord.Object(id=v2.TARGET)
MENTIONS=discord.AllowedMentions.none()
LOCKS={}
SLOTS=royal.SLOTS

def lock(mid):
    return LOCKS.setdefault(mid,asyncio.Lock())

def footer(e):
    return e.footer.text or ""

async def authorized(i):
    if i.guild_id!=v2.TARGET or i.guild is None:return False
    member=await i.guild.fetch_member(i.user.id)
    if member.id==i.guild.owner_id or member.guild_permissions.administrator:return True
    roles=[r for r in i.guild.roles if r.name=="Staff"]
    return len(roles)==1 and roles[0] in member.roles

async def reply(i,s):
    if i.response.is_done():await i.followup.send(s,ephemeral=True,allowed_mentions=MENTIONS)
    else:await i.response.send_message(s,ephemeral=True,allowed_mentions=MENTIONS)

def registry(m):
    return bool(m.guild and m.guild.id==v2.TARGET and m.author.id==client.user.id and isinstance(m.channel,discord.TextChannel) and m.channel.name==royal.NAME and m.channel.topic==royal.TOPIC and len(m.embeds)==4 and footer(m.embeds[0])==royal.MARK+" | charter")

def read_claims(m):
    if not registry(m):raise ValueError("Registry not recognized.")
    found={}
    for e in m.embeds[1:3]:
        for line in (e.description or "").splitlines():
            match=re.fullmatch(r"\*\*(.+?)\*\* — (.+)",line)
            if match:
                name,value=match.groups()
                if name not in SLOTS or name in found:raise ValueError("Unexpected registry format.")
                found[name]=value
    if set(found)!=set(SLOTS):raise ValueError("Registry does not have exactly twelve slots.")
    return found

def lore_source(m):
    if not m.guild or m.guild.id!=v2.TARGET or m.author.id!=client.user.id or len(m.embeds)!=1:return None
    new_volume=library_forum.recognized(m,client)
    if new_volume:return new_volume
    volume=publish_volumes.valid_source(m,client)
    if volume:return volume
    mark=footer(m.embeds[0])
    for src in v2.DATA["lore"]:
        if mark== "NOCTAVIA  •  In Tenebris, Aeternitas  |  "+v2.MARK+" / "+src:
            return src
    return None

async def audit(i,m,action):
    # No source text or claim details are copied into a different access scope.
    print("STAFF EDIT",action,"guild",i.guild_id,"staff",i.user.id,"message",m.id,flush=True)

class ClaimModal(discord.ui.Modal,title="Edit royal position"):
    claim=discord.ui.TextInput(label="Approved character name (blank = available)",required=False,max_length=100)
    def __init__(self,m,slot,before):
        super().__init__(timeout=300)
        self.channel_id=m.channel.id;self.message_id=m.id;self.slot=slot;self.before=before
        self.claim.default="" if before=="Available" else before
    async def on_submit(self,i):
        await i.response.defer(ephemeral=True)
        try:
            if not await authorized(i):return await reply(i,"Only authorized staff may edit claims.")
            value=str(self.claim.value).strip() or "Available"
            if value.casefold()=="available":value="Available"
            if any(c in value for c in "\r\n@") or "**" in value:return await reply(i,"Enter a single character name without mentions or formatting.")
            async with lock(self.message_id):
                ch=await client.fetch_channel(self.channel_id)
                m=await ch.fetch_message(self.message_id)
                claims=read_claims(m)
                if claims[self.slot]!=self.before:return await reply(i,"This slot changed while you were editing. Reopen the registry and try again.")
                if value!="Available" and any(s!=self.slot and n.casefold()==value.casefold() for s,n in claims.items()):
                    return await reply(i,"That character already occupies another royal slot.")
                claims[self.slot]=value
                es=[discord.Embed.from_dict(e.to_dict()) for e in m.embeds]
                for index,slots in [(1,SLOTS[:7]),(2,SLOTS[7:])]:
                    es[index].description="\n".join("**"+s+"** — "+claims[s] for s in slots)+"\n\nClaims are confirmed by staff only. Use Edit royal slots to update the roster."
                es[0].set_field_at(0,name="Royal positions claimed",value=f"{sum(v!='Available' for v in claims.values())} / 12",inline=False) if es[0].fields else es[0].add_field(name="Royal positions claimed",value=f"{sum(v!='Available' for v in claims.values())} / 12",inline=False)
                await m.edit(embeds=es,view=RoyalView(),allowed_mentions=MENTIONS)
                await audit(i,m,"royal-slot "+self.slot)
            await reply(i,self.slot+" updated.")
        except (discord.HTTPException,ValueError) as e:
            await reply(i,"Could not safely update the registry: "+type(e).__name__)

class SlotSelect(discord.ui.Select):
    def __init__(self,m,claims):
        self.channel_id=m.channel.id;self.message_id=m.id;self.claims=claims
        super().__init__(placeholder="Choose a royal position",options=[discord.SelectOption(label=s,value=s,description=("Available" if claims[s]=="Available" else "Claimed")) for s in SLOTS])
    async def callback(self,i):
        if not await authorized(i):return await reply(i,"Only authorized staff may edit claims.")
        ch=await client.fetch_channel(self.channel_id);m=await ch.fetch_message(self.message_id)
        claims=read_claims(m);slot=self.values[0]
        await i.response.send_modal(ClaimModal(m,slot,claims[slot]))

class RoyalView(discord.ui.View):
    def __init__(self):super().__init__(timeout=None)
    @discord.ui.button(label="Edit royal slots",emoji="✏️",style=discord.ButtonStyle.secondary,custom_id="noctavia:royal:edit:v1")
    async def edit(self,i,button):
        try:
            if not await authorized(i):return await reply(i,"Only authorized staff may edit the royal roster.")
            claims=read_claims(i.message)
            view=discord.ui.View(timeout=180);view.add_item(SlotSelect(i.message,claims))
            await i.response.send_message("Choose a position to claim, correct or release.",view=view,ephemeral=True,allowed_mentions=MENTIONS)
        except (discord.HTTPException,ValueError):await reply(i,"Unable to open the registry safely.")

class LoreModal(discord.ui.Modal,title="Edit published Noctavian lore"):
    heading=discord.ui.TextInput(label="Heading",max_length=256)
    body=discord.ui.TextInput(label="Lore (Markdown supported)",style=discord.TextStyle.paragraph,max_length=4000)
    def __init__(self,m):
        super().__init__(timeout=300)
        self.channel_id=m.channel.id;self.message_id=m.id
        self.before=m.embeds[0].to_dict()
        self.heading.default=m.embeds[0].title or ""
        self.body.default=m.embeds[0].description or ""
    async def on_submit(self,i):
        await i.response.defer(ephemeral=True)
        try:
            if not await authorized(i):return await reply(i,"Only authorized staff may edit published lore.")
            async with lock(self.message_id):
                ch=await client.fetch_channel(self.channel_id)
                m=await ch.fetch_message(self.message_id)
                src=lore_source(m)
                if not src:return await reply(i,"This message is not a recognized Noctavia lore page.")
                if m.embeds[0].to_dict()!=self.before:return await reply(i,"This page changed while you were editing. Reopen it before saving.")
                e=discord.Embed.from_dict(self.before);e.title=str(self.heading.value);e.description=str(self.body.value)
                # Edit in place: never publish to a different channel or widen permissions.
                await m.edit(embed=e,view=RulesView() if src==entry_gate.RULES else LoreView(),allowed_mentions=MENTIONS)
                await audit(i,m,"lore "+src)
            await reply(i,"Lore updated in its original location. No permissions changed.")
        except (discord.HTTPException,ValueError) as e:
            await reply(i,"Could not edit this page: "+type(e).__name__+". If the thread is archived or locked, staff may need to reopen it first.")

async def open_lore(i: discord.Interaction,m: discord.Message):
    try:
        if not await authorized(i):return await reply(i,"Only authorized staff may edit published lore.")
        if not lore_source(m):return await reply(i,"Select a published Noctavia lore embed created by The Architect.")
        if len(m.embeds[0].description or "")>4000:return await reply(i,"This page is too long for the Discord editor.")
        await i.response.send_modal(LoreModal(m))
    except discord.HTTPException:await reply(i,"Unable to verify edit access.")

class LoreView(discord.ui.View):
    def __init__(self):super().__init__(timeout=None)
    @discord.ui.button(label="Edit lore",emoji="✏️",style=discord.ButtonStyle.secondary,custom_id="noctavia:lore:edit:v1")
    async def edit(self,i,button):await open_lore(i,i.message)


# Ordered navigation: known channels only. Unknown user-created channels are
# retained, and no access overwrites, source messages or channel types change.
NAV=[
 ["welcome","rules-and-consent","choose-your-roles","announcements","the-bots","introductions","questions-and-help","visitor-information"],
 ["royal-library","history-and-geography","religion-and-culture","laws-and-governance","species-and-magic"],
 ["out-of-character","royal-registry","character-dossiers","character-applications","role-requests","plotting-and-connections","worldbuilding"],
 ["capital-streets","inn-and-tavern","the-capital"],
 ["the-everveil","the-lowlands","lake-asterelle","the-mountains","the-coast","the-borderlands"],
 ["throne-room","royal-ballroom","royal-court","council-chamber","royal-council","diplomatic-chambers","diplomacy","private-residences"],
 ["cathedral-and-temples","sacred-unions","clerical-council","confessional-requests","clerical-affairs","the-inquisition"],
 ["guard-barracks","military-council","guard-and-command"],
 ["noble-parlour","noble-assembly","house-of-the-veil","house-of-the-chalice","house-of-the-thorn","house-of-the-gilded-rose","house-of-the-obsidian-quill","house-of-the-ivory-moon"],
 ["velvet-parlour","velvet-salons","the-whisper-market","sanguine-houses"],
 ["canon-ledger","approved-events","house-records","treaties-and-continuity","pending-lore"],
 ["staff-discussion","staff-records"],
 ["council-discussion","pending-canon"]
]
COUNCIL="〘 ᴛʜᴇ ᴄᴏᴜɴᴄɪʟ ᴏꜰ ᴄᴀɴᴏɴ 〙"
PREFIX_TEXT="✧・"
def plain(n):return scene_channels.canonical(n)
def channel_kind(ch):
    if isinstance(ch,discord.ForumChannel):return "forum"
    if isinstance(ch,discord.TextChannel):return "text"
    return str(ch.type)
def scope(g,ch):
    return "public" if ch.permissions_for(g.default_role).view_channel else "restricted"
def fingerprint(ch):
    return (getattr(ch,"category_id",None),tuple(sorted((x.id,o.pair()[0].value,o.pair()[1].value) for x,o in ch.overwrites.items())),getattr(ch,"nsfw",False))
async def organize_navigation(g):
    before=await g.fetch_channels()
    categories=[x for x in before if isinstance(x,discord.CategoryChannel)]
    ordered=[v2.category_style(n) for n,_ in v2.CATS]+[COUNCIL]
    by_name={}
    for cat in categories:by_name.setdefault(cat.name,[]).append(cat)
    if any(len(by_name.get(n,[]))!=1 for n in ordered):
        print("NAV AUDIT: expected category missing or duplicated; no reordering applied",flush=True)
        for cat in categories:print("NAV CATEGORY",cat.name,flush=True)
        return
    known=[by_name[n][0] for n in ordered]
    ids={c.id for c in known}
    unknown=sorted([c for c in categories if c.id not in ids],key=lambda c:(c.position,c.id))
    old={c.id:fingerprint(c) for c in before}
    # Only the original unstyled setup text channels are renamed.
    # Existing custom channel names and topics remain untouched.
    original_names=v2.KEEP|{"canon-ledger","approved-events","house-records","treaties-and-continuity","pending-lore"}
    known_ids={c.id:i for i,c in enumerate(known)}
    renamed=0
    for ch in before:
        if not isinstance(ch,discord.TextChannel) or ch.name not in original_names:continue
        index=known_ids.get(ch.category_id)
        if index is None or ch.name not in NAV[index]:continue
        if ch.topic not in ("Noctavia • Development lore / notices","Noctavia • Roleplay and worldbuilding"):continue
        dest=PREFIX_TEXT+ch.name
        if any(c.id!=ch.id and c.name==dest and getattr(c,"category_id",None)==ch.category_id for c in before):continue
        await ch.edit(name=dest,reason="Noctavia cohesive navigation",)
        renamed+=1
    current=await g.fetch_channels()
    known_order={c.id:i for i,c in enumerate(known+unknown)}
    payload=[{"id":c.id,"position":i} for i,c in enumerate(known+unknown)]
    # Discord sorts text and forum channels within the same text-channel bucket.
    # Reorder only children already in their own category; no sync_permissions.
    for cat,index in [(c,i) for i,c in enumerate(known)]:
        rank={n:i for i,n in enumerate(NAV[index])}
        children=[ch for ch in current if getattr(ch,"category_id",None)==cat.id]
        text=[ch for ch in children if isinstance(ch,(discord.TextChannel,discord.ForumChannel))]
        text.sort(key=lambda ch:(rank.get(plain(ch.name),999),ch.position,ch.id))
        payload.extend({"id":ch.id,"position":i} for i,ch in enumerate(text))
    # Do not include any parent_id or lock_permissions field: position only.
    await g._state.http.bulk_channel_update(g.id,payload,reason="Noctavia cohesive navigation order")
    after=await g.fetch_channels()
    changed=[ch.name for ch in after if ch.id in old and old[ch.id]!=fingerprint(ch)]
    if changed:raise RuntimeError("Navigation audit found unexpected permission/category changes: "+", ".join(changed))
    print("NAV AUDIT: renamed",renamed,"| category/access fingerprints unchanged",flush=True)
    counts={"text":0,"forum":0,"other":0}
    aftercats=sorted([ch for ch in after if isinstance(ch,discord.CategoryChannel)],key=lambda ch:(ch.position,ch.id))
    for cat in aftercats:
        children=sorted([ch for ch in after if getattr(ch,"category_id",None)==cat.id],key=lambda ch:(ch.position,ch.id))
        details=[]
        for ch in children:
            kind=channel_kind(ch);counts[kind if kind in counts else "other"]+=1
            details.append(kind[0].upper()+":"+ch.name+" ["+scope(g,ch)+"]")
        print("NAV CATEGORY",cat.name,"|","; ".join(details),flush=True)
        if cat.id not in ids:print("NAV REVIEW: extra category preserved",cat.name,flush=True)
    uncategorized=[ch for ch in after if not isinstance(ch,discord.CategoryChannel) and getattr(ch,"category_id",None) is None]
    for ch in uncategorized:print("NAV REVIEW: uncategorized channel preserved",channel_kind(ch),ch.name,flush=True)
    print("NAV AUDIT COMPLETE:",len(aftercats),"categories;",counts,"; uncategorized",len(uncategorized),flush=True)


class RulesView(LoreView):
    @discord.ui.button(label="I Agree · Enter Noctavia",emoji="✅",style=discord.ButtonStyle.success,custom_id="noctavia:rules:accept:v1")
    async def accept_rules(self,i,button):
        await entry_gate.accept(i,client)

class Architect(discord.Client):
    def __init__(self):
        super().__init__(intents=discord.Intents.default(),allowed_mentions=MENTIONS)
        self.tree=app_commands.CommandTree(self)
        self.initialized=False
    async def setup_hook(self):
        self.add_view(RoyalView())
        self.add_view(LoreView())
        self.add_view(RulesView())
        self.add_view(community_roles.RolesView())
        self.tree.add_command(app_commands.ContextMenu(name="Edit Noctavia lore",callback=open_lore),guild=TARGET)
        await self.tree.sync(guild=TARGET)
    async def on_ready(self):
        if self.initialized:return
        self.initialized=True
        # Full source/receipt audits are explicit commands; avoid a burst of
        # API requests on every reconnect.
        try:
            await erriad_writer.register(self)
        except Exception as e:
            print('ERRIAD COMMAND REGISTRATION FAILED',type(e).__name__,str(e),flush=True)
        # One-time legacy migrations are not startup maintenance. Persistent views
        # and guild-specific staff commands are still registered by setup_hook.
        if os.getenv('NOCTAVIA_RUN_LEGACY_SETUP') != '1':
            print('ARCHITECT STAFF CONTROLS ONLINE; legacy setup disabled',flush=True)
            return
        try:
            g=self.get_guild(v2.TARGET)
            if g is None:raise RuntimeError("Target guild missing")
            await royal.install(g,self)
            ch=next(c for c in g.text_channels if c.name==royal.NAME and c.topic==royal.TOPIC)
            async for m in ch.history(limit=None):
                if registry(m):
                    read_claims(m)
                    if not m.components:await m.edit(view=RoyalView(),allowed_mentions=MENTIONS)
                    print("ROYAL EDITOR READY:",ch.id,"message:",m.id,flush=True)
                    break
            # Only known setup lore posts. Avoid scanning ordinary player messages.
            attached=0
            for old,(new,groups) in zip(v2.DATA["categories"],v2.CATS):
                cat=next((c for c in g.categories if c.name==v2.category_style(new)),None)
                if cat is None:continue
                for _,name,srcs,_,_,_ in groups:
                    wanted={v2.post_style(src)[:100] for src in srcs if src in v2.DATA["lore"]}
                    if not wanted:continue
                    f=next((c for c in cat.channels if isinstance(c,discord.ForumChannel) and c.name==v2.forum_style(name)),None)
                    if not f:continue
                    try:
                        threads={t.id:t for t in f.threads if t.name in wanted}
                        async for t in f.archived_threads(limit=None):
                            if t.name in wanted:threads[t.id]=t
                        for t in threads.values():
                            try:
                                m=await t.fetch_message(t.id)
                                if lore_source(m) and not m.components and not t.archived:
                                    await m.edit(view=LoreView(),allowed_mentions=MENTIONS);attached+=1
                            except discord.HTTPException:continue
                    except (discord.HTTPException,TypeError,ValueError):continue
            print("LORE EDITOR READY: context menu registered; visible buttons added:",attached,flush=True)
            try:
                await entry_gate.configure(g,self,RulesView(),LoreView())
            except Exception as e:
                print("ENTRY GATE FAILED:",type(e).__name__,str(e),flush=True)
            else:
                try:
                    await community_roles.install(g,self)
                except Exception as e:
                    print("ROLE PAGE FAILED:",type(e).__name__,str(e),flush=True)
            has_library=any(isinstance(c,discord.ForumChannel) and library_forum.is_name(c.name) for c in g.channels)
            # The initial migration has already completed once a new library exists.
            # Re-running old installers against retired channel layouts would be misleading.
            if not has_library:
                try:
                    await rename_noctavia.apply(g,self,LoreView())
                except Exception as e:
                    print("NAMING MIGRATION FAILED:",type(e).__name__,str(e),flush=True)
                try:
                    polish_lore.PAGES.update({k:rename_noctavia.replace_names(v) for k,v in polish_lore.PAGES.items()})
                    await polish_lore.apply(g,self,LoreView())
                except Exception as e:
                    print("LORE POLISH FAILED:",type(e).__name__,str(e),flush=True)
                try:
                    await publish_volumes.apply(g,self,LoreView())
                except Exception as e:
                    print("VOLUME PUBLISH FAILED:",type(e).__name__,str(e),flush=True)
            if has_library:
                try:
                    await scene_channels.apply(g,self,LoreView(),lore_source)
                    await scene_channels.stylize(g,self)
                except Exception as e:
                    print("SCENE MIGRATION FAILED:",type(e).__name__,str(e),flush=True)
            try:
                for row in NAV:
                    for index,name in enumerate(row):
                        row[index]=rename_noctavia.CHANNELS.get(name,name)
                await organize_navigation(g)
            except Exception as e:
                print("NAV AUDIT FAILED:",type(e).__name__,str(e),flush=True)
            try:
                await library_forum.apply(g,self,LoreView())
                await server_language.apply(g,self)
            except Exception as e:
                print("LIBRARY CONSOLIDATION FAILED:",type(e).__name__,str(e),flush=True)
            try:
                await location_topics.apply(g,self)
            except Exception as e:
                print("LOCATION TOPICS FAILED:",type(e).__name__,str(e),flush=True)
            try:
                await clean_scene_posts.apply(g,self)
            except Exception as e:
                print("SCENE CLEANUP FAILED:",type(e).__name__,str(e),flush=True)
            print("ARCHITECT STAFF CONTROLS ONLINE",flush=True)
        except Exception as e:
            print("EDITOR INITIALIZATION FAILED:",type(e).__name__,str(e),flush=True)
            await self.close()
            raise

client=Architect()
async def run_with_cooldown():
    global client
    # Discord returned an HTML 429 at 02:36 UTC. Give it a full
    # quiet interval from the last request before login; no IP rotation.
    until=1797561990
    initial=max(0,until-time.time())
    if initial:
        print("ARCHITECT DISCORD COOLING DOWN",int(initial),"seconds; no Discord requests",flush=True)
        await asyncio.sleep(initial)
    delay=600
    while True:
        client=Architect()
        try:
            async with client:
                await client.start(os.environ["DISCORD_BOT_TOKEN"])
            return
        except discord.HTTPException as exc:
            if exc.status!=429:raise
            try:retry=float(exc.response.headers.get("Retry-After","0"))
            except (AttributeError,ValueError,TypeError):retry=0
            wait=max(delay,retry)
            print("ARCHITECT DISCORD 429; waiting",int(wait),"seconds before retry; no requests during cooldown",flush=True)
            await asyncio.sleep(wait)
            delay=min(delay*2,3600)
if __name__=="__main__":
    if os.getenv("NOCTAVIA_GUILD_ID")!=str(v2.TARGET):raise RuntimeError("Wrong guild")
    asyncio.run(run_with_cooldown())
