class InvalidationEngine:
    """Determines which artifacts should be invalidated based on changed file paths."""

    def __init__(self):
        """Initialize the InvalidationEngine instance."""
        pass

    def get_invalid_artifacts(self, changed_file: str) -> list[str]:
        """Given a changed file path, determine which artifacts should be invalidated."""
        if not isinstance(changed_file, str) or not changed_file.strip():
            return []

        cf = changed_file.lower()
        invalid_artifacts = set()

        if "schemas.py" in cf:
            invalid_artifacts.update(["openapi.json", "frontend_hooks", "tests", "contract_data"])

        if "router" in cf:
            invalid_artifacts.update(["openapi.json", "frontend_hooks", "tests"])

        if "model" in cf:
            invalid_artifacts.update(["schemas", "openapi.json", "tests", "contract_data"])

        if "requirements" in cf or "prd" in cf:
            invalid_artifacts.update(["architecture", "contract_data", "backend", "frontend"])

        return sorted(invalid_artifacts)