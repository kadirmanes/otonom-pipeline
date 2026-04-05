"""
Ortak Araçlar
Tüm agent'ların kullandığı yardımcı fonksiyonlar.
"""
import os
import json
import subprocess
import sys
import datetime
import urllib.request
import urllib.error


# ── Dosya İşlemleri ───────────────────────────────────────────────────────────

def read_file(path: str) -> str:
    """Dosya içeriğini oku"""
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def write_file(path: str, content: str):
    """Dosyaya yaz (klasörü otomatik oluşturur)"""
    os.makedirs(os.path.dirname(path) if os.path.dirname(path) else ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)


def read_json(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def write_json(path: str, data: dict):
    os.makedirs(os.path.dirname(path) if os.path.dirname(path) else ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def ensure_dir(path: str):
    os.makedirs(path, exist_ok=True)


# ── Shell İşlemleri ───────────────────────────────────────────────────────────

def run_command(cmd: str, cwd: str = None, timeout: int = 60) -> dict:
    """Komut calistir — Windows encoding guvenli."""
    import sys as _sys
    try:
        result = subprocess.run(
            cmd, shell=True, capture_output=True,
            text=False, timeout=timeout, cwd=cwd
        )

        # Encoding: Windows'ta cp1254/cp1252 olabilir
        if _sys.platform == "win32":
            import locale
            preferred = locale.getpreferredencoding(False) or "cp1254"
        else:
            preferred = "utf-8"

        def _decode(b: bytes) -> str:
            if not b:
                return ""
            for enc in [preferred, "utf-8", "cp1254", "cp1252", "latin-1"]:
                try:
                    return b.decode(enc)
                except Exception:
                    pass
            return b.decode("utf-8", errors="replace")

        return {
            "success":    result.returncode == 0,
            "stdout":     _decode(result.stdout).strip(),
            "stderr":     _decode(result.stderr).strip(),
            "returncode": result.returncode,
        }
    except subprocess.TimeoutExpired:
        return {"success": False, "stdout": "", "stderr": f"Zaman asimi ({timeout}s)", "returncode": -1}
    except Exception as e:
        return {"success": False, "stdout": "", "stderr": str(e), "returncode": -1}


# ── HTTP İşlemleri ────────────────────────────────────────────────────────────

def http_get(url: str, timeout: int = 10) -> dict:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            body = r.read().decode("utf-8")
            try:
                data = json.loads(body)
            except Exception:
                data = body
            return {"success": True, "status": r.status, "data": data}
    except urllib.error.HTTPError as e:
        return {"success": False, "status": e.code, "error": str(e)}
    except Exception as e:
        return {"success": False, "status": 0, "error": str(e)}


# ── Markdown Yardımcıları ─────────────────────────────────────────────────────

def md_header(text: str, level: int = 1) -> str:
    return f"{'#' * level} {text}\n"


def md_section(title: str, content: str, level: int = 2) -> str:
    return f"\n{'#' * level} {title}\n\n{content}\n"


def md_list(items: list, ordered: bool = False) -> str:
    lines = []
    for i, item in enumerate(items, 1):
        prefix = f"{i}." if ordered else "-"
        lines.append(f"{prefix} {item}")
    return "\n".join(lines) + "\n"


def md_table(headers: list, rows: list) -> str:
    sep = " | ".join(["---"] * len(headers))
    head = " | ".join(headers)
    lines = [f"| {head} |", f"| {sep} |"]
    for row in rows:
        lines.append("| " + " | ".join(str(c) for c in row) + " |")
    return "\n".join(lines) + "\n"


def timestamp() -> str:
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def slug(text: str) -> str:
    """'Balıkçılık Uygulaması' → 'balikcilik-uygulamasi'"""
    import re
    tr = str.maketrans("ğüşıöçĞÜŞİÖÇ", "gusiocGUSIOC")
    text = text.translate(tr).lower()
    text = re.sub(r"[^a-z0-9\s-]", "", text)
    text = re.sub(r"\s+", "-", text.strip())
    return text[:40]
