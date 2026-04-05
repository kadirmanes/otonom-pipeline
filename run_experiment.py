"""
End-to-end experiment: generate a todo list CLI program using the current pipeline.

Input framing:
  - changed_file = "app/models/todo_model.py"  (the model driving the change)
  - artifacts    = standard set the pipeline understands
  - dry_run      = False  (we want actual files produced)

The pipeline will:
  1. Call LLM to produce an update_plan
  2. PatchPlanner  → patch_tasks (one per artifact)
  3. FileUpdatePlanner → candidate files with exists/score
  4. PatchGenerator → LLM-generated content per primary file
  5. PatchApplier  → write / append to target files
"""

import json
import logging
import os
import sys
import traceback

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("experiment")

# ---------------------------------------------------------------------------
# Input
# ---------------------------------------------------------------------------
CHANGED_FILE = "app/models/todo_model.py"
ARTIFACTS    = ["contract_data", "openapi.json", "schemas", "tests"]
DRY_RUN      = False   # actually write files

# ---------------------------------------------------------------------------
# Ensure target directories exist so PatchApplier can find / create files
# ---------------------------------------------------------------------------
BASE = os.path.dirname(os.path.abspath(__file__))
TARGET_DIRS = [
    os.path.join(BASE, "app", "models"),
    os.path.join(BASE, "app", "contracts"),
    os.path.join(BASE, "app", "schemas"),
    os.path.join(BASE, "tests"),
]
for d in TARGET_DIRS:
    os.makedirs(d, exist_ok=True)

# Create changed_file itself so the pipeline treats it as an existing source
changed_file_path = os.path.join(BASE, *CHANGED_FILE.split("/"))
if not os.path.exists(changed_file_path):
    with open(changed_file_path, "w") as f:
        f.write(
            "# Todo model\n\n"
            "class TodoItem:\n"
            "    def __init__(self, id: int, text: str, done: bool = False):\n"
            "        self.id   = id\n"
            "        self.text = text\n"
            "        self.done = done\n"
        )
    logger.info("Created seed file: %s", changed_file_path)

# ---------------------------------------------------------------------------
# Run
# ---------------------------------------------------------------------------
logger.info("=== EXPERIMENT START ===")
logger.info("changed_file=%s | artifacts=%s | dry_run=%s", CHANGED_FILE, ARTIFACTS, DRY_RUN)

from state.orchestrator import Orchestrator

orchestrator = Orchestrator()

try:
    result = orchestrator.execute_pipeline(CHANGED_FILE, ARTIFACTS, dry_run=DRY_RUN)
except Exception as exc:
    logger.error("Pipeline raised an exception: %s", exc)
    traceback.print_exc()
    sys.exit(1)

# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------

def section(title):
    print("\n" + "=" * 70)
    print(f"  {title}")
    print("=" * 70)


section("1. INPUT CONTEXT")
print(f"  changed_file : {CHANGED_FILE}")
print(f"  artifacts    : {ARTIFACTS}")
print(f"  dry_run      : {DRY_RUN}")


section("2. UPDATE PLAN  (LLM output)")
exec_result  = result.get("execution_result", {})
update_plan  = exec_result.get("update_plan")
llm_status   = exec_result.get("status")
llm_msg      = exec_result.get("message")
print(f"  LLM status  : {llm_status}")
print(f"  LLM message : {llm_msg}")
if update_plan:
    print(json.dumps(update_plan, indent=4, ensure_ascii=False))
else:
    print("  [no structured update_plan produced]")
    print("  raw LLM output snippet:")
    raw = exec_result.get("llm_output") or ""
    print(raw[:600] if raw else "  (empty)")


section("3. PATCH PLAN")
patch_plan = result.get("patch_plan", {})
print(f"  status  : {patch_plan.get('status')}")
print(f"  message : {patch_plan.get('message')}")
tasks = patch_plan.get("patch_tasks", [])
print(f"  tasks   : {len(tasks)}")
for t in tasks:
    print(f"    - artifact={t.get('artifact')}  target={t.get('target')}  action={t.get('required_action','')[:60]}")


section("4. FILE UPDATE TASKS")
fup = result.get("file_update_plan", {})
print(f"  status  : {fup.get('status')}")
print(f"  message : {fup.get('message')}")
fut = fup.get("file_update_tasks", [])
print(f"  tasks   : {len(fut)}")
for t in fut:
    marker = "[PRIMARY]" if t.get("is_primary") else "         "
    print(f"  {marker} {t.get('candidate_file'):50s}  exists={t.get('exists')}  score={t.get('score')}")


section("5. GENERATED PATCHES")
patches = result.get("patches", [])
print(f"  count : {len(patches)}")
for p in patches:
    content_preview = (p.get("content") or "")[:120].replace("\n", "\\n")
    print(f"\n  file      : {p.get('file')}")
    print(f"  action    : {p.get('action')}  operation={p.get('operation')}")
    print(f"  target_area: {p.get('change_hint', {}).get('target_area')}")
    print(f"  content[:120]: {content_preview}")


section("6. PATCH APPLY RESULT")
apply = result.get("apply_result", {})
if not apply:
    print("  [dry-run mode — no apply result]")
else:
    print(f"  status  : {apply.get('status')}")
    print(f"  message : {apply.get('message')}")
    print(f"  applied : {apply.get('applied')}")
    print(f"  skipped : {apply.get('skipped')}")
    diff = apply.get("diff", [])
    print(f"  diff lines: {len(diff)}")
    for line in diff[:30]:
        print(f"    {line}")


section("7. FINAL PRODUCED FILES")
produced = apply.get("applied", []) if apply else []
if not produced:
    print("  No files were written.")
else:
    for fp in produced:
        full = os.path.join(BASE, *fp.split("/"))
        if os.path.exists(full):
            size = os.path.getsize(full)
            print(f"\n  --- {fp}  ({size} bytes) ---")
            with open(full) as fh:
                print(fh.read())
        else:
            print(f"  {fp}  [NOT FOUND ON DISK]")


section("8. RUNNABLE CHECK")
# Check if changed_file (todo_model.py) can be imported cleanly
import importlib.util
model_path = changed_file_path
spec = importlib.util.spec_from_file_location("todo_model", model_path)
mod = importlib.util.module_from_spec(spec)
try:
    spec.loader.exec_module(mod)
    print(f"  {CHANGED_FILE} — importable: YES")
except Exception as e:
    print(f"  {CHANGED_FILE} — importable: NO  ({e})")

if produced:
    for fp in produced:
        full = os.path.join(BASE, *fp.split("/"))
        if full.endswith(".py") and os.path.exists(full):
            spec2 = importlib.util.spec_from_file_location(fp.replace("/", "."), full)
            mod2  = importlib.util.module_from_spec(spec2)
            try:
                spec2.loader.exec_module(mod2)
                print(f"  {fp} — importable: YES")
            except SyntaxError as e:
                print(f"  {fp} — importable: NO (SyntaxError: {e})")
            except Exception as e:
                print(f"  {fp} — importable: NO ({e})")

logger.info("=== EXPERIMENT COMPLETE ===")
