"""
Qwen Model Wrapper (Kimi + DashScope Cloud + OpenRouter + Lokal Ollama)
=======================================================================
Kod yazma görevleri için model wrapper.

Mod seçimi (öncelik sırasıyla):
  1. KIMI_API_KEY varsa → Kimi (Moonshot AI) kullan
  2. DASHSCOPE_API_KEY varsa → Qwen Cloud (DashScope) kullan
  3. OPENROUTER_API_KEY varsa → OpenRouter kullan
  4. Yoksa → Lokal Ollama kullan

Ortam değişkenleri:
  KIMI_API_KEY       — Moonshot AI API anahtarı (en yüksek öncelik)
  KIMI_MODEL         — varsayılan: moonshot-v1-32k
  DASHSCOPE_API_KEY  — Qwen/DashScope API anahtarı
  DASHSCOPE_MODEL    — varsayılan: qwen3-coder-plus
  OPENROUTER_API_KEY — OpenRouter API anahtarı
  QWEN_CLOUD_MODEL   — varsayılan: qwen/qwen3-coder:free
  OLLAMA_URL         — varsayılan: http://localhost:11434
  QWEN_MODEL         — varsayılan: qwen3-coder:latest
"""
import os
import json
import re
import requests
import time

# ── Google Gemini ayarları ───────────────────────────────────────────────────
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
GEMINI_MODEL   = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
GEMINI_URL     = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"

# ── Kimi (Moonshot AI) ayarları ──────────────────────────────────────────────
KIMI_API_KEY = os.environ.get("KIMI_API_KEY", "")
KIMI_URL     = "https://api.moonshot.cn/v1/chat/completions"
KIMI_MODEL   = os.environ.get("KIMI_MODEL", "moonshot-v1-32k")

# ── DashScope (Qwen Cloud) ayarları ──────────────────────────────────────────
DASHSCOPE_API_KEY = os.environ.get("DASHSCOPE_API_KEY", "")
DASHSCOPE_URL     = "https://dashscope-intl.aliyuncs.com/compatible-mode/v1/chat/completions"
DASHSCOPE_MODEL   = os.environ.get("DASHSCOPE_MODEL", "qwen3-coder-plus")

# ── OpenRouter ayarları ──────────────────────────────────────────────────────
OPENROUTER_API_KEY = os.environ.get("OPENROUTER_API_KEY", "")
OPENROUTER_URL     = "https://openrouter.ai/api/v1/chat/completions"
QWEN_CLOUD_MODEL   = os.environ.get("QWEN_CLOUD_MODEL", "qwen/qwen3-coder:free")

# ── Lokal (Ollama) ayarları ──────────────────────────────────────────────────
OLLAMA_URL  = os.environ.get("OLLAMA_URL",  "http://localhost:11434")
QWEN_MODEL  = os.environ.get("QWEN_MODEL",  "qwen3-coder:latest")


def _get_mode() -> str:
    """Hangi backend kullanılacak? (Her çağrıda env var'ı taze oku)"""
    if os.environ.get("GEMINI_API_KEY"):
        return "gemini"
    if os.environ.get("OPENROUTER_API_KEY"):
        return "openrouter"
    if os.environ.get("KIMI_API_KEY"):
        return "kimi"
    if os.environ.get("DASHSCOPE_API_KEY"):
        return "dashscope"
    return "ollama"


def _ask_kimi(
    prompt: str,
    system: str = "",
    temperature: float = 0.2,
    max_tokens: int = 8192,
) -> str:
    """Kimi (Moonshot AI) API'sine istek gönder — OpenAI uyumlu format."""
    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})

    payload = {
        "model": KIMI_MODEL,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {KIMI_API_KEY}",
    }
    try:
        resp = requests.post(KIMI_URL, json=payload, headers=headers, timeout=300)
        resp.raise_for_status()
        data = resp.json()
        return data["choices"][0]["message"]["content"]
    except requests.exceptions.Timeout:
        raise RuntimeError(f"Kimi yanıt vermedi (300s timeout). Model: {KIMI_MODEL}")
    except Exception as e:
        raise RuntimeError(f"Kimi hatası: {e}")


