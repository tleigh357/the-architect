"""No Discord connection: exercise the live adapter's fail-closed call paths."""
import asyncio
import importlib
import os
import sys
import types
import unittest
from unittest.mock import AsyncMock,MagicMock,patch
import expansion_policy as P

# External APIs are deliberately simulated. A mock that sees a write on the
# wrong path fails the test. Do not install or authenticate a Discord client.
stub=MagicMock(name="discord")
stub.Permissions.none.return_value=types.SimpleNamespace(value=0)
modules={"discord":stub,"discord.app_commands":stub.app_commands,
    "erriad_expansion":MagicMock(),"library_forum":MagicMock(),
    "royal_registry":MagicMock(),"redesign_noctavia":MagicMock()}
with patch.dict(sys.modules,modules):
    W=importlib.import_module("erriad_writer")
    L=importlib.import_module("erriad_layout")
    R=importlib.import_module("erriad_resume")

class AdapterTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.g=types.SimpleNamespace(id=P.DESTINATION,owner_id=77)
        for name in ("create_category","create_text_channel","create_forum","create_role","fetch_roles"):
            setattr(self.g,name,AsyncMock())
        self.g.fetch_roles.return_value=[]
        self.base={"channels":{"10":{"name":"Protected Erriad"}},"roles":{"11":{"name":"Existing role"}},"order":{"channels":[10],"roles":[11]}}
        self.plan={"destination":P.DESTINATION,"source":P.SOURCE,"blockers":[],"baseline_digest":P.digest(self.base)}
        self.w=W.Writer(self.g,MagicMock(),self.base,self.plan)
        self.w.verify=AsyncMock()
        self.w.receipt=AsyncMock()
    def test_reference_and_submission_permissions_are_separate(self):
        roles={"Noctavia · Access":object(),"Noctavia · Staff":object()}
        for kind in ("forum","text"):
            readonly=W.resource_access({"type":kind,"policy":"reference"},roles)
            submit=W.resource_access({"type":kind,"policy":"member-post"},roles)
            self.assertTrue(readonly["Noctavia · Access"]["view_channel"])
            self.assertFalse(readonly["Noctavia · Access"]["send_messages"])
            self.assertFalse(readonly["Noctavia · Access"]["create_public_threads"])
            self.assertTrue(submit["Noctavia · Access"]["send_messages"])
            self.assertTrue(submit["Noctavia · Access"]["create_public_threads"])
            self.assertTrue(readonly["Noctavia · Staff"]["send_messages"])
            self.assertEqual(set(readonly),set(roles))
    def test_existing_scene_permissions_remain_specific(self):
        roles={"Noctavia · Access":object(),"Noctavia · Staff":object()}
        access={"Noctavia · Access":{"view_channel":True,"send_messages":False}}
        result=W.resource_access({"type":"text","access":access},roles)
        self.assertEqual(result["Noctavia · Access"],access["Noctavia · Access"])
        self.assertTrue(result["Noctavia · Staff"]["send_messages"])
    def test_staff_desk_denies_member_access(self):
        roles={"Noctavia · Access":object(),"Noctavia · Staff":object()}
        access=W.resource_access({"type":"text","policy":"staff"},roles)
        self.assertEqual(set(access),{"Noctavia · Staff"})
    async def test_category_order_only_sends_owned_ids(self):
        self.w.plan["categories"]=[{"name":"Royal Library"},{"name":"Administration"}]
        self.w.categories={"Royal Library":101,"Administration":100}
        self.w.r.record_created(P.DESTINATION,100,"category")
        self.w.r.record_created(P.DESTINATION,101,"category")
        self.w.r.complete=True
        old={"id":"10","type":4,"position":0}
        library={"id":"101","type":4,"position":1}
        admin={"id":"100","type":4,"position":2}
        http=types.SimpleNamespace(get_all_guild_channels=AsyncMock(side_effect=[[old,dict(admin,position=1),dict(library,position=2)],[old,library,admin]]),
                                    bulk_channel_update=AsyncMock())
        self.g._state=types.SimpleNamespace(http=http)
        await self.w.finalize_category_order()
        http.bulk_channel_update.assert_awaited_once_with(P.DESTINATION,[{"id":101,"position":1},{"id":100,"position":2}],reason=W.REASON)
    async def test_category_order_refuses_protected_ids(self):
        self.w.plan["categories"]=[{"name":"Royal Library"}]
        self.w.categories={"Royal Library":10}
        self.w.r.complete=True
        http=types.SimpleNamespace(get_all_guild_channels=AsyncMock(),bulk_channel_update=AsyncMock())
        self.g._state=types.SimpleNamespace(http=http)
        with self.assertRaises(P.ProtectedResource):await self.w.finalize_category_order()
        http.bulk_channel_update.assert_not_awaited()
    def test_erriad_layout_exact_structure_and_types(self):
        self.assertEqual([c[0] for c in L.LAYOUT],["Hidden Library","Field Guide","Nyscoria Crown","Kingdom RP"])
        self.assertEqual(sum(len(c[2]) for c in L.LAYOUT),29)
        self.assertEqual(sum(kind=="forum" for c in L.LAYOUT for _,kind in c[2]),26)
        self.assertEqual([key for c in L.LAYOUT for key,kind in c[2] if kind=="text"],["kingdom-overview","atlas-of-erriad","npc-encounters"])
    def test_insert_only_new_categories(self):
        raw=[{"id":str(n),"type":4,"position":i} for i,n in enumerate([10,11,90,91,100,101,102,103])]
        order,index=L.block_order(raw[:4],{90,91})
        plan={"existing_order":order,"insert_at":index,"noctavia_categories":[90,91],"categories":[{}, {}, {}, {}]}
        payload,desired=L.placement_payload(plan,[100,101,102,103],raw)
        self.assertEqual(desired,[10,11,100,101,102,103,90,91])
        self.assertEqual([x["id"] for x in payload],[100,101,102,103])
        with self.assertRaises(P.ProtectedResource):L.placement_payload(plan,[10,101,102,103],raw)
        with self.assertRaises(P.ProtectedResource):L.block_order(raw,{90,91})
    def test_field_guide_uses_fantasy_not_open_world_permissions(self):
        cat=L.source_for([{"name":"Fantasy | ɪɴʜᴀʙɪᴛᴀɴᴛꜱ","id":"1"},{"name":"Open World | LORE & INHABITANTS","id":"2"}],"inhabitants")
        self.assertEqual(cat["id"],"1")
    def test_category_source_can_use_signed_original_when_deleted(self):
        old={"name":"Fantasy ┆ ɪɴʜᴀʙɪᴛᴀɴᴛꜱ","id":"100"}
        source,origin=L.choose_source([], [old], "inhabitants")
        self.assertEqual(source,old)
        self.assertEqual(origin,"signed original snapshot")
    def test_missing_permissions_source_uses_erriad_not_open_world(self):
        lore={"name":"Fantasy ┆ ᴋɪɴɢᴅᴏᴍ ʟᴏʀᴇ & ɪɴꜰᴏʀᴍᴀᴛɪᴏɴ","id":"101"}
        source,origin=L.choose_source([lore], [], "kingdom rp")
        self.assertEqual(source,lore)
        self.assertIn("fallback Erriad lore access",origin)
    def test_resume_uses_only_signed_owned_channel_ids(self):
        r=self.w.r
        r.record_created(P.DESTINATION,100,"category")
        r.record_created(P.DESTINATION,101,"channel",100)
        r.record_created(P.DESTINATION,102,"role")
        plan={"categories":[{"name":"Noctavia","channels":[{"name":"scene","key":"scene","type":"text"}]}],
              "roles":[{"name":"Noctavia · Access"}]}
        snapshot={"channels":{"100":{"id":"100","type":4,"name":"Noctavia"},"101":{"id":"101","type":0,"name":"scene","parent_id":"100"}},
            "roles":{"102":{"name":"Noctavia · Access","permissions":0,"managed":False}}}
        data={"role_ids":{"Noctavia · Access":102},"channel_ids":{"scene":101}}
        self.assertEqual(R.owned_maps(snapshot,r,data,plan),({"Noctavia":100},{"Noctavia · Access":102},{"scene":101}))
        snapshot["channels"]["103"]={"id":"103","type":4,"name":"Noctavia"}
        with self.assertRaises(P.ProtectedResource):R.owned_maps(snapshot,r,data,plan)
        del snapshot["channels"]["103"]
        snapshot["channels"]["101"]["parent_id"]="10"
        with self.assertRaises(P.ProtectedResource):R.owned_maps(snapshot,r,data,plan)
    async def test_create_in_existing_category_refused(self):
        old=types.SimpleNamespace(id=10)
        with self.assertRaises(P.ProtectedResource):
            await self.w.channel(old,{"key":"x","name":"new","type":"text"})
        self.g.create_text_channel.assert_not_awaited()
    async def test_send_to_unowned_channel_refused(self):
        target=types.SimpleNamespace(id=10,send=AsyncMock())
        with self.assertRaises(P.ProtectedResource):await self.w.message(target,content="test")
        target.send.assert_not_awaited()
    async def test_forum_post_in_unowned_forum_refused(self):
        target=types.SimpleNamespace(id=10,create_thread=AsyncMock())
        with self.assertRaises(P.ProtectedResource):await self.w.post(target,"test",None)
        target.create_thread.assert_not_awaited()
    async def test_role_is_new_and_nonprivileged(self):
        role=types.SimpleNamespace(id=100,guild=self.g,permissions=types.SimpleNamespace(value=0))
        self.g.create_role.return_value=role
        self.assertEqual(await self.w.role({"name":"Noctavia · Access","color":0}),role)
        self.assertEqual(self.w.r.owned[100]["kind"],"role")
        self.assertEqual(self.g.create_role.call_args.kwargs["permissions"].value,0)
    async def test_role_name_collision_refused(self):
        self.g.fetch_roles.return_value=[types.SimpleNamespace(name="Noctavia · Access")]
        with self.assertRaises(P.ProtectedResource):await self.w.role({"name":"Noctavia · Access","color":0})
        self.g.create_role.assert_not_awaited()
    async def test_protected_id_in_creation_receipt_refused(self):
        with self.assertRaises(P.ProtectedResource):self.w.own(types.SimpleNamespace(id=10,guild=self.g),"category")
    async def test_import_requires_authorized_staff(self):
        W.A.may_import=AsyncMock(return_value=False)
        with self.assertRaises(P.ProtectedResource):await W.perform(self.g,MagicMock(),78,"wrong")
        W.A.may_import.assert_awaited_once_with(self.g,78)
        self.g.create_category.assert_not_awaited()
    async def test_authorized_moderator_still_requires_reviewed_digest(self):
        W.A.may_import=AsyncMock(return_value=True)
        W.A.preview=AsyncMock(return_value=(self.base,self.plan))
        with self.assertRaises(P.ProtectedResource):await W.perform(self.g,MagicMock(),78,"wrong")
        self.g.create_category.assert_not_awaited()
    async def test_moderator_must_match_preview(self):
        self.plan["moderators"]=[{"id":1573891218885054535,"name":"Storybug"}]
        with self.assertRaises(P.ProtectedResource):W.Writer(self.g,MagicMock(),self.base,self.plan,[])
        self.g.create_category.assert_not_awaited()
    async def test_mod_visibility_on_new_content_not_control(self):
        self.g.default_role=MagicMock()
        self.g.me=MagicMock()
        mod=MagicMock()
        mod.id=1573891218885054535
        mod.permissions.administrator=False
        self.plan["moderators"]=[{"id":mod.id,"name":"Storybug"}]
        w=W.Writer(self.g,MagicMock(),self.base,self.plan,[mod])
        self.assertIn(mod,w.perms())
        self.assertNotIn(mod,w.perms(moderators=False))
        self.g.create_role.assert_not_awaited()
    async def test_no_source_writer(self):
        self.g.id=P.SOURCE
        with self.assertRaises(P.ProtectedResource):W.Writer(self.g,MagicMock(),self.base,self.plan)
    async def test_registry_partial_or_tamper_fails_closed(self):
        self.w.r.record_created(P.DESTINATION,100,"category")
        self.w.r.record_created(P.DESTINATION,101,"channel",100)
        with patch.dict(os.environ,{"DISCORD_BOT_TOKEN":"test-only-not-a-real-token"}):
            pending=W.pack(self.w.r,self.base,101,{},{},"digest")
            with self.assertRaises(P.ProtectedResource):W.unpack(pending)
            self.w.r.complete=True
            packed=W.pack(self.w.r,self.base,101,{},{},"digest")
            r,data=W.unpack(packed)
            self.assertEqual(data["control"],101)
            self.assertTrue(r.complete)
            changed=packed.replace(b'"control":101',b'"control":102')
            with self.assertRaises(P.ProtectedResource):W.unpack(changed)

if __name__=="__main__":unittest.main()


