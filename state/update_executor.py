from state.llm_client import LocalLLMClient
import json


class UpdateExecutor:
    """
    Handles the execution of updates by communicating with a local LLM.
    """

    def __init__(self):
        self.llm_client = LocalLLMClient()

    def execute(self, context: dict) -> dict:
        """
        Executes an update based on the provided context.

        Args:
            context (dict): A dictionary containing the following keys:
                - changed_file (str): The file that has been changed.
                - affected_artifacts (list of str): A list of artifacts affected by the change.

        Returns:
            dict: A dictionary with the following structure:
                - status (str): "success" if the update was executed successfully, "failure" otherwise.
                - updated_files (list of str): An empty list since no files are actually updated in this implementation.
                - message (str): A message indicating the outcome of the operation.
                - llm_output (str or None): The raw output from the LLM or None if an error occurred.
                - update_plan (dict or None): The structured update plan parsed from the LLM response, or None if parsing fails.
        """
        if not isinstance(context, dict):
            raise ValueError("Invalid input: context must be a dictionary")

        required_keys = {"changed_file", "affected_artifacts"}
        if not required_keys.issubset(context.keys()):
            raise ValueError(f"Missing keys in context: {required_keys - context.keys()}")

        changed_file = context["changed_file"]
        affected_artifacts = context["affected_artifacts"]

        if not isinstance(changed_file, str) or not changed_file.strip():
            raise ValueError("Invalid input: changed_file must be a non-empty string")

        if not isinstance(affected_artifacts, list):
            raise ValueError("Invalid input: affected_artifacts must be a list")

        affected_artifacts_str = ", ".join(str(item) for item in affected_artifacts)

        prompt = """
You are helping with a software update.

Changed file: {changed_file}
Affected artifacts: {affected_artifacts}

Return only valid JSON.
Do not include markdown.
Do not include any explanation before or after the JSON.

Use exactly this structure:
{{
  "summary": "<short summary>",
  "affected_artifacts": [
    {{
      "name": "<artifact name>",
      "reason": "<why it is affected>",
      "required_action": "<what should be updated>"
    }}
  ],
  "priority_order": ["<artifact1>", "<artifact2>"],
  "test_updates": ["<test update 1>", "<test update 2>"]
}}
""".format(
            changed_file=changed_file,
            affected_artifacts=affected_artifacts_str
        )

        try:
            llm_output = self.llm_client.generate(prompt)
        except Exception as e:
            return {
                "status": "failure",
                "updated_files": [],
                "message": f"LLM call failed: {e}",
                "llm_output": None,
                "update_plan": None,
            }

        update_plan = None
        message = "LLM response received but could not parse structured plan"

        try:
            update_plan = json.loads(llm_output)
            message = "LLM response received"
        except json.JSONDecodeError:
            start_index = llm_output.find("{")
            end_index = llm_output.rfind("}")

            if start_index != -1 and end_index != -1 and start_index < end_index:
                structured_response = llm_output[start_index:end_index + 1]
                try:
                    update_plan = json.loads(structured_response)
                    message = "LLM response received"
                except json.JSONDecodeError:
                    update_plan = None

        return {
            "status": "success",
            "updated_files": [],
            "message": message,
            "llm_output": llm_output,
            "update_plan": update_plan,
        }