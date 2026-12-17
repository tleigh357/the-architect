"""Persistent Noctavia staff controls. Guild-scoped; no message observation."""
import asyncio
import os
import re
import discord
from discord import app_commands
import royal_registry as royal
import redesign_noctavia as v2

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
                await m.edit(embed=e,view=LoreView(),allowed_mentions=MENTIONS)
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

class Architect(discord.Client):
    def __init__(self):
        super().__init__(intents=discord.Intents.default(),allowed_mentions=MENTIONS)
        self.tree=app_commands.CommandTree(self)
        self.initialized=False
    async def setup_hook(self):
        self.add_view(RoyalView())
        self.add_view(LoreView())
        self.tree.add_command(app_commands.ContextMenu(name="Edit Noctavia lore",callback=open_lore),guild=TARGET)
        await self.tree.sync(guild=TARGET)
    async def on_ready(self):
        if self.initialized:return
        self.initialized=True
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
            print("ARCHITECT STAFF CONTROLS ONLINE",flush=True)
        except Exception as e:
            print("EDITOR INITIALIZATION FAILED:",type(e).__name__,str(e),flush=True)
            await self.close()
            raise

client=Architect()
if __name__=="__main__":
    if os.getenv("NOCTAVIA_GUILD_ID")!=str(v2.TARGET):raise RuntimeError("Wrong guild")
    client.run(os.environ["DISCORD_BOT_TOKEN"],log_handler=None)
