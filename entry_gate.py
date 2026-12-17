"""Noctavia's styled rules and opt-in entry gate. Guild scoped, no message monitoring."""
import hashlib
import discord
import redesign_noctavia as v2

ROLE="Rules Accepted"
RULES="rules-and-consent"
WELCOME="welcome"
DIV="────────── ❦ ──────────"
REASON="Noctavia owner-approved rules acceptance gate"
MARK="NOCTAVIA  •  In Tenebris, Aeternitas  |  "+v2.MARK+" / "
MENTIONS=discord.AllowedMentions.none()

RULES_BODY="""*Enter with courtesy. Write with conviction. Honor the hands that weave this world beside you.*

## Ⅰ ── ᴛʜᴇ ᴄᴏɴᴅᴜᴄᴛ ᴏꜰ ᴡʀɪᴛᴇʀꜱ
Treat every writer with respect. Harassment, discrimination, and unsolicited explicit material are prohibited. Respect personal boundaries, and take sensitive concerns to staff privately.

## Ⅱ ── ᴛʜᴇ ꜱᴏᴠᴇʀᴇɪɢɴᴛʏ ᴏꜰ ᴄʜᴀʀᴀᴄᴛᴇʀꜱ
Another writer's character is not yours to command. Do not determine their injuries, relationships, arrest, exile, death, or other consequential outcomes without consent. Betrothals, feeding, supernatural effects, and major story developments require agreement from affected writers.

## Ⅲ ── ᴛʜᴇ ᴠᴇɪʟ ʙᴇᴛᴡᴇᴇɴ ꜰɪᴄᴛɪᴏɴ & ʀᴇᴀʟɪᴛʏ
In-character law is not an out-of-character obligation. A character's knowledge is not the writer's knowledge; private secrets are not automatically known in roleplay. No story or title overrides a writer's boundaries.

## Ⅳ ── ᴛʜᴇ ɪɴᴛᴇɢʀɪᴛʏ ᴏꜰ ᴄᴀɴᴏɴ
Exceptional artifacts, resurrection, major political events, and changes to canon require staff approval. Crossovers affecting Erriad require agreement from both worldbuilders. Proposed lore is not established merely because it has appeared in a scene.

## Ⅴ ── ᴛʜᴇ ᴘʀɪᴠᴀᴄʏ ᴏꜰ ᴏᴜʀ ᴄᴏᴍᴍᴜɴɪᴛʏ
Age-restricted channels are for adults only. Keep public channels non-explicit and follow Discord's rules. Report concerns privately to staff rather than exposing sensitive details in public. Final community rules and age policy must be approved before the server opens.

## Ⅵ ── ᴛʜᴇ ᴄᴏᴠᴇɴᴀɴᴛ ᴏꜰ ᴇɴᴛʀʏ
By selecting **I Agree · Enter Noctavia**, you acknowledge these rules and agree to abide by them. Acceptance grants access to the public community; character-specific and age-restricted areas remain subject to separate approval. Staff may address violations under the community's moderation policy.

*Our stories may be dark. Our treatment of one another need not be.*"""

WELCOME_BODY="""*Where devotion is demanded, desire concealed, and eternity is a very long time to keep a secret.*

Beyond these gates lies an ancient kingdom of hallowed cathedrals, enduring bloodlines, and whispered intrigues. Noctavia is an independent gothic fantasy kingdom intended to share the universe of Erriad, subject to the agreement of its worldbuilders.

## Ⅰ ── ᴀᴄᴄᴇᴘᴛ ᴛʜᴇ ᴄᴏᴠᴇɴᴀɴᴛ
Read the rules and select **I Agree · Enter Noctavia** to unlock the public community.

## Ⅱ ── ᴅɪꜱᴄᴏᴠᴇʀ ᴛʜᴇ ᴋɪɴɢᴅᴏᴍ
Explore the Royal Library: its history, faith, customs, laws, and magical principles. Visit the bot guide to learn about the tools that preserve our stories.

## Ⅲ ── ᴡᴇᴀᴠᴇ ʏᴏᴜʀ ꜱᴛᴏʀʏ
Submit a character application in the Writers' Parlour. Staff will grant appropriate in-character access following approval. Hidden places and private knowledge are not automatically known to your character.

*The gates await. The rest is yours to write.*"""

