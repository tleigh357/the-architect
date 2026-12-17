"""One-time in-world descriptions for active RP channel topics and scene guides."""
import discord
import redesign_noctavia as v2
import scene_channels

REASON="Owner-requested in-world location descriptions"
MENTIONS=discord.AllowedMentions.none()
# Descriptive texture follows established geography, house spheres and daily life.
# No new place names, exact borders, house holdings or supernatural mechanics.
LOCATIONS={
3:{
"the-capital":"The crown's city of pale stone, fortified towers and bustling guild streets. By day, market stalls and workshops fill its thoroughfares; after the Lucernarium, lanterns illuminate the avenues leading toward the noble courts.",
"capital-streets":"Winding streets of worn cobblestone run between timber-fronted shops, guildhalls and lofty stone houses. The bells of Helion mingle with market cries by day; evening lanterns cast long reflections across rain-dark paving.",
"inn-and-tavern":"A warm refuge from the cobbled streets, with heavy timber beams, flagstone floors and the comforting smell of freshly baked rye. Merchants, travelers and locals gather over dark wine and the crackling hearth."
},
4:{
"forest-of-ostrahn":"Ancient oaks, firs and sprawling yews crowd beneath a vast, interwoven canopy. Pale shafts of daylight reach the moss below; old shrines, woodland paths and secluded clearings offer shelter to pilgrims and wary travelers.",
"vauclaire-basin":"Fertile valleys and sunlit terraces ripple with fields of barley, wheat, orchard trees and vineyards. Stone farmsteads and ancestral estates overlook the land, while harvest roads carry produce toward the market towns.",
"lake-orsanne":"Cold, clear waters mirror the mountains and stars. Limestone shores, misty coves and quiet chapels invite solitude and pilgrimage, while fishing boats and travelers move between the settlements along the water's edge.",
"dravennic-range":"Jagged granite peaks, slate slopes and narrow highland valleys rise above the mist. Fortified mountain keeps, secluded cloisters and mining settlements endure the sharp winds and the long winters of the high country.",
"coast-of-merault":"Salt winds sweep the rugged cliffs and sheltered harbors. Along the quays, fishing boats, merchant vessels and warehouses face the shifting sea; beyond them lie tidal flats, rocky headlands and coastal sanctuaries.",
"the-borderlands":"Remote farms, forest margins and rocky passes give way to the uncertain country beyond Noctavia's settled lands. Watchfires and fortified outposts mark a landscape of travelers, wardens and wary frontier communities."
},
5:{
"throne-room":"A lofty royal audience chamber of ancient masonry, ceremonial banners and polished stone. Before the Sacred Crown, petitioners, envoys and courtiers observe the customs of precedence and the solemn dignity of royal judgment.",
"royal-ballroom":"Tall mullioned windows, sweeping galleries and candlelit chandeliers frame the court's dances and assemblies. Beneath the music and velvet finery, every formal introduction may carry a private purpose.",
"council-chamber":"Behind the court's public splendor lies a secluded chamber of oaken tables, sealed correspondence and carefully guarded counsel. Here the royal household deliberates over governance, succession and the welfare of the realm.",
"diplomatic-chambers":"Quiet reception chambers furnished for visiting envoys and the Crown's representatives. Polished tables, gleaming silver and sealed documents lend formality to negotiations conducted with courtesy and measured restraint.",
"private-residences":"Beyond the palace's public halls, shuttered galleries, secluded chambers and orderly household rooms offer respite from ceremony. The inner life of the royal family belongs here, away from the eyes of the court."
},
6:{
"cathedral-and-temples":"Vaulted sanctuaries, stained glass, carved altars and stone cloisters honor the Eight Old Gods. Parish bells mark the day's offices, while worshippers, scholars and clergy gather in the quiet grandeur of the High Sanctum.",
"clerical-council":"A solemn collegiate chamber of tall bookshelves, parchment and austere stone, where the clergy weigh doctrine, pastoral obligations and matters of canon law beneath the authority of the High Sanctum.",
"the-inquisition":"Secluded offices of the Sanctum Curia hold sealed depositions, legal registers and carefully kept evidence. Its inquisitors examine matters of sacrilege and unlawful magic through formal inquiry, not arbitrary judgment."
},
7:{
"guard-barracks":"An orderly quarters complex of stone halls, weapon racks, training space and simple bunks. The routine of watches, drills, meals and shared duties sustains the soldiers charged with protecting the realm.",
"military-council":"A reserved chamber of maps, sealed dispatches and sober deliberation, where officers of the High Marshalcy coordinate the defense of roads, garrisons, borders and royal domains."
},
8:{
"noble-parlour":"A private gathering room of fine upholstery, intimate conversation and discreet hospitality. Noble guests exchange news and courtesies beneath the polished veneer of aristocratic etiquette.",
"noble-assembly":"A formal hall of ancient heraldry and long deliberations, where the peers of Noctavia gather to debate their estates, petitions and obligations to the Sacred Crown.",
"house-dauvren":"The ancestral household of D’Auvren, known for its intelligence and foreign affairs. Courteous receptions and guarded correspondence reflect a lineage whose influence lies in diplomacy, observation and discretion.",
"house-vardonne":"The ancestral household of Vardonne, devoted to religion and sacred tradition. Private prayer, theological scholarship and solemn hospitality reflect its enduring connection to the High Sanctum.",
"house-draust":"The ancestral household of Draust, whose standing rests upon martial duty and defense. Its traditions emphasize discipline, readiness and the protection of the communities entrusted to its care.",
"house-bellecour":"The ancestral household of Bellecour, associated with commerce and cultural patronage. Refined gatherings, cultivated tastes and the negotiation of fortunate alliances characterize its public life.",
"house-mornavec":"The ancestral household of Mornavec, associated with scholarship and the preservation of records. Learned discussion, careful correspondence and devotion to inherited knowledge shape its traditions.",
"house-ordelain":"The ancestral household of Ordelain, associated with medicine, diplomacy and ceremony. Its courtesy and traditions of care reflect a reputation for measured judgment and gracious service."
},
9:{
"velvet-parlour":"A secluded place of low voices, soft music and discreet company. Away from public assemblies, guests exchange confidences, invitations and carefully chosen words.",
"velvet-salons":"Intimate private assemblies where music, literature, conversation and concealed allegiances meet. Candlelight and quiet chamber music shelter encounters whose significance may never reach the public court.",
"the-whisper-market":"Unofficial exchanges take place far from the scrutiny of ordinary guild stalls and public courts. Discreet merchants and intermediaries trade rumors, services and hidden wares; reputations travel faster than coin.",
"sanguine-houses":"Secluded establishments associated with private vampiric society and its closely guarded customs. The precise nature of feeding and lineage remains subject to shared canon; all scenes require consent and appropriate access."
}}
async def apply(g,client):
    if g.id!=v2.TARGET or not g.me.guild_permissions.administrator:raise RuntimeError("wrong guild or insufficient access")
    channels=await g.fetch_channels()
    cats={c.id:c.name for c in channels if isinstance(c,discord.CategoryChannel)}
    targets=[]
    for c in channels:
        if not isinstance(c,discord.TextChannel):continue
        name=scene_channels.canonical(c.name)
        for index,descs in LOCATIONS.items():
            if name in descs and cats.get(c.category_id)==v2.category_style(v2.CATS[index][0]):
                targets.append((c,name,descs[name]))
    expected=sum(map(len,LOCATIONS.values()))
    if len(targets)!=expected:raise RuntimeError("expected "+str(expected)+" location targets, got "+str(len(targets)))
    # Run once while migration-owned topics are still present. Later staff edits
    # to the topics are not automatically reverted by future deployments.
    if not any(scene_channels.MARK in (c.topic or "") for c,_,_ in targets):
        print("LOCATION TOPICS VERIFIED initial migration already completed",len(targets),flush=True)
        return
    updated=guides=0;failed=[]
    # Process existing text channels first, leaving migration-owned markers
    # available to retry if any of the non-scene updates fail.
    targets.sort(key=lambda t:any(t[1] in row for row in scene_channels.PLAN.values()))
    for c,name,description in targets:
        is_scene=any(name in row for row in scene_channels.PLAN.values())
        if is_scene and failed and not any(x in row for row in scene_channels.PLAN.values() for x in failed):
            print("LOCATION TOPICS DEFERRED scene channels until non-scene updates succeed",flush=True)
            break
        try:
            before=(c.category_id,scene_channels.acl(c),c.nsfw,c.name)
            if is_scene:
                found=False
                async for m in c.history(limit=None):
                    if m.author.id!=client.user.id or len(m.embeds)!=1 or m.embeds[0].footer.text!=scene_channels.MARK+" / guide":continue
                    found=True
                    e=discord.Embed.from_dict(m.embeds[0].to_dict())
                    old=next(row[name] for row in scene_channels.PLAN.values() if name in row)
                    if (e.description or "").startswith(old+"\n\n"):
                        e.description=description+e.description[len(old):]
                        await m.edit(embed=e,allowed_mentions=MENTIONS)
                        fresh=await c.fetch_message(m.id)
                        if fresh.embeds[0].description!=e.description or fresh.pinned!=m.pinned:raise RuntimeError("guide readback differs")
                        guides+=1
                    elif not (e.description or "").startswith(description+"\n\n"):
                        raise RuntimeError("unexpected guide description; staff review needed")
                    break
                if not found:raise RuntimeError("scene guide missing")
            if c.topic!=description:
                await c.edit(topic=description,reason=REASON)
                updated+=1
            check=await client.fetch_channel(c.id)
            if check.topic!=description or (check.category_id,scene_channels.acl(check),check.nsfw,check.name)!=before:raise RuntimeError("topic or permissions readback differs")
            print("LOCATION TOPIC VERIFIED",name,c.id,flush=True)
        except (discord.HTTPException,RuntimeError) as e:
            failed.append(name)
            print("LOCATION TOPIC FAILED",name,type(e).__name__,str(e),flush=True)
    print("LOCATION TOPICS COMPLETE","targets",expected,"topics updated",updated,"guides updated",guides,"failed",failed,flush=True)
