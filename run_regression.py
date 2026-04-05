"""
Regression matrix — 5 tests.
Each test is fully self-contained: writes source + artifacts, runs pipeline,
audits the result, and reports PASS / PARTIAL / FAIL + first concrete blocker.
"""
import ast
import json
import logging
import os
import sys
import io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

logging.basicConfig(level=logging.WARNING,
                    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")

BASE = os.path.dirname(os.path.abspath(__file__))
ARTIFACTS = ["schemas", "contract_data", "tests", "openapi.json"]
CHANGED_FILE = "app/models/user.py"

TARGET_FILES = {
    "schema":   "app/schemas/user_schema.py",
    "contract": "app/contracts/user_contract.py",
    "tests":    "tests/test_user.py",
    "openapi":  "openapi.json",
}

# ── helpers ────────────────────────────────────────────────────────────────

def abs_path(rel):
    return os.path.join(BASE, *rel.split("/"))

def write(rel, content):
    p = abs_path(rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "w", encoding="utf-8").write(content)

def read(rel):
    p = abs_path(rel)
    return open(p, encoding="utf-8").read() if os.path.exists(p) else None

def syntax_ok(rel):
    src = read(rel)
    if src is None:
        return False, "MISSING"
    try:
        ast.parse(src)
        return True, "OK"
    except SyntaxError as e:
        return False, str(e)

def json_ok(rel):
    src = read(rel)
    if src is None:
        return False, "MISSING", None
    try:
        obj = json.loads(src)
        return True, "OK", obj
    except Exception as e:
        return False, str(e), None

def reset_stubs(schema_cls="UserSchema", contract_cls="UserContract"):
    write(TARGET_FILES["schema"],   f"class {schema_cls}:\n    pass\n")
    write(TARGET_FILES["contract"], f"class {contract_cls}:\n    pass\n")
    write(TARGET_FILES["tests"],
          "import unittest\n\nclass TestUser(unittest.TestCase):\n"
          "    def test_placeholder(self):\n        assert True\n")
    write(TARGET_FILES["openapi"], "{}\n")

def populate_artifacts_baseline():
    """Write fully-populated artifacts for name/email/is_active."""
    write(TARGET_FILES["schema"],
          "from pydantic import BaseModel\n\n"
          "class UserSchema(BaseModel):\n"
          "    name: str\n"
          "    email: str\n"
          "    is_active: bool = True\n")
    write(TARGET_FILES["contract"],
          "class UserContract:\n"
          "    name: str\n"
          "    email: str\n"
          "    is_active: bool = True\n")
    write(TARGET_FILES["tests"],
          "import unittest\n\n"
          "class TestUser(unittest.TestCase):\n"
          "    def test_user_creation(self):\n"
          "        user = User(name='Alice', email='alice@example.com')\n"
          "        self.assertEqual(user.name, 'Alice')\n"
          "        self.assertEqual(user.email, 'alice@example.com')\n"
          "        self.assertTrue(user.is_active)\n")
    write(TARGET_FILES["openapi"], json.dumps({
        "openapi": "3.0.0",
        "info": {"title": "User API", "version": "1.0.0"},
        "paths": {},
        "components": {"schemas": {"User": {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "email": {"type": "string"},
                "is_active": {"type": "boolean", "default": True},
            },
            "required": ["name", "email"],
        }}}
    }, indent=2))

def run_pipeline():
    from state.orchestrator import Orchestrator
    orch = Orchestrator(project_root=BASE)
    return orch.execute_pipeline(CHANGED_FILE, ARTIFACTS, dry_run=False)

def banner(n, title):
    print(f"\n{'='*70}")
    print(f"  TEST {n}: {title}")
    print(f"{'='*70}")

def verdict(label, blocker=None, files=None, corruption=None):
    print(f"\n  VERDICT  : {label}")
    if blocker:
        print(f"  BLOCKER  : {blocker}")
    if files:
        print(f"  AFFECTED : {', '.join(files)}")
    if corruption is not None:
        print(f"  CORRUPTION: {corruption}")

def show_file(rel, label=None):
    content = read(rel)
    tag = label or rel
    if content is None:
        print(f"\n  [{tag}] — NOT FOUND")
        return
    print(f"\n  [{tag}]")
    for line in content.splitlines():
        print(f"    {line}")


