"""
Gemini API Wrapper
Tüm agent'ların kullandığı merkezi LLM istemcisi.
"""
import os
import sys
import json
import re

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from google import genai
from google.genai import types

MODEL = "gemini-2.5-flash"


def get_client() -> genai.Client:
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise ValueError(
            "GEMINI_API_KEY ortam degiskeni ayarlanmamis!\n"
            "  PowerShell: $env:GEMINI_API_KEY='your-key'\n"
            "  CMD:        set GEMINI_API_KEY=your-key"
        )
    return genai.Client(api_key=api_key)


def ask(
    prompt: str,
    system: str = "",
    temperature: float = 0.3,
    max_tokens: int = 4096,
    history: list = None,
) -> str:
    """
    Gemini'ye soru sor, metin yanıt al.
    history: [{"role": "user"|"model", "content": "..."}]
    """
    client = get_client()

    contents = []
    if history:
        for msg in history[-10:]:
            contents.append(
                types.Content(
                    role=msg["role"],
                    parts=[types.Part(text=msg["content"])]
                )
            )
    contents.append(
        types.Content(role="user", parts=[types.Part(text=prompt)])
    )

    config = types.GenerateContentConfig(
        temperature=temperature,
        max_output_tokens=max_tokens,
    )
    if system:
        config.system_instruction = system

    response = client.models.generate_content(
        model=MODEL,
        config=config,
        contents=contents,
    )
    return response.text


def _repair_json(text: str) -> str:
    """Sık karşılaşılan JSON hatalarını tamir et."""
    # Trailing comma before } or ]
    text = re.sub(r',\s*([}\]])', r'\1', text)
    # Single quotes → double quotes (dikkatli: string içindeki apostrofları bozma)
    # Sadece key'lerde ve basit değerlerde uygula
    text = re.sub(r"(?<![\\])'([^']*)'(?=\s*:)", r'"\1"', text)
    return text


def ask_json(
    prompt: str,
    system: str = "",
    temperature: float = 0.2,
    max_tokens: int = 8192,
) -> dict:
    """
    JSON yanıt bekle. Otomatik parse + tamir eder.
    """
    json_system = (system + "\n\n" if system else "") + \
        "KURAL: Yalnizca gecerli JSON don. Markdown, aciklama veya baska metin yazma."

    # Native JSON mode — Gemini geçersiz JSON döndüremez
    client = get_client()
    config = types.GenerateContentConfig(
        temperature=temperature,
        max_output_tokens=max_tokens,
        response_mime_type="application/json",
    )
    if json_system:
        config.system_instruction = json_system
    response = client.models.generate_content(
        model=MODEL,
        config=config,
        contents=[types.Content(role="user", parts=[types.Part(text=prompt)])],
    )
    raw = response.text

    def _extract_and_parse(text: str):
        """Metinden JSON çıkar ve parse et. Başarılı olursa dict döner, yoksa None."""
        clean = text.strip()
        # Markdown kod bloğu temizle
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
        # 1. Direkt parse
        try:
            return json.loads(clean)
        except json.JSONDecodeError:
            pass
        # 2. Tamir edip parse
        try:
            return json.loads(_repair_json(clean))
        except json.JSONDecodeError:
            pass
        return None

    result = _extract_and_parse(raw)
    if result is not None:
        return result

    # Retry: daha kısa ve katı prompt
    retry_prompt = (
        "Önceki yanıtında geçersiz JSON döndürdün. "
        "Bu sefer SADECE geçerli JSON yaz. Kurallar:\n"
        "- Markdown veya açıklama YAZMA\n"
        "- String değerlerde çift tırnak kullan\n"
        "- Trailing comma olmasın\n"
        "- Türkçe karakterler (ş,ğ,ü,ö,ç,ı) string içinde kullanılabilir\n\n"
        f"Düzeltmen gereken bozuk yanıt:\n{raw[:1000]}"
    )
    raw2 = ask(retry_prompt, system=json_system, temperature=0.1, max_tokens=max_tokens)
    result2 = _extract_and_parse(raw2)
    if result2 is not None:
        return result2

    return {"error": "JSON parse hatasi (2 deneme basarisiz)", "raw": raw[:500]}
