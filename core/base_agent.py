"""
Base Agent
Tüm pipeline agent'larının miras aldığı temel sınıf.
"""
import os
import json
import datetime
from core.gemini import ask, ask_json
from core.qwen import ask_local, ask_json_local


class BaseAgent:
    """
    Her agent şunu yapar:
    1. run(input_data) → output_data
    2. Çıktısını output/ klasörüne markdown olarak kaydeder
    3. Konsola renkli log basar
    """

    name: str = "BaseAgent"
    step: int = 0
    output_file: str = "output.md"

    def __init__(self, project_dir: str):
        """
        project_dir: output/{proje_adi}/ klasörü
        """
        self.project_dir = project_dir
        os.makedirs(project_dir, exist_ok=True)
        self._history = []

    # ── Genel Arayüz ──────────────────────────────────────────────────────────

    def run(self, input_data: dict) -> dict:
        """
        Override edilecek ana metod.
        input_data: önceki adımdan gelen veri
        return: bu adımın çıktısı
        """
        raise NotImplementedError(f"{self.name}.run() uygulanmamis")

    # ── LLM Yardımcıları ──────────────────────────────────────────────────────

    def think(self, prompt: str, system: str = "") -> str:
        """Serbest metin yanıt"""
        self._log(f"Dusunuyor: {prompt[:80]}...")
        result = ask(prompt, system=system or self._system_prompt(), history=self._history)
        self._history.append({"role": "user", "content": prompt})
        self._history.append({"role": "model", "content": result})
        return result

    def think_json(self, prompt: str, system: str = "") -> dict:
        """JSON yanıt — Gemini (planlama/analiz)"""
        self._log(f"JSON uреtiyor: {prompt[:80]}...")
        result = ask_json(prompt, system=system or self._system_prompt())
        return result

    def think_local(self, prompt: str, system: str = "") -> str:
        """Yerel model (Qwen) ile metin yanıt — kod yazma görevleri için"""
        self._log(f"[QWEN] Yazıyor: {prompt[:80]}...")
        return ask_local(prompt, system=system or self._system_prompt())

    def think_json_local(self, prompt: str, system: str = "") -> dict:
        """Yerel model (Qwen) ile JSON yanıt"""
        self._log(f"[QWEN] JSON: {prompt[:80]}...")
        return ask_json_local(prompt, system=system or self._system_prompt())

    def _system_prompt(self) -> str:
        return f"Sen {self.name} rolunde bir AI yazilim uzmanissin. Turkce yanitla."

    # ── Çıktı Kaydetme ────────────────────────────────────────────────────────

    def save_output(self, content: str, filename: str = None) -> str:
        """Çıktıyı markdown dosyasına kaydet"""
        fname = filename or self.output_file
        path = os.path.join(self.project_dir, fname)
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
        self._log(f"Cikti kaydedildi: {path}")
        return path

    def save_json(self, data: dict, filename: str) -> str:
        """JSON çıktısını kaydet"""
        path = os.path.join(self.project_dir, filename)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        self._log(f"JSON kaydedildi: {path}")
        return path

    def load_output(self, filename: str) -> str:
        """Önceki adımın çıktısını yükle"""
        path = os.path.join(self.project_dir, filename)
        if not os.path.exists(path):
            return ""
        with open(path, "r", encoding="utf-8") as f:
            return f.read()

    # ── Loglama ───────────────────────────────────────────────────────────────

    def _log(self, message: str, level: str = "info"):
        colors = {"info": "\033[94m", "ok": "\033[92m", "warn": "\033[93m", "err": "\033[91m"}
        reset = "\033[0m"
        ts = datetime.datetime.now().strftime("%H:%M:%S")
        color = colors.get(level, "")
        step_str = f"{self.step:02d}" if isinstance(self.step, int) else str(self.step)
        label = f"[{step_str}. {self.name}]"
        print(f"{color}{ts} {label}{reset} {message}")

    def _section(self, title: str):
        print(f"\n{'='*60}")
        print(f"  ADIM {self.step}: {title.upper()}")
        print(f"{'='*60}")
