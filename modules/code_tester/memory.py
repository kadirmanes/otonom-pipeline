"""
FAZ 4: CT Memory — Hata Hafizasi
=================================
Code Tester'in "balik hafizasi" sorununu cozer:
  - Her basarisiz fix denemesi runtime/fail_log.json'a kalici olarak yazilir
  - Ayni dosya icin ayni hata 2+ kez gorulurse "Pattern" olarak isaretlenir
  - LLM'e prompt injection: "Bunlari denedik, ise yaramadi, farkli yol bul"
  - Deneme siniri asilinca "Unsolvable" bayragi + PM raporlama
  - Global hatalar (Pydantic v2, import path) her prompta "Genel Kisitlar" olarak eklenir

Entegrasyon:
  CT agent'in _fix_test_file() ve source fix blogu bu modulu cagirarak
  hafizayi okur ve gunceller. run() mantigina DOKUNULMAZ.

Kullanim (CT agent icinde):
    from modules.code_tester.memory import CTMemory

    self._memory = CTMemory(project_dir=self.project_dir)

    # Fix oncesi: ne denendi? unsolvable mi?
    constraint = self._memory.get_constraint(file_path, error_msg)
    if constraint.is_unsolvable:
        self._log(f"UNSOLVABLE: {file_path} — PM'e eskalasyon")
        return False
    prompt += constraint.prompt_injection

    # Fix sonrasi basarisiz:
    self._memory.record_failure(file_path, error_msg, attempted_snippet, reasoning)

    # Fix sonrasi basarili:
    self._memory.record_success(file_path, error_msg)
"""

import hashlib
import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

# ---------------------------------------------------------------------------
# Sabitler
# ---------------------------------------------------------------------------

FAIL_LOG_FILE   = "runtime/fail_log.json"
GLOBAL_LOG_FILE = "runtime/global_patterns.json"
MAX_ATTEMPTS    = 3      # Bu sinir asilinca dosya UNSOLVABLE olarak isaretlenir
PATTERN_THRESHOLD = 2    # Ayni hata kac kez gorulunce "Pattern" sayilir

# Proje genelinde bilinen yapisal sorunlar — her prompta eklenir
# (Yeni global pattern tespit edilince buraya da eklenir)
_BUILTIN_GLOBAL_CONSTRAINTS = [
    "from backend.xxx import → from xxx import (backend/ iceride calisir, prefix kullanma)",
    "Pydantic v2: 'field required' degil 'Field required' (buyuk F). .lower() ile karsilastir.",
    "plate_code her zaman STR olmali: '06', '34' gibi — ASLA int gecme.",
    "SQLAlchemy: relationship() cagrilarinda string forward-ref kullan ('User' degil User).",
    "pytest fixture scope: session-scoped engine ile function-scoped session kullan.",
]


# ---------------------------------------------------------------------------
# Veri modelleri
# ---------------------------------------------------------------------------

@dataclass
class FailRecord:
    """Tek bir basarisiz denemenin kaydı."""
    file_path:         str
    error_fingerprint: str        # hata mesajinin normalize hash'i
    error_message:     str        # ham hata (ilk 300 kar)
    attempted_snippet: str        # denenen kod parcasi (ilk 200 kar)
    reasoning_used:    str        # LLM'e verilen context ozeti
    timestamp:         float
    attempt_no:        int        # bu dosya icin kacinci deneme
    is_pattern:        bool = False   # 2+ kez gorulduyse True
    is_unsolvable:     bool = False   # MAX_ATTEMPTS asildi

    def to_dict(self) -> dict:
        return self.__dict__.copy()

    @staticmethod
    def from_dict(d: dict) -> "FailRecord":
        return FailRecord(**{k: d[k] for k in FailRecord.__dataclass_fields__ if k in d})


@dataclass
class FixConstraint:
    """_fix_* metoduna verilen hafiza ozeti."""
    is_unsolvable:    bool = False
    attempt_count:    int  = 0
    prompt_injection: str  = ""    # Prompta eklenecek hazir metin
    escalation_note:  str  = ""    # PM'e raporlanacak mesaj


