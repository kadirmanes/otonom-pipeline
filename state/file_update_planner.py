import os
import logging

logger = logging.getLogger("file_update_planner")

CANDIDATE_MAP = {
    "openapi.json": ["openapi.json"],
    "app/contracts/": [
        "app/contracts/user_contract.py",
        "app/contracts/__init__.py",
    ],
    "app/schemas/": [
        "app/schemas/user_schema.py",
        "app/schemas/__init__.py",
    ],
    "tests/": [
        "tests/test_user_model.py",
        "tests/test_api.py",
    ],
}


class FileUpdatePlanner:
    def plan(self, context: dict) -> dict:
        if not isinstance(context, dict):
            raise ValueError("context must be a dict")

        changed_file = context.get("changed_file")
        if not changed_file or not isinstance(changed_file, str):
            raise ValueError("changed_file must be a non-empty string")

        patch_plan = context.get("patch_plan")
        if not isinstance(patch_plan, dict):
            raise ValueError("patch_plan must be a dict")

        patch_tasks = patch_plan.get("patch_tasks")
        if not isinstance(patch_tasks, list):
            raise ValueError("patch_plan['patch_tasks'] must be a list")

        logger.info("File update planning | changed_file=%s | tasks=%d", changed_file, len(patch_tasks))

        file_update_tasks = []

        for task in patch_tasks:
            if not isinstance(task, dict):
                file_update_tasks.append({
                    "artifact": "unknown",
                    "target": "unknown",
                    "candidate_file": "unknown",
                    "change_type": "update",
                    "reason": "Unknown reason",
                    "required_action": "No action specified",
                    "exists": False,
                    "score": 0,
                })
                continue

            artifact = task.get("artifact", "unknown")
            target = task.get("target", "unknown")
            change_type = task.get("change_type", "update")
            reason = task.get("reason", "Unknown reason")
            required_action = task.get("required_action", "No action specified")

            try:
                filename = changed_file.rsplit("/", 1)[-1]
                domain = os.path.splitext(filename)[0] or None   # full basename, e.g. "user_profile"
            except Exception:
                domain = None

            if domain:
                if target == "app/contracts/":
                    candidates = [f"app/contracts/{domain}_contract.py", "app/contracts/__init__.py"]
                elif target == "app/schemas/":
                    candidates = [f"app/schemas/{domain}_schema.py", "app/schemas/__init__.py"]
                elif target == "tests/":
                    candidates = [f"tests/test_{domain}.py", "tests/test_api.py"]
                elif target == "openapi.json":
                    candidates = ["openapi.json"]
                else:
                    candidates = CANDIDATE_MAP.get(target, ["unknown"])
            else:
                candidates = CANDIDATE_MAP.get(target, ["unknown"])

            for candidate_file in candidates:
                exists = os.path.exists(candidate_file)
                logger.debug("Candidate | file=%s | exists=%s", candidate_file, exists)
                file_update_tasks.append({
                    "artifact": artifact,
                    "target": target,
                    "candidate_file": candidate_file,
                    "change_type": change_type,
                    "reason": reason,
                    "required_action": required_action,
                    "exists": exists,
                    "score": 1 if exists else 0,
                })

        # Group by (artifact, target) and mark primary
        groups = {}
        for i, task in enumerate(file_update_tasks):
            key = (task["artifact"], task["target"])
            groups.setdefault(key, []).append(i)

        for indices in groups.values():
            # Always prefer the first candidate (domain-specific file).
            # If it doesn't exist PatchApplier will create it.
            # Never promote a generic fallback (__init__.py, test_api.py) over
            # the intended domain-specific target just because it happens to exist.
            primary_idx = indices[0]
            for i in indices:
                file_update_tasks[i]["is_primary"] = (i == primary_idx)

        primary_count = sum(1 for t in file_update_tasks if t.get("is_primary"))
        logger.info("File update plan ready | total_tasks=%d | primary=%d", len(file_update_tasks), primary_count)

        return {
            "status": "success",
            "file_update_tasks": file_update_tasks,
            "message": "File update plan created",
        }