# ══════════════════════════════════════════════════════════════════════════
# TEST 1 — Field addition (sanity re-run)
# ══════════════════════════════════════════════════════════════════════════
banner(1, "Field addition — name / email / is_active from stubs")

write(CHANGED_FILE,
      "class User:\n    name: str\n    email: str\n    is_active: bool = True\n")
reset_stubs()

result = run_pipeline()
patches = result.get("patches", [])
apply = result.get("apply_result", {})

print(f"\n  patches generated : {len(patches)}")
print(f"  applied           : {apply.get('applied')}")
print(f"  skipped           : {apply.get('skipped')}")

blockers = []
for key in ("schema", "contract", "tests"):
    ok, msg = syntax_ok(TARGET_FILES[key])
    if not ok:
        blockers.append(f"{TARGET_FILES[key]}: {msg}")
ok_json, msg_json, obj_json = json_ok(TARGET_FILES["openapi"])
if not ok_json:
    blockers.append(f"openapi.json: {msg_json}")

corruption = "NO"
for key in ("schema", "contract", "tests"):
    c = read(TARGET_FILES[key])
    if c and ("```" in c or "TODO" in c):
        corruption = f"YES — fences/TODO in {TARGET_FILES[key]}"
if obj_json and "openapi" not in obj_json:
    corruption = "YES — openapi.json missing 'openapi' key"

# Check fields present
missing_in = []
for field in ("name", "email", "is_active"):
    for key in ("schema", "contract"):
        c = read(TARGET_FILES[key]) or ""
        if field not in c:
            missing_in.append(f"{field} missing from {TARGET_FILES[key]}")
if obj_json:
    props = (obj_json.get("components", {}).get("schemas", {})
                     .get("User", {}).get("properties", {}))
    for field in ("name", "email", "is_active"):
        if field not in props:
            missing_in.append(f"{field} missing from openapi.json properties")
blockers.extend(missing_in)

label = "PASS" if not blockers else ("PARTIAL" if ok_json else "FAIL")
verdict(label,
        blocker=blockers[0] if blockers else None,
        files=apply.get("applied"),
        corruption=corruption)

for key in ("schema", "contract", "tests", "openapi"):
    show_file(TARGET_FILES[key], key)


# ══════════════════════════════════════════════════════════════════════════
# TEST 2 — Field rename: email → primary_email
# ══════════════════════════════════════════════════════════════════════════
banner(2, "Field rename -- email -> primary_email")

# Source changes: email renamed to primary_email
write(CHANGED_FILE,
      "class User:\n    name: str\n    primary_email: str\n    is_active: bool = True\n")
# Artifacts are populated with the old 'email' field
populate_artifacts_baseline()

print("\n  Pre-state: artifacts have 'email' (old name)")
print("  Source  : 'primary_email' (new name)")

result = run_pipeline()
patches = result.get("patches", [])
apply = result.get("apply_result", {})

print(f"\n  patches generated : {len(patches)}")
print(f"  applied           : {apply.get('applied')}")
print(f"  skipped           : {apply.get('skipped')}")

blockers = []
for key in ("schema", "contract", "tests"):
    ok, msg = syntax_ok(TARGET_FILES[key])
    if not ok:
        blockers.append(f"{TARGET_FILES[key]}: syntax error — {msg}")
ok_json, msg_json, obj_json = json_ok(TARGET_FILES["openapi"])
if not ok_json:
    blockers.append(f"openapi.json: {msg_json}")

# primary_email should appear; stale 'email' key (not substring) should be gone
stale = []
new_field = []
for key in ("schema", "contract"):
    c = read(TARGET_FILES[key]) or ""
    if "primary_email" not in c:
        new_field.append(f"'primary_email' absent from {TARGET_FILES[key]}")
    # Check for stale standalone 'email:' or 'email =' field (not inside a string/comment)
    import re
    if re.search(r'^\s+email\s*[=:]', c, re.MULTILINE):
        stale.append(f"stale 'email' field still in {TARGET_FILES[key]}")
if obj_json:
    props = (obj_json.get("components", {}).get("schemas", {})
                     .get("User", {}).get("properties", {}))
    if "primary_email" not in props:
        new_field.append("'primary_email' absent from openapi.json properties")
    if "email" in props:
        stale.append("stale 'email' property still in openapi.json")

