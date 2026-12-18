"""Pure policy for the isolated Erriad expansion. No network calls.

Only a server-owner-approved creation receipt can extend the registry.
Never infer ownership from a channel/role name or from a Discord permission.
"""
from dataclasses import dataclass, field
import hashlib
import hmac
import json

SOURCE = 1581471008999608504
DESTINATION = 1572730425644814546
VERSION = 1
# Explicit, live-audited human staff roles in Erriad only.
# The similarly named Modern role and Bots & Apps role are intentionally excluded.
ERRIAD_STAFF = {
    1575313148066398300: "𓂃 The Claw",
    1574266101708099665: "𓂃 The Rose",
    1573891218885054535: "𓂃 Storybug 𓆩♡𓆪",
}
def existing_staff_role(role_id, name, *, managed, administrator, manage_messages, moderate_members):
    return (role_id in ERRIAD_STAFF and ERRIAD_STAFF[role_id]==name and not managed and
            (administrator or (manage_messages and moderate_members)))
KINDS = frozenset({"category", "channel", "forum", "role", "thread", "message"})

class ProtectedResource(RuntimeError):
    pass

def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()

def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()

@dataclass
class Ownership:
    guild_id: int
    protected: frozenset
    owned: dict = field(default_factory=dict)
    complete: bool = False

    def __post_init__(self):
        if self.guild_id != DESTINATION:
            raise ProtectedResource("wrong guild")
        if set(self.owned) & set(self.protected):
            raise ProtectedResource("protected IDs cannot be owned")
        for rid, data in self.owned.items():
            if type(rid) is not int or rid <= 0 or data.get("kind") not in KINDS:
                raise ProtectedResource("invalid registry record")
            parent = data.get("parent")
            if parent is not None and parent not in self.owned:
                raise ProtectedResource("unowned parent")
            self._parent(data["kind"], parent)

    def _parent(self, kind, parent):
        if kind in ("category", "role"):
            if parent is not None: raise ProtectedResource("invalid parent")
        else:
            expected = {"channel": ("category",), "forum": ("category",),
                        "thread": ("forum","channel"), "message": ("thread","channel")}[kind]
            if parent is None or self.owned.get(parent, {}).get("kind") not in expected:
                raise ProtectedResource("destination parent is not an owned resource")

    def authorize(self, guild_id, action, *, rid=None, kind=None, parent=None):
        if guild_id != self.guild_id or guild_id != DESTINATION:
            raise ProtectedResource("cross-guild write")
        if action == "create":
            if kind not in KINDS: raise ProtectedResource("resource type not permitted")
            if rid is not None: raise ProtectedResource("creation cannot target an existing ID")
            self._parent(kind, parent)
            return
        if action == "edit":
            if not self.complete: raise ProtectedResource("import is not complete")
            if rid in self.protected or rid not in self.owned:
                raise ProtectedResource("not created by this expansion")
            actual = self.owned[rid]["kind"]
            if kind != actual: raise ProtectedResource("resource type mismatch")
            if parent is not None: self._parent(kind, parent)
            return
        raise ProtectedResource("deletion and all other write operations are forbidden")

    def record_created(self, guild_id, rid, kind, parent=None):
        self.authorize(guild_id, "create", kind=kind, parent=parent)
        if type(rid) is not int or rid <= 0 or rid in self.protected or rid in self.owned:
            raise ProtectedResource("creation receipt collides with existing ID")
        self.owned[rid] = {"kind": kind, "parent": parent}

    def signed(self, secret):
        data = {"version": VERSION, "guild": self.guild_id, "protected": sorted(self.protected),
                "owned": {str(k): v for k,v in self.owned.items()}, "complete": self.complete}
        return {"data": data, "mac": hmac.new(secret, canonical(data), hashlib.sha256).hexdigest()}

    @classmethod
    def from_signed(cls, wrapper, secret):
        if not isinstance(wrapper, dict) or set(wrapper) != {"data", "mac"}:
            raise ProtectedResource("missing registry")
        data = wrapper["data"]
        expected = hmac.new(secret, canonical(data), hashlib.sha256).hexdigest()
        if not isinstance(wrapper["mac"], str) or not hmac.compare_digest(expected, wrapper["mac"]):
            raise ProtectedResource("registry could not be authenticated")
        if data.get("version") != VERSION or type(data.get("complete")) is not bool:
            raise ProtectedResource("unsupported registry")
        return cls(data["guild"], frozenset(data["protected"]),
                   {int(k): v for k,v in data["owned"].items()}, data["complete"])

def verify_protected(before, after):
    """Every baseline ID must still have the same configuration.

    Discord can change raw positions on insertion. Compare stable relative
    order separately; callers must normalize only positional fields.
    """
    for section in ("channels", "roles"):
        for rid, old in before[section].items():
            if after[section].get(rid) != old:
                raise ProtectedResource(f"protected {section} changed: {rid}")
    for section, order in before["order"].items():
        original = set(order)
        if [x for x in after["order"].get(section, []) if x in original] != order:
            raise ProtectedResource(f"protected order changed: {section}")