# ---------------------------------------------------------------------------
# Yardimci fonksiyonlar
# ---------------------------------------------------------------------------

def _fingerprint(file_path: str, error_msg: str) -> str:
    """
    Dosya + hata icin tekrarlanabilir, normalize edilmis kimlik uretir.
    Satir numaralari ve adres gibi degisken kisimlar temizlenir.
    """
    # Satir numaralari, memory adresleri, tmp yollarini kaldir
    normalized = re.sub(r'line \d+', 'lineN', error_msg)
    normalized = re.sub(r'0x[0-9a-fA-F]+', '0xADDR', normalized)
    normalized = re.sub(r'at 0x\w+', '', normalized)
    normalized = re.sub(r'/tmp/\S+', 'TMPPATH', normalized)
    normalized = re.sub(r'\\Temp\\\S+', 'TMPPATH', normalized)
    normalized = normalized.lower().strip()
    key = f"{Path(file_path).name}::{normalized[:200]}"
    return hashlib.md5(key.encode()).hexdigest()[:12]


def _extract_error_category(error_msg: str) -> str:
    """Hata mesajindan kisa kategori etiketi cikarir."""
    patterns = [
        (r'ImportError|ModuleNotFoundError', 'import_error'),
        (r'SyntaxError',                     'syntax_error'),
        (r'AssertionError|assert\s+\d+\s*==','assertion_error'),
        (r'KeyError',                        'key_error'),
        (r'AttributeError',                  'attribute_error'),
        (r'sqlalchemy\.exc|OperationalError','db_error'),
        (r'Pydantic|ValidationError',        'validation_error'),
        (r'422',                             'http_422'),
        (r'401|403',                         'http_auth'),
    ]
    for pattern, label in patterns:
        if re.search(pattern, error_msg, re.IGNORECASE):
            return label
    return 'unknown'


# ---------------------------------------------------------------------------
# CTMemory
# ---------------------------------------------------------------------------

