"""
Validation test: user.py gains email field -> propagate to schema, contract, tests, openapi.
No interventions. No fixes. Report exactly what happens.
"""
import json
import logging
import os
import sys
import traceback

logging.basicConfig(
    level=logging.DEBUG,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("validation")

CHANGED_FILE = "app/models/user.py"
ARTIFACTS    = ["schemas", "contract_data", "tests", "openapi.json"]
DRY_RUN      = False
BASE         = os.path.dirname(os.path.abspath(__file__))
TARGET_FILES = [
    "app/schemas/user_schema.py",
    "app/contracts/user_contract.py",
    "tests/test_user.py",
    "openapi.json",
]

def hr(title):
    print("\n" + "=" * 70)
    print(f"  {title}")
    print("=" * 70)

# ── 1. Show setup ──────────────────────────────────────────────────────────
hr("1. TEST SETUP FILES")
for rel in [CHANGED_FILE] + TARGET_FILES:
    full = os.path.join(BASE, *rel.split("/"))
    exists = os.path.exists(full)
    content = open(full).read() if exists else "[NOT FOUND]"
    print(f"\n--- {rel} ---")
    print(content)

# ── 2. Run pipeline ────────────────────────────────────────────────────────
hr("2. PIPELINE INPUT CONTEXT")
print(f"  changed_file : {CHANGED_FILE}")
print(f"  artifacts    : {ARTIFACTS}")
print(f"  dry_run      : {DRY_RUN}")

from state.orchestrator import Orchestrator
orchestrator = Orchestrator(project_root=BASE)

try:
    result = orchestrator.execute_pipeline(CHANGED_FILE, ARTIFACTS, dry_run=DRY_RUN)
except Exception as exc:
    logger.error("Pipeline raised an exception: %s", exc)
    traceback.print_exc()
    sys.exit(1)

# ── 3. Update plan ─────────────────────────────────────────────────────────
hr("3. GENERATED UPDATE PLAN")
exec_result = result.get("execution_result", {})
update_plan = exec_result.get("update_plan")
print(f"  LLM status  : {exec_result.get('status')}")
print(f"  LLM message : {exec_result.get('message')}")
if update_plan:
    print(json.dumps(update_plan, indent=2, ensure_ascii=False))
else:
    print("  [FAILED — no structured update_plan]")
    print("  Raw LLM snippet:")
    print((exec_result.get("llm_output") or "")[:400])

# ── 4. Patch plan ──────────────────────────────────────────────────────────
hr("4. GENERATED PATCH PLAN")
patch_plan = result.get("patch_plan", {})
print(f"  status  : {patch_plan.get('status')}")
print(f"  message : {patch_plan.get('message')}")
for t in patch_plan.get("patch_tasks", []):
    print(f"    artifact={t.get('artifact')}  target={t.get('target')}  action={t.get('required_action','')[:80]}")

# ── 5. File update tasks ───────────────────────────────────────────────────
hr("5. FILE UPDATE TASKS")
fup = result.get("file_update_plan", {})
print(f"  status  : {fup.get('status')}")
for t in fup.get("file_update_tasks", []):
    marker = "[PRIMARY]" if t.get("is_primary") else "         "
    print(f"  {marker} {t.get('candidate_file'):50s}  exists={t.get('exists')}  score={t.get('score')}")

# ── 6. Generated patches ───────────────────────────────────────────────────
hr("6. GENERATED PATCHES")
patches = result.get("patches", [])
print(f"  count : {len(patches)}")
for p in patches:
    print(f"\n  file       : {p.get('file')}")
    print(f"  action     : {p.get('action')}  operation={p.get('operation')}")
    print(f"  target_area: {p.get('change_hint', {}).get('target_area')}")
    content_raw = p.get("content", "")
    print(f"  content ({len(content_raw)} chars):")
    print(content_raw[:600])
    if len(content_raw) > 600:
        print("  ... [truncated]")

# ── 7. Apply result ────────────────────────────────────────────────────────
hr("7. APPLY RESULT")
apply = result.get("apply_result", {})
print(f"  status  : {apply.get('status')}")
print(f"  message : {apply.get('message')}")
print(f"  applied : {apply.get('applied')}")
print(f"  skipped : {apply.get('skipped')}")
diff = apply.get("diff", [])
print(f"  diff lines: {len(diff)}")
for line in diff:
    print(f"    {line}")

# ── 8. Final file contents ─────────────────────────────────────────────────
hr("8. FINAL FILE CONTENTS")
for rel in TARGET_FILES:
    full = os.path.join(BASE, *rel.split("/"))
    print(f"\n--- {rel} ---")
    if os.path.exists(full):
        print(open(full).read())
    else:
        print("[FILE NOT FOUND]")

# ── 9. Syntax check ────────────────────────────────────────────────────────
hr("9. SYNTAX CHECK")
import importlib.util, ast
for rel in TARGET_FILES:
    if not rel.endswith(".py"):
        continue
    full = os.path.join(BASE, *rel.split("/"))
    if not os.path.exists(full):
        print(f"  {rel}: MISSING")
        continue
    src = open(full).read()
    try:
        ast.parse(src)
        print(f"  {rel}: SYNTAX OK")
    except SyntaxError as e:
        print(f"  {rel}: SYNTAX ERROR — {e}")

logger.info("=== VALIDATION COMPLETE ===")
