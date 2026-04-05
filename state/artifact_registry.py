from copy import deepcopy


class ArtifactRegistry:
    """Tracks project artifacts and their metadata."""

    VALID_CATEGORIES = {"source", "derived"}

    def __init__(self):
        """Initialize the ArtifactRegistry instance."""
        self.artifacts = {}

    def register_artifact(
        self,
        name: str,
        path: str,
        category: str,
        authority: int,
        description: str = ""
    ) -> None:
        """Register a new artifact."""
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Artifact name must be a non-empty string")

        if not isinstance(path, str) or not path.strip():
            raise ValueError("Artifact path must be a non-empty string")

        if not isinstance(category, str) or category not in self.VALID_CATEGORIES:
            raise ValueError("Invalid artifact category. Must be 'source' or 'derived'")

        if not isinstance(authority, int):
            raise ValueError("Authority must be an integer")

        if authority < 0:
            raise ValueError("Authority must be >= 0")

        if not isinstance(description, str):
            raise ValueError("Description must be a string")

        if name in self.artifacts:
            raise ValueError("Artifact name already exists")

        self.artifacts[name] = {
            "name": name,
            "path": path,
            "category": category,
            "authority": authority,
            "description": description
        }

    def get_artifact(self, name: str) -> dict | None:
        """Get an artifact by name."""
        artifact = self.artifacts.get(name)
        return deepcopy(artifact) if artifact is not None else None

    def get_all_artifacts(self) -> dict:
        """Get all artifacts."""
        return deepcopy(self.artifacts)

    def get_artifacts_by_category(self, category: str) -> dict:
        """Get artifacts by category."""
        if not isinstance(category, str) or category not in self.VALID_CATEGORIES:
            raise ValueError("Invalid artifact category. Must be 'source' or 'derived'")

        return {
            name: deepcopy(artifact)
            for name, artifact in self.artifacts.items()
            if artifact["category"] == category
        }

    def remove_artifact(self, name: str) -> None:
        """Remove an artifact by name."""
        if name not in self.artifacts:
            raise ValueError("Artifact not found")
        del self.artifacts[name]