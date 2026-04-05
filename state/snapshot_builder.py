import os
import shutil

class SnapshotBuilder:
    """Creates filesystem snapshots before updates."""

    def __init__(self, base_dir: str = "runtime/snapshots"):
        """Initialize the SnapshotBuilder instance."""
        self.base_dir = os.path.abspath(base_dir)
        if not os.path.exists(self.base_dir):
            os.makedirs(self.base_dir)

    def create_snapshot(self, source_dir: str, snapshot_name: str) -> str:
        """Create a filesystem snapshot before updates."""
        source_dir = os.path.abspath(source_dir)
        if "/" in snapshot_name or "\\" in snapshot_name:
            raise ValueError("Snapshot name must not contain path separators")

        if not isinstance(snapshot_name, str) or not snapshot_name.strip():
            raise ValueError("Snapshot name must be a non-empty string")
        snapshot_path = os.path.join(self.base_dir, snapshot_name)
        if os.path.exists(snapshot_path):
            raise ValueError(f"Snapshot {snapshot_name} already exists")

        shutil.copytree(source_dir, snapshot_path)
        return snapshot_path

    def snapshot_exists(self, snapshot_name: str) -> bool:
        """Check if a snapshot exists."""
        return os.path.exists(os.path.join(self.base_dir, snapshot_name))