class ContextBuilder:
    """Prepares minimal context for LLM based on changed file and affected artifacts."""

    def __init__(self):
        """Initialize the ContextBuilder instance."""
        pass

    def build_context(self, changed_file: str, artifacts: list[str]) -> dict:
        """Build a simple dictionary with changed_file and affected_artifacts."""
        if not isinstance(changed_file, str) or not changed_file.strip():
            raise ValueError("Changed file must be a non-empty string")
        if not isinstance(artifacts, list):
            raise ValueError("Artifacts must be a list")

        return {
            "changed_file": changed_file,
            "affected_artifacts": artifacts
        }