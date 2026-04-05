import json
from os import makedirs, path

class ProjectState:
    """Manages project state in JSON format."""

    def __init__(self, state_file: str = "runtime/project_state.json"):
        """Initialize the ProjectState instance."""
        self.state_file = state_file
        if not path.exists("runtime"):
            makedirs("runtime")
        if not path.exists(self.state_file):
            self.state = default_state()
            self.save()
        else:
            self.load()

    def load(self) -> dict:
        """Load the project state from the JSON file."""
        with open(self.state_file, 'r', encoding='utf-8') as f:
            self.state = json.load(f)
        return self.state

    def save(self) -> None:
        """Save the current project state to the JSON file."""
        with open(self.state_file, 'w', encoding='utf-8') as f:
            json.dump(self.state, f, indent=4)

    def add_model(self, model_name: str) -> None:
        """Add a new model to the project state."""
        if model_name not in self.state["models"]:
            self.state["models"].append(model_name)
            self.save()

    def add_route(self, route_name: str) -> None:
        """Add a new route to the project state."""
        if route_name not in self.state["routes"]:
            self.state["routes"].append(route_name)
            self.save()

    def add_file(self, file_path: str) -> None:
        """Add a new file path to the project state."""
        if file_path not in self.state["files"]:
            self.state["files"].append(file_path)
            self.save()

    def update_timestamp(self) -> None:
        """Update the last_update timestamp in the project state."""
        import datetime
        self.state["last_update"] = str(datetime.datetime.now())
        self.save()

    def get_state(self) -> dict:
        """Get the current project state."""
        return self.state

def default_state() -> dict:
    """Return a default project state dictionary."""
    return {
        "models": [],
        "routes": [],
        "files": [],
        "last_update": ""
    }