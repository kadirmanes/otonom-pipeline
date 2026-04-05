import urllib.request
import urllib.error
import json

class LocalLLMClient:
    """Sends a prompt to a local Ollama server and returns the response text."""

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:11434",
        model: str = "qwen2.5-coder:7b",
        timeout: int = 60
    ):
        """Initialize the LocalLLMClient instance."""
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout

    def generate(self, prompt: str) -> str:
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("Prompt must be a non-empty string")

        url = f"{self.base_url}/api/generate"

        payload = {
            "model": self.model,
            "prompt": prompt,
            "stream": False
        }

        data = json.dumps(payload).encode("utf-8")

        req = urllib.request.Request(
            url,
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST"
        )

        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as response:
                status = response.getcode()

                if status != 200:
                    raise RuntimeError(f"Ollama HTTP error: {status}")

                raw = response.read().decode("utf-8")
                result = json.loads(raw)

                if "response" not in result:
                    raise RuntimeError("Invalid response format from Ollama")

                return result["response"]

        except urllib.error.URLError as e:
            raise RuntimeError(f"Connection failed: {e}") from e

        except json.JSONDecodeError:
            raise RuntimeError("JSON parse error")

        except Exception as e:
            raise RuntimeError(f"Unexpected error: {e}") from e