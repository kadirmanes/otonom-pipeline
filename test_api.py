import os, requests, time

key = os.environ.get("OPENROUTER_API_KEY", "")
models_to_test = [
    "meta-llama/llama-3.3-70b-instruct:free",
    "qwen/qwen3-coder:free",
    "openai/gpt-oss-20b:free",
    "google/gemma-3-27b-it:free",
]

for model in models_to_test:
    r = requests.post(
        "https://openrouter.ai/api/v1/chat/completions",
        json={"model": model, "messages": [{"role": "user", "content": "say hi in one word"}], "max_tokens": 10},
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        timeout=20
    )
    status = r.status_code
    if status == 200:
        content = r.json().get("choices", [{}])[0].get("message", {}).get("content", "")
        print(f"  ✅ {model} → {content[:50]}")
    else:
        print(f"  ❌ {model} → {status}: {r.text[:100]}")
    time.sleep(3)