def page_embed(src,body,title,color):
    e=discord.Embed(title="♛  "+v2.gothic(title),description=DIV+"\n\n"+body+"\n\n"+DIV,color=color)
    e.set_footer(text=MARK+src)
    return e

def same(a,b):
    return {x.id:v.pair() for x,v in a.items()}=={x.id:v.pair() for x,v in b.items()}

def role_safe(r,g):
    return not r.managed and r.permissions.value==0 and not r.mentionable and r<g.me.top_role

def find_role(g):
    matches=[r for r in g.roles if r.name==ROLE]
    if len(matches)!=1 or not role_safe(matches[0],g):raise RuntimeError("Rules Accepted role missing, unsafe, or above bot")
    return matches[0]

def is_rules(m,client):
    return bool(m.guild and m.guild.id==v2.TARGET and m.author.id==client.user.id and isinstance(m.channel,discord.TextChannel) and m.channel.name in (RULES,"✧・"+RULES) and len(m.embeds)==1 and (m.embeds[0].footer.text or "")==MARK+RULES)

async def accept(i,client):
    await i.response.defer(ephemeral=True)
    async def response(s):await i.followup.send(s,ephemeral=True,allowed_mentions=MENTIONS)
    try:
        if i.guild_id!=v2.TARGET or not i.message or not is_rules(i.message,client):return await response("Use the official rules page in Noctavia.")
        g=i.guild
        r=find_role(g)
        member=await g.fetch_member(i.user.id)
        if member.bot:return await response("This gate is for human writers.")
        if member.pending:return await response("Complete Discord's membership screening first, then return here to accept Noctavia's rules.")
        if r in member.roles:return await response("You have already accepted the rules. Welcome to Noctavia.")
        m=await i.channel.fetch_message(i.message.id)
        if not is_rules(m,client) or m.embeds[0].to_dict()!=i.message.embeds[0].to_dict():
            return await response("The rules changed. Read the current page and accept again.")
        digest=hashlib.sha256((m.embeds[0].description or "").encode()).hexdigest()[:12]
        await member.add_roles(r,reason="Explicit Noctavia rules acceptance "+digest)
        verified=await g.fetch_member(member.id)
        if r not in verified.roles:return await response("Your access role could not be verified. Please contact staff.")
        print("RULES ACCEPTED",member.id,"rules",digest,"message",m.id,flush=True)
        await response("Welcome to Noctavia. The public community is now open to you. Character and restricted areas require separate approval.")
    except (discord.HTTPException,RuntimeError) as e:
        print("ACCEPTANCE ERROR",type(e).__name__,flush=True)
        await response("Access could not be granted safely. Please contact staff.")

async def find_page(g,client,src):
    cats=[c for c in g.categories if c.name==v2.category_style(v2.CATS[0][0])]
    if len(cats)!=1:raise RuntimeError("The Gates category not unique")
    cat=cats[0]
    matches=[c for c in cat.channels if isinstance(c,discord.TextChannel) and c.name in (src,"✧・"+src)]
    if len(matches)!=1:raise RuntimeError("Entry channel not unique: "+src)
    ch=matches[0]
    found=[]
    async for m in ch.history(limit=None):
        if m.author.id!=client.user.id:continue
        if len(m.embeds)==1 and (m.embeds[0].footer.text or "")==MARK+src:found.append(m)
        elif not m.embeds and ("Noctavia setup • "+src+" •") in m.content:
            body=v2.DATA["lore"][src]
            digest=hashlib.sha256(body.encode()).hexdigest()[:12]
            if m.content==f"{body}\n\n-# Noctavia setup • {src} • 1/1 • {digest}":found.append(m)
    if len(found)!=1:raise RuntimeError("Cannot identify unique existing page: "+src)
    return ch,found[0]

