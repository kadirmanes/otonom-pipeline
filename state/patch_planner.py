import logging

logger = logging.getLogger("patch_planner")


class PatchPlanner:
    """
    Plans patches based on the update plan and context.
    """

    def plan(self, context: dict) -> dict:
        """
        Plans patches for artifacts based on the provided context.

        Args:
            context (dict): A dictionary containing the following keys:
                - changed_file (str): The file that has been changed.
                - update_plan (dict): The structured update plan.

        Returns:
            dict: A dictionary with the following structure:
                - status (str): "success" if the patch plan was created successfully.
                - patch_tasks (list of dict): List of tasks to apply patches.
                - message (str): A message indicating the outcome of the operation.
        """
        if not isinstance(context, dict):
            raise ValueError("Invalid input: context must be a dictionary")

        required_keys = {"changed_file", "update_plan"}
        if not required_keys.issubset(context.keys()):
            raise ValueError(f"Missing keys in context: {required_keys - context.keys()}")

        changed_file = context["changed_file"]
        update_plan = context["update_plan"]

        if not isinstance(changed_file, str) or not changed_file.strip():
            raise ValueError("Invalid input: changed_file must be a non-empty string")

        if not isinstance(update_plan, dict):
            raise ValueError("Invalid input: update_plan must be a dictionary")

        affected_artifacts = update_plan.get("affected_artifacts")
        if not isinstance(affected_artifacts, list):
            raise ValueError("Invalid input: update_plan['affected_artifacts'] must be a list")

        logger.info("Planning patches | changed_file=%s | artifacts=%d", changed_file, len(affected_artifacts))

        artifact_mapping = {
            "contract_data": "app/contracts/",
            "openapi.json": "openapi.json",
            "schemas": "app/schemas/",
            "tests": "tests/",
        }

        patch_tasks = []

        for item in affected_artifacts:
            if isinstance(item, dict):
                artifact_name = item.get("name", "unknown")
                reason = item.get("reason", "Unknown reason")
                required_action = item.get("required_action", "No action specified")
            else:
                artifact_name = "unknown"
                reason = "Unknown reason"
                required_action = "No action specified"

            target = artifact_mapping.get(artifact_name, "unknown")
            logger.debug("Patch task | artifact=%s | target=%s", artifact_name, target)

            patch_tasks.append(
                {
                    "artifact": artifact_name,
                    "target": target,
                    "change_type": "update",
                    "reason": reason,
                    "required_action": required_action,
                }
            )

        logger.info("Patch plan ready | tasks=%d", len(patch_tasks))

        return {
            "status": "success",
            "patch_tasks": patch_tasks,
            "message": "Patch plan created",
        }