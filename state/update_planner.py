from state.invalidation import InvalidationEngine

class UpdatePlanner:
    """Plans which artifacts need to be regenerated based on a changed file."""

    def __init__(self):
        """Initialize the UpdatePlanner instance."""
        self.invalidation_engine = InvalidationEngine()

    def plan_updates(self, changed_file: str) -> list[str]:
        """Plan which artifacts need to be regenerated based on a changed file."""
        if not isinstance(changed_file, str) or not changed_file.strip():
            raise ValueError("Changed file must be a non-empty string")

        invalid_artifacts = self.invalidation_engine.get_invalid_artifacts(changed_file)
        return list(invalid_artifacts)