class CTMemory:
    """
    Code Tester icin kalici hata hafizasi.

    Temel API:
        memory = CTMemory(project_dir="output/tercih")

        # Fix oncesi sorgula
        constraint = memory.get_constraint(file_path, error_msg)
        if constraint.is_unsolvable: ...
        prompt += constraint.prompt_injection

        # Fix basarisiz
        memory.record_failure(file_path, error_msg, snippet, reasoning)

        # Fix basarili
        memory.record_success(file_path, error_msg)

        # Global kisitlari al (her prompta ekle)
        prompt += memory.global_constraints_section()
    """

    def __init__(self, project_dir: str):
        self._root = Path(project_dir).parent.parent
        # project_dir pipeline koku ise ayarla
        if not (self._root / "runtime").exists():
            self._root = Path(project_dir)

        self._fail_log_path   = self._root / FAIL_LOG_FILE
        self._global_log_path = self._root / GLOBAL_LOG_FILE
        self._fail_log_path.parent.mkdir(parents=True, exist_ok=True)

        self._records: list[FailRecord] = []        # tum kayitlar
        self._global_patterns: list[str] = []       # proje geneli kisitlar
        self._load()

    # ------------------------------------------------------------------
    # Ana API
    # ------------------------------------------------------------------

    def get_constraint(self, file_path: str, error_msg: str) -> FixConstraint:
        """
        Fix denemesinden ONCE cagrilir.
        Gecmis basarisiz denemeleri derleyip LLM prompt'una eklenecek
        metin + unsolvable bayragi dondurur.
        """
        fp = _fingerprint(file_path, error_msg)
        file_name = Path(file_path).name

        # Tum kayitlar (unsolvable dahil) — sayim icin
        all_same = [
            r for r in self._records
            if r.file_path == file_path and r.error_fingerprint == fp
        ]
        attempt_count = len(all_same)

        # Onceden unsolvable isaretlenmis mi?
        already_unsolvable = any(r.is_unsolvable for r in all_same)

        # Prompt injection icin sadece non-unsolvable kayitlar
        local_records = [
            r for r in reversed(self._records)
            if r.file_path == file_path and not r.is_unsolvable
        ]
        same_error_records = [r for r in local_records if r.error_fingerprint == fp]

        # Unsolvable kontrolu
        if already_unsolvable or attempt_count >= MAX_ATTEMPTS:
            note = (
                f"'{file_name}' dosyasi icin '{_extract_error_category(error_msg)}' "
                f"hatasi {attempt_count} kez denendi ve cozilemedi. "
                f"Insan mudahalesi gerekiyor."
            )
            self._mark_unsolvable(file_path, fp)
            return FixConstraint(
                is_unsolvable=True,
                attempt_count=attempt_count,
                escalation_note=note,
            )

        # Prompt injection olustur
        injection = self._build_injection(file_name, same_error_records, local_records)

        # Global kisitlari ekle
        global_section = self.global_constraints_section()

        return FixConstraint(
            is_unsolvable=False,
            attempt_count=attempt_count,
            prompt_injection=injection + ("\n\n" + global_section if global_section else ""),
        )

    def record_failure(
        self,
        file_path:         str,
        error_msg:         str,
        attempted_snippet: str = "",
        reasoning_used:    str = "",
    ) -> FailRecord:
        """
        Fix basarisiz oldugunda cagrilir. Kaydeder + pattern kontrolu yapar.
        """
        fp = _fingerprint(file_path, error_msg)

        # Bu dosya+hata icin kacinci deneme?
        prev = [r for r in self._records if r.file_path == file_path and r.error_fingerprint == fp]
        attempt_no = len(prev) + 1

        record = FailRecord(
            file_path         = file_path,
            error_fingerprint = fp,
            error_message     = error_msg[:300],
            attempted_snippet = attempted_snippet[:200],
            reasoning_used    = reasoning_used[:200],
            timestamp         = time.time(),
            attempt_no        = attempt_no,
            is_pattern        = attempt_no >= PATTERN_THRESHOLD,
            is_unsolvable     = attempt_no >= MAX_ATTEMPTS,
        )
        self._records.append(record)
        self._save_fail_log()

        # Global pattern tespiti
        self._detect_global_pattern(error_msg)

        return record

    def record_success(self, file_path: str, error_msg: str) -> None:
        """
        Fix basarili oldugunda cagrilir.
        O dosya+hata icin unsolvable bayragini kaldirir (yeni seans icin temiz baslansin).
        """
        fp = _fingerprint(file_path, error_msg)
        for r in self._records:
            if r.file_path == file_path and r.error_fingerprint == fp:
                r.is_unsolvable = False
        self._save_fail_log()

    def global_constraints_section(self) -> str:
        """
        Her LLM promptuna eklenecek 'Genel Kisitlar' bolgesi.
        Hem builtin hem de runtime'da tespit edilenleri birlestirir.
        """
        all_constraints = list(_BUILTIN_GLOBAL_CONSTRAINTS) + [
            p for p in self._global_patterns
            if p not in _BUILTIN_GLOBAL_CONSTRAINTS
        ]
        if not all_constraints:
            return ""
        lines = ["### GENEL KISITLAR (HER ZAMAN UYGULANACAK)"]
        for i, c in enumerate(all_constraints, 1):
            lines.append(f"{i}. {c}")
        return "\n".join(lines)

    def unsolvable_files(self) -> list[str]:
        """Cozulemeyen dosyalarin listesini dondurur (PM escalation icin)."""
        seen = set()
        result = []
        for r in self._records:
            if r.is_unsolvable and r.file_path not in seen:
                seen.add(r.file_path)
                result.append(r.file_path)
        return result

    def summary(self) -> dict:
        """CT Memory'nin anlık ozet istatistikleri."""
        files = {}
        for r in self._records:
            files.setdefault(r.file_path, []).append(r)

        return {
            "total_failures"   : len(self._records),
            "unique_files"     : len(files),
            "unsolvable_count" : len(self.unsolvable_files()),
            "pattern_count"    : sum(1 for r in self._records if r.is_pattern),
            "global_patterns"  : len(self._global_patterns),
            "files": {
                fp: {
                    "attempts"    : len(recs),
                    "unsolvable"  : any(r.is_unsolvable for r in recs),
                    "categories"  : list({_extract_error_category(r.error_message) for r in recs}),
                }
                for fp, recs in files.items()
            },
        }

    # ------------------------------------------------------------------
    # Dahili yardimcilar
    # ------------------------------------------------------------------

    def _build_injection(
        self,
        file_name: str,
        same_error_records: list[FailRecord],
        all_local_records: list[FailRecord],
    ) -> str:
        """
        LLM promptuna eklenecek "onceki basarisiz denemeler" bolgesi.
        same_error_records: ayni hata icin denemeler (en kritik)
        all_local_records  : bu dosya icin tum denemeler (genel baglam)
        """
        if not same_error_records and not all_local_records:
            return ""

        lines = ["\n### ONCEKI BASARISIZ DENEMELER (BUNLARI TEKRARLAMA, FARKLI MANTIK KUR)"]

        # Ayni hata icin denemeler
        if same_error_records:
            lines.append(f"\nBu dosya ({file_name}) icin AYNI HATADA basarisiz olan denemeler:")
            for i, r in enumerate(same_error_records[-3:], 1):
                ts = time.strftime("%H:%M", time.localtime(r.timestamp))
                snippet = r.attempted_snippet[:120].replace("\n", " ↵ ") if r.attempted_snippet else "(snippet yok)"
                lines.append(f"  Deneme {i} [{ts}]: {snippet}")
                lines.append(f"    → Hata: {r.error_message[:100]}")

        # Diger hatalar (genel baglam, max 2)
        other_records = [r for r in all_local_records if r not in same_error_records]
        if other_records:
            lines.append(f"\nBu dosyada diger hatalardan ogrenilen dersler:")
            for r in other_records[-2:]:
                cat = _extract_error_category(r.error_message)
                lines.append(f"  - [{cat}] {r.error_message[:80]}")

        lines.append("")  # Bos satir
        return "\n".join(lines)

    def _detect_global_pattern(self, error_msg: str) -> None:
        """
        Proje genelinde yaygin hatalari tespit edip global_patterns'e ekler.
        """
        # Hali hazirda var mi?
        category = _extract_error_category(error_msg)
        category_count = sum(
            1 for r in self._records
            if _extract_error_category(r.error_message) == category
        )

        # Bir kategori 3+ dosyada goruluyorsa global pattern ekle
        affected_files = {
            r.file_path for r in self._records
            if _extract_error_category(r.error_message) == category
        }
        if len(affected_files) >= 3:
            pattern_note = self._category_to_global_note(category, error_msg)
            if pattern_note and pattern_note not in self._global_patterns:
                self._global_patterns.append(pattern_note)
                self._save_global_log()

    def _category_to_global_note(self, category: str, error_msg: str) -> str:
        """Hata kategorisinden global kisit metni uretir."""
        notes = {
            'import_error'    : "ModuleNotFoundError: Tum importlarda 'backend.' prefix KULLANMA.",
            'http_422'        : "HTTP 422: Zorunlu field'lari schemas.py'den kontrol et, eksik gonderme.",
            'http_auth'       : "HTTP 401/403: Test isteklerinde Authorization header'i unutma.",
            'validation_error': "Pydantic ValidationError: v2'de field tipleri strict — str/int/float karistirma.",
            'assertion_error' : "AssertionError: response.json() anahtarlarini schemas.py ile dogrula.",
            'key_error'       : "KeyError: response alanlarini dogrudan kullan, .get() ile varsayilan ver.",
            'db_error'        : "DB Error: Test fixture'larinda SQLite in-memory kullan, gerçek DB'ye baglanma.",
            'syntax_error'    : "SyntaxError: LLM kodu truncate edebilir — ## END_OF_FILE ## kontrolu yap.",
        }
        return notes.get(category, "")

    def _mark_unsolvable(self, file_path: str, fingerprint: str) -> None:
        """Bu dosya+hata kombinasyonunu unsolvable olarak isaretler."""
        for r in self._records:
            if r.file_path == file_path and r.error_fingerprint == fingerprint:
                r.is_unsolvable = True
        self._save_fail_log()

    # ------------------------------------------------------------------
    # Kalicilik
    # ------------------------------------------------------------------

    def _load(self) -> None:
        """Kayitli fail_log ve global_patterns dosyalarini yukle."""
        if self._fail_log_path.exists():
            try:
                data = json.loads(self._fail_log_path.read_text(encoding="utf-8"))
                self._records = [FailRecord.from_dict(r) for r in data.get("records", [])]
            except (json.JSONDecodeError, KeyError, TypeError):
                self._records = []

        if self._global_log_path.exists():
            try:
                data = json.loads(self._global_log_path.read_text(encoding="utf-8"))
                self._global_patterns = data.get("patterns", [])
            except (json.JSONDecodeError, KeyError):
                self._global_patterns = []

    def _save_fail_log(self) -> None:
        data = {
            "updated_at": time.time(),
            "total"     : len(self._records),
            "records"   : [r.to_dict() for r in self._records],
        }
        self._fail_log_path.write_text(
            json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8"
        )

    def _save_global_log(self) -> None:
        data = {
            "updated_at": time.time(),
            "patterns"  : self._global_patterns,
        }
        self._global_log_path.write_text(
            json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8"
        )