def _ask_gemini(
    prompt: str,
    system: str = "",
    temperature: float = 0.2,
    max_tokens: int = 8192,
) -> str:
    """Google Gemini API — OpenAI uyumlu endpoint."""
    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})

    payload = {
        "model": GEMINI_MODEL,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {GEMINI_API_KEY}",
    }
    try:
        resp = requests.post(GEMINI_URL, json=payload, headers=headers, timeout=300)
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]
    except requests.exceptions.HTTPError as e:
        status = getattr(getattr(e, "response", None), "status_code", 0)
        body   = getattr(getattr(e, "response", None), "text", "")[:300]
        is_429 = (status == 429) or ("429" in str(e))
        if is_429:
            for wait in [30, 60, 90]:
                print(f"  [Gemini] Rate limit — {wait}s bekleniyor...", flush=True)
                time.sleep(wait)
                resp2 = requests.post(GEMINI_URL, json=payload, headers=headers, timeout=300)
                if resp2.status_code == 200:
                    return resp2.json()["choices"][0]["message"]["content"]
        raise RuntimeError(f"Gemini API hatası ({status}): {body}")
    except Exception as e:
        raise RuntimeError(f"Gemini hatası: {e}")


def is_available() -> bool:
    """Model erişilebilir mi?"""
    mode = _get_mode()
    if mode in ("gemini", "kimi", "dashscope", "openrouter"):
        return True
    try:
        resp = requests.get(f"{OLLAMA_URL}/api/tags", timeout=3)
        return resp.status_code == 200
    except Exception:
        return False


def _ask_dashscope(
    prompt: str,
    system: str = "",
    temperature: float = 0.2,
    max_tokens: int = 8192,
) -> str:
    """Qwen DashScope API'ye istek gönder."""
    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})

    payload = {
        "model": DASHSCOPE_MODEL,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }

    headers = {
        "Authorization": f"Bearer {DASHSCOPE_API_KEY}",
        "Content-Type": "application/json",
    }

    try:
        resp = requests.post(
            DASHSCOPE_URL,
            json=payload,
            headers=headers,
            timeout=300,
        )
        resp.raise_for_status()
        data = resp.json()
        return data.get("choices", [{}])[0].get("message", {}).get("content", "")

    except requests.exceptions.Timeout:
        raise RuntimeError(
            f"DashScope yanıt vermedi (300s timeout). Model: {DASHSCOPE_MODEL}"
        )
    except requests.exceptions.HTTPError as e:
        status = e.response.status_code if e.response else "?"
        body = e.response.text[:300] if e.response else ""
        if status == 429:
            raise RuntimeError(
                f"DashScope rate limit aşıldı. Biraz bekleyip tekrar deneyin.\n"
                f"Detay: {body}"
            )
        raise RuntimeError(f"DashScope API hatası ({status}): {body}")
    except Exception as e:
        raise RuntimeError(f"DashScope hatası: {e}")


def _ask_openrouter(
    prompt: str,
    system: str = "",
    temperature: float = 0.2,
    max_tokens: int = 8192,
) -> str:
    """OpenRouter üzerinden Qwen Cloud API'ye istek gönder."""
    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})

    # Ücretsiz modeller max 4096 token destekler
    safe_max_tokens = min(max_tokens, 4096)
    payload = {
        "model": QWEN_CLOUD_MODEL,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": safe_max_tokens,
    }

    headers = {
        "Authorization": f"Bearer {OPENROUTER_API_KEY}",
        "Content-Type": "application/json",
        "HTTP-Referer": "https://github.com/otonom-pipeline",
        "X-Title": "Otonom Pipeline",
    }

    try:
        resp = requests.post(
            OPENROUTER_URL,
            json=payload,
            headers=headers,
            timeout=300,
        )
        resp.raise_for_status()
        data = resp.json()
        return data.get("choices", [{}])[0].get("message", {}).get("content", "")

    except requests.exceptions.Timeout:
        raise RuntimeError(
            f"OpenRouter yanıt vermedi (300s timeout). Model: {QWEN_CLOUD_MODEL}"
        )
    except requests.exceptions.HTTPError as e:
        status = getattr(getattr(e, "response", None), "status_code", 0)
        body   = getattr(getattr(e, "response", None), "text", "")[:300]
        is_429 = (status == 429) or ("429" in str(e))
        if is_429:
            for wait in [30, 60, 90]:
                print(f"  [OpenRouter] Rate limit — {wait}s bekleniyor...", flush=True)
                time.sleep(wait)
                resp2 = requests.post(OPENROUTER_URL, json=payload, headers=headers, timeout=300)
                if resp2.status_code == 200:
                    return resp2.json().get("choices", [{}])[0].get("message", {}).get("content", "")
                if resp2.status_code != 429:
                    raise RuntimeError(f"OpenRouter hatası ({resp2.status_code}): {resp2.text[:200]}")
                print(f"  [OpenRouter] Hâlâ rate limit, sonraki bekleme...", flush=True)
            raise RuntimeError("OpenRouter rate limit — 3 deneme başarısız (180s beklendi)")
        raise RuntimeError(f"OpenRouter API hatası ({status}): {body}")
    except Exception as e:
        raise RuntimeError(f"OpenRouter hatası: {e}")


