import os
from state.update_executor import UpdateExecutor
from state.patch_planner import PatchPlanner
from state.file_update_planner import FileUpdatePlanner
from state.patch_generator import PatchGenerator
from state.patch_applier import PatchApplier


class Orchestrator:
    def __init__(self, project_root: str = None):
        _root = project_root or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.update_executor = UpdateExecutor()
        self.patch_planner = PatchPlanner()
        self.file_update_planner = FileUpdatePlanner()
        self.patch_generator = PatchGenerator(project_root=_root)
        self.patch_applier = PatchApplier(project_root=_root)

    def execute_pipeline(self, changed_file: str, artifacts: list, dry_run: bool = True) -> dict:
        """
        Executes the pipeline for a given changed file and affected artifacts.

        Args:
            changed_file (str): The file that has been changed.
            artifacts (list): The affected artifacts from earlier pipeline stages.
            dry_run (bool): If True, generate patches without applying them.

        Returns:
            dict: Pipeline result.
        """
        if not isinstance(changed_file, str) or not changed_file.strip():
            raise ValueError("Invalid input: changed_file must be a non-empty string")

        if not isinstance(artifacts, list):
            raise ValueError("Invalid input: artifacts must be a list")

        execution_result = self.update_executor.execute(
            {
                "changed_file": changed_file,
                "affected_artifacts": artifacts,
            }
        )

        update_plan = execution_result.get("update_plan")

        if update_plan is None:
            patch_plan = {
                "status": "skipped",
                "patch_tasks": [],
                "message": "Patch planning skipped because no structured update plan was available",
            }
        else:
            try:
                patch_plan = self.patch_planner.plan(
                    {
                        "changed_file": changed_file,
                        "update_plan": update_plan,
                    }
                )
            except Exception as e:
                patch_plan = {
                    "status": "failure",
                    "patch_tasks": [],
                    "message": f"Patch planning failed: {e}",
                }

        if patch_plan.get("status") == "success":
            try:
                file_update_plan = self.file_update_planner.plan(
                    {
                        "changed_file": changed_file,
                        "patch_plan": patch_plan,
                    }
                )
            except Exception as e:
                file_update_plan = {
                    "status": "failure",
                    "file_update_tasks": [],
                    "message": f"File update planning failed: {e}",
                }
        else:
            file_update_plan = {
                "status": "skipped",
                "file_update_tasks": [],
                "message": "File update planning skipped because patch plan was not successful",
            }

        patch_result = self.patch_generator.generate(
            {
                "changed_file": changed_file,
                "file_update_plan": file_update_plan,
            }
        )

        patches = patch_result.get("patches", [])

        if dry_run:
            return {
                "mode": "dry-run",
                "changed_file": changed_file,
                "artifacts": artifacts,
                "execution_result": execution_result,
                "patch_plan": patch_plan,
                "file_update_plan": file_update_plan,
                "patches": patches,
            }

        priority_order = []
        if isinstance(update_plan, dict):
            priority_order = update_plan.get("priority_order", [])

        apply_result = self.patch_applier.apply(
            {
                "patches": patches,
                "priority_order": priority_order,
            }
        )

        return {
            "mode": "apply",
            "changed_file": changed_file,
            "artifacts": artifacts,
            "execution_result": execution_result,
            "patch_plan": patch_plan,
            "file_update_plan": file_update_plan,
            "patches": patches,
            "apply_result": apply_result,
        }