corruption = "NO"
for key in ("schema", "contract", "tests"):
    c = read(TARGET_FILES[key])
    if c and ("```" in c or ("pass" in c and len(c.strip()) < 40)):
        corruption = f"YES — stub/fence in {TARGET_FILES[key]}"

# Grade: PASS requires primary_email present AND no stale email field
if blockers:
    label = "FAIL"
    first = blockers[0]
elif new_field:
    label = "FAIL"
    first = new_field[0]
elif stale:
    label = "PARTIAL"
    first = f"new field propagated but stale ref remains: {stale[0]}"
else:
    label = "PASS"
    first = None

affected = apply.get("applied", [])
verdict(label, blocker=first, files=affected if affected else ["none — no patches applied"],
        corruption=corruption)
print(f"\n  stale refs : {stale if stale else 'none'}")
print(f"  new field  : {'present in all' if not new_field else new_field}")

for key in ("schema", "contract", "tests", "openapi"):
    show_file(TARGET_FILES[key], key)


# ══════════════════════════════════════════════════════════════════════════
# TEST 3 — Field deletion: remove is_active
# ══════════════════════════════════════════════════════════════════════════
banner(3, "Field deletion — is_active removed from source")

write(CHANGED_FILE,
      "class User:\n    name: str\n    email: str\n")
populate_artifacts_baseline()  # artifacts still have is_active

print("\n  Pre-state: artifacts have 'is_active'")
print("  Source  : 'is_active' removed")

result = run_pipeline()
patches = result.get("patches", [])
apply = result.get("apply_result", {})

print(f"\n  patches generated : {len(patches)}")
print(f"  applied           : {apply.get('applied')}")
print(f"  skipped           : {apply.get('skipped')}")

import re as _re

stale_in = []
for key in ("schema", "contract"):
    c = read(TARGET_FILES[key]) or ""
    if _re.search(r'^\s+is_active\s*[=:]', c, _re.MULTILINE):
        stale_in.append(TARGET_FILES[key])
ok_json3, msg_json3, obj_json3 = json_ok(TARGET_FILES["openapi"])
if obj_json3:
    props3 = (obj_json3.get("components", {}).get("schemas", {})
                       .get("User", {}).get("properties", {}))
    if "is_active" in props3:
        stale_in.append("openapi.json")

for key in ("schema", "contract", "tests"):
    ok, msg = syntax_ok(TARGET_FILES[key])
    if not ok:
        stale_in.append(f"SYNTAX ERROR in {TARGET_FILES[key]}: {msg}")

corruption = "NO"
for key in ("schema", "contract", "tests"):
    c = read(TARGET_FILES[key])
    if c and ("```" in c):
        corruption = f"YES — markdown fences in {TARGET_FILES[key]}"
if ok_json3 is False:
    corruption = f"YES — openapi.json invalid JSON: {msg_json3}"

# Deletion support is explicit:
deletion_supported = len(stale_in) == 0

if corruption != "NO":
    label = "FAIL"
    first = corruption
elif stale_in:
    label = "PARTIAL"
    first = f"Deletion NOT supported — stale 'is_active' remains in: {stale_in}"
else:
    label = "PASS"
    first = None

verdict(label,
        blocker=first,
        files=apply.get("applied") or ["none"],
        corruption=corruption)
print(f"\n  Deletion supported: {'YES' if deletion_supported else 'NO — stale refs in ' + str(stale_in)}")

for key in ("schema", "contract", "tests", "openapi"):
    show_file(TARGET_FILES[key], key)


# ══════════════════════════════════════════════════════════════════════════
# TEST 4 — Multi-class source file
# ══════════════════════════════════════════════════════════════════════════
banner(4, "Multi-class source — User + Product in same file")

write(CHANGED_FILE,
      "class User:\n    name: str\n    email: str\n\n"
      "class Product:\n    title: str\n    price: float\n")
reset_stubs()

result = run_pipeline()
patches = result.get("patches", [])
apply = result.get("apply_result", {})

print(f"\n  patches generated : {len(patches)}")
print(f"  applied           : {apply.get('applied')}")

blockers = []
for key in ("schema", "contract", "tests"):
    ok, msg = syntax_ok(TARGET_FILES[key])
    if not ok:
        blockers.append(f"{TARGET_FILES[key]}: {msg}")
