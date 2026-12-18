import unittest
from expansion_policy import *

class GuardTests(unittest.TestCase):
    def setUp(self):
        self.r=Ownership(DESTINATION,frozenset({10,11,12,13}))
    def test_wrong_guild(self):
        for guild in (SOURCE,123):
            with self.assertRaises(ProtectedResource): self.r.authorize(guild,"create",kind="category")
    def test_no_existing_parent(self):
        for kind in ("channel","forum","thread","message"):
            with self.assertRaises(ProtectedResource): self.r.authorize(DESTINATION,"create",kind=kind,parent=10)
    def test_creation_and_edits(self):
        self.r.record_created(DESTINATION,100,"category")
        self.r.record_created(DESTINATION,101,"channel",100)
        self.r.record_created(DESTINATION,102,"message",101)
        with self.assertRaises(ProtectedResource): self.r.authorize(DESTINATION,"edit",rid=101,kind="channel")
        self.r.complete=True
        self.r.authorize(DESTINATION,"edit",rid=101,kind="channel",parent=100)
        self.r.authorize(DESTINATION,"edit",rid=102,kind="message")
        for rid in (10,11,999):
            with self.assertRaises(ProtectedResource): self.r.authorize(DESTINATION,"edit",rid=rid,kind="channel")
        with self.assertRaises(ProtectedResource): self.r.authorize(DESTINATION,"edit",rid=101,kind="channel",parent=10)
    def test_no_delete(self):
        self.r.record_created(DESTINATION,100,"category")
        self.r.complete=True
        for rid in (10,100): 
            with self.assertRaises(ProtectedResource): self.r.authorize(DESTINATION,"delete",rid=rid)
    def test_cannot_claim_id(self):
        with self.assertRaises(ProtectedResource): self.r.record_created(DESTINATION,10,"category")
        self.r.record_created(DESTINATION,100,"category")
        with self.assertRaises(ProtectedResource): self.r.record_created(DESTINATION,100,"category")
    def test_registry_authenticity(self):
        self.r.record_created(DESTINATION,100,"category")
        data=self.r.signed(b"key")
        recovered=Ownership.from_signed(data,b"key")
        self.assertEqual(recovered.owned,self.r.owned)
        data["data"]["complete"]=True
        with self.assertRaises(ProtectedResource): Ownership.from_signed(data,b"key")
        with self.assertRaises(ProtectedResource): Ownership.from_signed({},b"key")
    def test_protected_order_and_configuration(self):
        b={"channels":{"10":{"name":"Erriad"},"11":{"name":"Modern"}},"roles":{"12":{"permissions":4}},"order":{"category":[10,11],"roles":[12]}}
        a={"channels":dict(b["channels"],**{"100":{"name":"Noctavia"}}),"roles":dict(b["roles"]),"order":{"category":[10,11,100],"roles":[12]}}
        verify_protected(b,a)
        a["order"]["category"]=[11,10,100]
        with self.assertRaises(ProtectedResource):verify_protected(b,a)
        a["order"]["category"]=[10,11,100]
        a["channels"]["10"]={"name":"Changed"}
        with self.assertRaises(ProtectedResource):verify_protected(b,a)
    def test_moderator_roles_explicit(self):
        for rid,name in ERRIAD_STAFF.items():
            self.assertTrue(existing_staff_role(rid,name,managed=False,administrator=False,manage_messages=True,moderate_members=True))
            self.assertFalse(existing_staff_role(rid,name,managed=True,administrator=True,manage_messages=True,moderate_members=True))
            self.assertFalse(existing_staff_role(rid,"Renamed",managed=False,administrator=True,manage_messages=True,moderate_members=True))
            self.assertFalse(existing_staff_role(rid,name,managed=False,administrator=False,manage_messages=False,moderate_members=False))
        for rid,name in [(1572769264178302986,"Bots & Apps"),(1573027213496819873,"Modern"),(1,"𓂃 The Rose")]:
            self.assertFalse(existing_staff_role(rid,name,managed=False,administrator=True,manage_messages=True,moderate_members=True))
    def test_forged_owned_protected(self):
        with self.assertRaises(ProtectedResource): Ownership(DESTINATION,frozenset({10}),{10:{"kind":"category","parent":None}},True)
if __name__=="__main__": unittest.main()