def _ask_ollama(
    prompt: str,
    system: str = "",
    temperature: float = 0.2,
    max_tokens: int = 8192,
) -> str:
    """Ollama üzerinden yerel modele istek gönder."""
    payload = {
        "model":  QWEN_MODEL,
        "prompt": prompt,
        "stream": False,
        "options": {
            "temperature": temperature,
            "num_predict": max_tokens,
        },
    }
    if system:
        payload["system"] = system

    try:
        resp = requests.post(
            f"{OLLAMA_URL}/api/generate",
            json=payload,
            timeout=300,
        )
        resp.raise_for_status()
        return resp.json().get("response", "")

    except requests.exceptions.ConnectionError:
        raise RuntimeError(
            f"Ollama'ya baglanılamadı ({OLLAMA_URL}).\n"
            "  1) 'ollama serve' komutunu çalıştırın\n"
            f"  2) Modeli indirin: ollama pull {QWEN_MODEL}\n"
            "  3) Veya DASHSCOPE_API_KEY ayarlayarak cloud moduna geçin"
        )
    except requests.exceptions.Timeout:
        raise RuntimeError(
            f"Ollama yanıt vermedi (300s timeout). Model: {QWEN_MODEL}\n"
            "Model çok büyük olabilir veya sistem kaynakları yetersiz.\n"
            "Alternatif: DASHSCOPE_API_KEY ayarlayarak cloud moduna geçin"
        )
    except Exception as e:
        raise RuntimeError(f"Qwen/Ollama hatası: {e}")


def ask_local(
    prompt: str,
    system: str = "",
    temperature: float = 0.2,
    max_tokens: int = 32768,
) -> str:
    """
    Qwen modeline istek gönder (DashScope > OpenRouter > Ollama, otomatik seçim).
    """
    mode = _get_mode()
    if mode == "gemini":
        return _ask_gemini(prompt, system, temperature, max_tokens)
    if mode == "openrouter":
        return _ask_openrouter(prompt, system, temperature, max_tokens)
    return _ask_ollama(prompt, system, temperature, max_tokens)



def ask_json_local(
    prompt: str,
    system: str = "",
    temperature: float = 0.1,
    max_tokens: int = 32768,
) -> dict:
    """
    Modelden JSON yanıt bekle, otomatik parse eder.
    """
    json_system = (system + "\n\n" if system else "") + \
        "KURAL: Yalnizca gecerli JSON don. Markdown, aciklama veya baska metin yazma."

    raw = ask_local(prompt, system=json_system, temperature=temperature, max_tokens=max_tokens)

    # Markdown kod bloğu temizle
    clean = raw.strip()
    for marker in ["```json", "```"]:
        if marker in clean:
            parts = clean.split(marker)
            if len(parts) >= 2:
                clean = parts[1].split("```")[0].strip()
                break

    # JSON objesini bul
    match = re.search(r'\{[\s\S]*\}', clean)
    if match:
        clean = match.group(0)

    try:
        return json.loads(clean)
    except json.JSONDecodeError as e:
        return {"error": f"JSON parse hatasi: {e}", "raw": raw[:500]}