# ---------------------------------------------------------------------------
# CT agent entegrasyon yardimcisi
# ---------------------------------------------------------------------------

def build_memory_aware_prompt(
    base_prompt: str,
    memory: CTMemory,
    file_path: str,
    error_msg: str,
) -> tuple[str, FixConstraint]:
    """
    Mevcut prompt'a hafiza katmanini otomatik olarak entegre eder.

    Kullanim (CT agent _fix_test_file icinde):
        prompt, constraint = build_memory_aware_prompt(prompt, self._memory, test_path, error)
        if constraint.is_unsolvable:
            return False
    """
    constraint = memory.get_constraint(file_path, error_msg)
    if constraint.is_unsolvable:
        return base_prompt, constraint

    enhanced = base_prompt
    if constraint.prompt_injection:
        enhanced = constraint.prompt_injection + "\n\n" + enhanced
    return enhanced, constraint


# ---------------------------------------------------------------------------
# CLI: Hafizayi goruntule / temizle
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("Kullanim: python -m modules.code_tester.memory <proje_dir> [komut]")
        print("Komutlar: summary | list | clear | unsolvable")
        sys.exit(1)

    project_dir = sys.argv[1]
    command     = sys.argv[2] if len(sys.argv) > 2 else "summary"

    mem = CTMemory(project_dir=project_dir)

    if command == "summary":
        s = mem.summary()
        print(f"Toplam basarisiz deneme : {s['total_failures']}")
        print(f"Etkilenen dosya sayisi  : {s['unique_files']}")
        print(f"Pattern (tekrar hata)  : {s['pattern_count']}")
        print(f"Cozulemez (unsolvable) : {s['unsolvable_count']}")
        print(f"Global kisit sayisi    : {s['global_patterns']}")
        if s['unsolvable_count']:
            print("\nCozulemez dosyalar:")
            for f in mem.unsolvable_files():
                print(f"  - {f}")

    elif command == "list":
        for r in mem._records[-10:]:
            ts = time.strftime("%Y-%m-%d %H:%M", time.localtime(r.timestamp))
            print(f"[{ts}] {Path(r.file_path).name} — {r.error_message[:60]}")
            print(f"         Deneme #{r.attempt_no} | Pattern: {r.is_pattern} | Unsolvable: {r.is_unsolvable}")

    elif command == "clear":
        mem._records = []
        mem._global_patterns = []
        mem._save_fail_log()
        mem._save_global_log()
        print("Hafiza temizlendi.")

    elif command == "unsolvable":
        files = mem.unsolvable_files()
        if not files:
            print("Cozulemez dosya yok.")
        for f in files:
            print(f"  UNSOLVABLE: {f}")

    else:
        print(f"Bilinmeyen komut: {command}")