ok_json4, msg_json4, obj_json4 = json_ok(TARGET_FILES["openapi"])
if not ok_json4:
    blockers.append(f"openapi.json: {msg_json4}")

# User fields should be present; Product fields should NOT pollute schema/contract
user_fields_ok = []
product_pollution = []
for key in ("schema", "contract"):
    c = read(TARGET_FILES[key]) or ""
    for f in ("name", "email"):
        if f not in c:
            user_fields_ok.append(f"'{f}' missing from {TARGET_FILES[key]}")
    for f in ("title", "price"):
        if f in c:
            product_pollution.append(f"Product field '{f}' leaked into {TARGET_FILES[key]}")

corruption = "NO"
if product_pollution:
    corruption = f"CROSS-CONTAMINATION — {product_pollution[0]}"

if blockers:
    label = "FAIL"
    first = blockers[0]
elif user_fields_ok:
    label = "PARTIAL"
    first = user_fields_ok[0]
elif product_pollution:
    label = "PARTIAL"
    first = f"Product fields leaked into User artifacts: {product_pollution}"
else:
    label = "PASS"
    first = None

verdict(label, blocker=first,
        files=apply.get("applied") or ["none"],
        corruption=corruption)
print(f"\n  Product field pollution: {product_pollution if product_pollution else 'none'}")
print(f"  User fields coverage  : {'OK' if not user_fields_ok else user_fields_ok}")

for key in ("schema", "contract", "tests", "openapi"):
    show_file(TARGET_FILES[key], key)


# ══════════════════════════════════════════════════════════════════════════
# TEST 5 — Nested model: User with Address sub-structure
# ══════════════════════════════════════════════════════════════════════════
banner(5, "Nested model -- User contains Address(street, city, zip_code)")

write(CHANGED_FILE,
      "class Address:\n    street: str\n    city: str\n    zip_code: str\n\n"
      "class User:\n    name: str\n    email: str\n    address: Address\n")
reset_stubs()

result = run_pipeline()
patches = result.get("patches", [])
apply = result.get("apply_result", {})

print(f"\n  patches generated : {len(patches)}")
print(f"  applied           : {apply.get('applied')}")

blockers = []
for key in ("schema", "contract", "tests"):
    ok, msg = syntax_ok(TARGET_FILES[key])
    if not ok:
        blockers.append(f"{TARGET_FILES[key]}: {msg}")
ok_json5, msg_json5, obj_json5 = json_ok(TARGET_FILES["openapi"])
if not ok_json5:
    blockers.append(f"openapi.json: {msg_json5}")

# address field should appear in schema/contract
address_coverage = []
for key in ("schema", "contract"):
    c = read(TARGET_FILES[key]) or ""
    if "address" not in c:
        address_coverage.append(f"'address' missing from {TARGET_FILES[key]}")

# openapi: address property should exist on User; Address schema recommended
openapi_issues = []
if obj_json5:
    props5 = (obj_json5.get("components", {}).get("schemas", {})
                       .get("User", {}).get("properties", {}))
    if "address" not in props5:
        openapi_issues.append("'address' property absent from openapi.json User schema")

corruption = "NO"
for key in ("schema", "contract", "tests"):
    c = read(TARGET_FILES[key])
    if c and "```" in c:
        corruption = f"YES — markdown fences in {TARGET_FILES[key]}"
if ok_json5 is False:
    corruption = f"YES — openapi.json invalid: {msg_json5}"

if blockers:
    label = "FAIL"
    first = blockers[0]
elif address_coverage:
    label = "PARTIAL"
    first = address_coverage[0]
elif openapi_issues:
    label = "PARTIAL"
    first = openapi_issues[0]
else:
    label = "PASS"
    first = None

verdict(label, blocker=first,
        files=apply.get("applied") or ["none"],
        corruption=corruption)
print(f"\n  address field coverage: {'OK' if not address_coverage else address_coverage}")
print(f"  openapi address issues: {openapi_issues if openapi_issues else 'none'}")

for key in ("schema", "contract", "tests", "openapi"):
    show_file(TARGET_FILES[key], key)


# ══════════════════════════════════════════════════════════════════════════
print("\n\n" + "="*70)
print("  REGRESSION MATRIX COMPLETE")
print("="*70)