async def polish(g,client,rules_view,lore_view):
    pages={}
    for src,body,title,color,view in [(RULES,RULES_BODY,"The Covenant of Entry",0x722638,rules_view),(WELCOME,WELCOME_BODY,"The Gates of Noctavia",0xC7A66C,lore_view)]:
        ch,m=await find_page(g,client,src)
        target=page_embed(src,body,title,color)
        old=v2.embed(src,v2.DATA["lore"][src],color)
        # Preserve staff-edited content. Only replace the exact original installer prose.
        pristine=not m.embeds or ((m.embeds[0].description or "")==old.description and (m.embeds[0].title or "")==old.title)
        if pristine:
            await m.edit(content=None,embed=target,view=view,allowed_mentions=MENTIONS)
        else:
            await m.edit(view=view,allowed_mentions=MENTIONS)
        check=await ch.fetch_message(m.id)
        if len(check.embeds)!=1 or (check.embeds[0].footer.text or "")!=MARK+src:raise RuntimeError("Entry page verification failed")
        if src==RULES and not any(getattr(c,"custom_id",None)=="noctavia:rules:accept:v1" for row in check.components for c in row.children):raise RuntimeError("Acceptance button missing")
        pages[src]=ch
        print("ENTRY PAGE READY",src,ch.id,m.id,"polished",pristine,flush=True)
    return pages

async def configure(g,client,rules_view,lore_view):
    if g.id!=v2.TARGET or not g.me.guild_permissions.administrator:raise RuntimeError("Wrong guild or missing admin")
    # Install the entry page and verify the button before restricting public access.
    roles=[r for r in g.roles if r.name==ROLE]
    if not roles:
        r=await g.create_role(name=ROLE,permissions=discord.Permissions.none(),colour=discord.Colour(0x87938A),hoist=False,mentionable=False,reason=REASON)
        print("ENTRY ROLE CREATED",r.id,flush=True)
    elif len(roles)==1:r=roles[0]
    else:raise RuntimeError("Ambiguous acceptance role")
    if not role_safe(r,g):raise RuntimeError("Acceptance role cannot safely be granted")
    pages=await polish(g,client,rules_view,lore_view)
    entry={c.id for c in pages.values()}
    gatecat=pages[RULES].category_id
    channels=await g.fetch_channels()
    for ch in channels:
        if ch.id in entry:
            if not ch.permissions_for(g.default_role).view_channel:raise RuntimeError("Rules or welcome not visible to newcomers")
            if ch.permissions_for(g.default_role).send_messages:raise RuntimeError("Entry page is unexpectedly writable")
    # Only gate channels currently visible to @everyone. Never grant access to an
    # existing restricted channel, or alter existing staff/faction overwrites.
    # Children are gated before categories to avoid accidental sync widening.
    planned=[c for c in channels if c.id not in entry and c.id!=gatecat and c.permissions_for(g.default_role).view_channel]
    planned.sort(key=lambda c:isinstance(c,discord.CategoryChannel))
    changed=0
    for ch in planned:
        everyone=ch.overwrites_for(g.default_role)
        accepted=ch.overwrites_for(r)
        if not accepted.is_empty() and accepted.view_channel is not True:raise RuntimeError("Unexpected acceptance role overwrite: "+ch.name)
        # Copy prior public rights for this new role, then deny visibility to everyone.
        grant=discord.PermissionOverwrite.from_pair(*everyone.pair())
        grant.view_channel=True
        await ch.set_permissions(r,overwrite=grant,reason=REASON)
        everyone.view_channel=False
        await ch.set_permissions(g.default_role,overwrite=everyone,reason=REASON)
        changed+=1
    current=await g.fetch_channels()
    leaked=[c.name for c in current if not isinstance(c,discord.CategoryChannel) and c.id not in entry and c.permissions_for(g.default_role).view_channel]
    entry_missing=[c.name for c in current if c.id in entry and not c.permissions_for(g.default_role).view_channel]
    if leaked or entry_missing:raise RuntimeError("Entry verification failed; public leak "+str(leaked)+" inaccessible entry "+str(entry_missing))
    available=[c for c in current if not isinstance(c,discord.CategoryChannel) and c.id not in entry and c.permissions_for(r).view_channel]
    unexpected=[c.name for c in available if c.overwrites_for(r).view_channel is not True]
    if unexpected:raise RuntimeError("Unexpected role visibility "+str(unexpected))
    print("ENTRY GATE VERIFIED | public channels hidden:",changed,"| accepted-role channels:",len(available),"| entry channels:",len(entry),"| role:",r.id,flush=True)
    # Role allows combine in Discord. Do not give new members faction/character
    # roles before acceptance. Existing staff and preassigned roles are not revoked.
    print("ENTRY POLICY: existing staff and character role permissions retained; assign new character roles only after rules acceptance.",flush=True)
