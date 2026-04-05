"""
FAZ 3: UpdateWriter — Cerrahi Yama Mekanizmasi
===============================================
Felsefe: "Minimal Degisiklik, Maksimum Koruma"

Mevcut CodeWriter (create_agent) dosyayi TAMAMEN yazar.
Bu ajan ise mevcut dosyayi okur, sadece degismesi gereken blogu degistirir.

Karar agaci:
  1. Dosyayi oku + AST parse et
  2. Degisiklik kac satiri etkiliyor? → impact_ratio hesapla
  3. impact_ratio < 0.70 → PATCH modu (cerrahi yama)
  4. impact_ratio >= 0.70 → REWRITE modu (PM onayiyla)
  5. Her ikisinde de: syntax check, diff ozeti, backup

PATCH modu:
  - Sadece hedef fonksiyon/sinifi yeniden yaz
  - Import blogu otomatik guncellenir (mevcut stile uygun)
  - Dosyanin geri kalani DOKUNULMADAN kalir

Kullanim:
    from modules.code_writer.update_agent import UpdateWriterAgent

    agent = UpdateWriterAgent(project_dir="output/tercih")
    result = agent.run({
        "file_path": "output/tercih/app/backend/models.py",
        "change_description": "User modeline phone_number: str alani ekle",
        "impact_context": impact_report,   # ImpactAnalyzer ciktisi (opsiyonel)
    })
"""

import ast
import difflib
import json
import os
import re
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from core.base_agent import BaseAgent

# ---------------------------------------------------------------------------
# Sabitler
# ---------------------------------------------------------------------------

REWRITE_THRESHOLD = 0.70   # %70+ degisim → REWRITE modu
BACKUP_DIR_NAME   = "runtime/update_backups"

SYSTEM_PATCH = """Sen kıdemli bir Python geliştiricisisin.
Sana mevcut bir Python dosyası ve sadece değiştirilmesi gereken BLOK verilecek.
Görevin: Sadece o blogu yeniden yaz. Dosyanın geri kalanına DOKUNMA.

KURALLAR:
- Yalnızca istenen fonksiyon/sınıfı/bloğu yaz
- Mevcut kodun girintileme stilini (4 boşluk/tab) koru
- Mevcut docstring formatını koru
- Import ekleyeceksen dosyanın mevcut import bloğunun SONUNA ekle
- Başka hiçbir açıklama veya metin yazma — sadece kod
- Bloğu bitirince ## END_OF_BLOCK ## yaz"""

SYSTEM_REWRITE = """Sen kıdemli bir Python geliştiricisisin.
Sana mevcut bir Python dosyası ve yapılacak değişiklik açıklaması verilecek.
Dosyanın %70'inden fazlası değişeceği için tam yeniden yazım gerekiyor.

KURALLAR:
- Mevcut kodun yapısını, import stilini ve girintileme kurallarını koru
- Tüm mevcut fonksiyonları koru (yeni değişiklikle çelişmediği sürece)
- Değişiklik açıklamasını tam uygula
- Dosyayı TAM olarak yaz — ## END_OF_FILE ## ile bitir
- Başka açıklama veya metin yazma"""

SYSTEM_IMPORTS = """Sen Python import uzmanısın.
Verilen import listesini ve mevcut import bloğunu inceleyip
eksik import'ları mevcut dosyanın stiline uygun şekilde birleştir.
Sadece birleştirilmiş import bloğunu yaz, başka hiçbir şey ekleme."""


# ---------------------------------------------------------------------------
# Veri modelleri
# ---------------------------------------------------------------------------

@dataclass
class PatchTarget:
    """AST analizinden bulunan degistirilecek blok."""
    kind: str          # "function" | "class" | "method" | "module_level"
    name: str
    start_line: int    # 1-bazli
    end_line: int      # 1-bazli dahil
    parent: str = ""   # sinif adi (method icin)


@dataclass
class UpdateResult:
    success: bool
    mode: str                          # "patch" | "rewrite" | "error"
    file_path: str
    backup_path: str = ""
    diff_summary: str = ""
    changed_lines: int = 0
    total_lines: int = 0
    impact_ratio: float = 0.0
    syntax_ok: bool = True
    error: str = ""
    new_imports_added: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# AST Yardimcilari
# ---------------------------------------------------------------------------

def _parse_safe(source: str) -> Optional[ast.Module]:
    try:
        return ast.parse(source)
    except SyntaxError:
        return None


def _find_import_block_end(lines: list[str]) -> int:
    """
    Dosyanin import blogunun bittigi satir indeksini dondurur (0-bazli).
    Ilk non-import, non-blank, non-docstring satirina kadar gider.
    """
    in_docstring = False
    last_import_line = 0
    for i, line in enumerate(lines):
        stripped = line.strip()
        # Modul docstring atlama
        if i == 0 and (stripped.startswith('"""') or stripped.startswith("'''")):
            in_docstring = True
        if in_docstring:
            if stripped.endswith('"""') or stripped.endswith("'''"):
                in_docstring = False
            continue
        if stripped.startswith("import ") or stripped.startswith("from "):
            last_import_line = i
        elif stripped and not stripped.startswith("#"):
            # Ilk gercek kod satiri
            if last_import_line > 0:
                break
    return last_import_line


def _extract_node_source(source_lines: list[str], node: ast.AST) -> tuple[int, int]:
    """
    AST node'unun kaynak dosyadaki satir araligini dondurur.
    Donus: (start_line, end_line) — 1-bazli, end dahil.
    """
    start = node.lineno
    end = getattr(node, "end_lineno", node.lineno)
    # Decorator'lari da kapsama al
    if hasattr(node, "decorator_list") and node.decorator_list:
        start = min(d.lineno for d in node.decorator_list)
    return start, end


def _find_patch_targets(source: str, change_description: str) -> list[PatchTarget]:
    """
    Degisiklik aciklamasindaki anahtar kelimelere gore AST'den hedef bloklari bulur.
    """
    tree = _parse_safe(source)
    if tree is None:
        return []

    lines = source.splitlines()
    targets: list[PatchTarget] = []
    desc_lower = change_description.lower()

    # Aciklamadan anahtar isimleri cikar (kelimeler, camelCase, snake_case)
    keywords = set(re.findall(r'\b[a-zA-Z_][a-zA-Z0-9_]{2,}\b', desc_lower))

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            name_lower = node.name.lower()
            if any(kw in name_lower for kw in keywords):
                parent = ""
                # Sinif icindeki metod mu?
                for parent_node in ast.walk(tree):
                    if isinstance(parent_node, ast.ClassDef):
                        if node in ast.walk(parent_node):
                            parent = parent_node.name
                            break
                start, end = _extract_node_source(lines, node)  # type: ignore[arg-type]
                targets.append(PatchTarget(
                    kind="method" if parent else "function",
                    name=node.name,
                    start_line=start,
                    end_line=end,
                    parent=parent,
                ))

        elif isinstance(node, ast.ClassDef):
            name_lower = node.name.lower()
            if any(kw in name_lower for kw in keywords):
                start, end = _extract_node_source(lines, node)  # type: ignore[arg-type]
                targets.append(PatchTarget(
                    kind="class",
                    name=node.name,
                    start_line=start,
                    end_line=end,
                ))

    return targets


def _check_syntax(source: str) -> tuple[bool, str]:
    try:
        ast.parse(source)
        return True, ""
    except SyntaxError as e:
        return False, f"SyntaxError satir {e.lineno}: {e.msg}"


def _diff_summary(original: str, updated: str) -> tuple[str, int]:
    """
    Unified diff metni + degisen satir sayisi dondurur.
    """
    orig_lines = original.splitlines(keepends=True)
    new_lines  = updated.splitlines(keepends=True)
    diff = list(difflib.unified_diff(
        orig_lines, new_lines,
        fromfile="onceki", tofile="sonraki", n=2
    ))
    changed = sum(1 for l in diff if l.startswith(("+", "-")) and not l.startswith(("+++", "---")))
    return "".join(diff[:80]), changed   # ilk 80 satir yeterli


def _clean_llm_output(raw: str, stop_marker: str = "## END_OF_BLOCK ##") -> str:
    """LLM ciktisindaki markdown ve marker'lari temizler."""
    raw = raw.replace(stop_marker, "").replace("## END_OF_FILE ##", "").strip()
    for marker in ["```python", "```javascript", "```jsx", "```tsx", "```"]:
        if marker in raw:
            parts = raw.split(marker, 1)
            if len(parts) >= 2:
                raw = parts[1].split("```")[0].strip()
                break
    return raw


# ---------------------------------------------------------------------------
# UpdateWriterAgent
# ---------------------------------------------------------------------------

class UpdateWriterAgent(BaseAgent):
    """
    Mevcut dosyalara cerrahi yama uygular.

    run() girdisi:
        {
            "file_path"         : str,  # guncellencek dosyanin tam yolu
            "change_description": str,  # "User modeline phone_number ekle"
            "impact_context"    : dict, # ImpactAnalyzer ciktisi (opsiyonel)
            "force_rewrite"     : bool, # PM onayiyla tam yeniden yazim (varsayilan False)
        }

    run() ciktisi:
        {
            "success"        : bool,
            "mode"           : "patch" | "rewrite" | "error",
            "file_path"      : str,
            "backup_path"    : str,
            "diff_summary"   : str,
            "changed_lines"  : int,
            "impact_ratio"   : float,
            "syntax_ok"      : bool,
            "new_imports_added": [str],
            "error"          : str,
        }
    """

    name = "UpdateWriterAgent"
    step = "UW"
    output_file = "uw_report.md"

    def __init__(self, project_dir: str):
        super().__init__(project_dir)
        self._root = Path(project_dir).parent.parent
        if not (self._root / "runtime").exists():
            self._root = Path(project_dir)
        self._backup_dir = self._root / BACKUP_DIR_NAME
        self._backup_dir.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # Ana giris noktasi
    # ------------------------------------------------------------------

    def run(self, input_data: dict) -> dict:
        file_path_raw    = input_data.get("file_path", "")
        change_desc      = input_data.get("change_description", "")
        impact_context   = input_data.get("impact_context", {})
        force_rewrite    = input_data.get("force_rewrite", False)

        file_path = Path(file_path_raw)

        if not file_path.exists():
            return self._error(file_path_raw, f"Dosya bulunamadi: {file_path_raw}")

        if not change_desc:
            return self._error(file_path_raw, "change_description bos")

        self._log(f"Guncelleniyor: {file_path.name}")

        # 1. Dosyayi oku
        try:
            original_source = file_path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            original_source = file_path.read_text(encoding="cp1254", errors="replace")

        total_lines = len(original_source.splitlines())

        # 2. Hedef bloklari bul + impact_ratio hesapla
        if file_path.suffix == ".py":
            targets = _find_patch_targets(original_source, change_desc)
        else:
            targets = []  # .py olmayan dosyalar icin dogrudan PATCH

        affected_lines = sum(t.end_line - t.start_line + 1 for t in targets)
        impact_ratio   = (affected_lines / total_lines) if total_lines > 0 else 1.0

        self._log(
            f"  {len(targets)} hedef blok, {affected_lines}/{total_lines} satir "
            f"(oran: {impact_ratio:.0%})"
        )

        # 3. Yedek al
        backup_path = self._backup(file_path, original_source)

        # 4. Mod secimi
        if force_rewrite or impact_ratio >= REWRITE_THRESHOLD or not targets:
            mode = "rewrite"
            result = self._do_rewrite(
                file_path, original_source, change_desc,
                impact_context, impact_ratio, backup_path, total_lines
            )
        else:
            mode = "patch"
            result = self._do_patch(
                file_path, original_source, targets, change_desc,
                impact_context, impact_ratio, backup_path, total_lines
            )

        # 5. Rapor kaydet
        self._save_report(result)
        return result.__dict__

    # ------------------------------------------------------------------
    # PATCH modu
    # ------------------------------------------------------------------

    def _do_patch(
        self,
        file_path: Path,
        original: str,
        targets: list[PatchTarget],
        change_desc: str,
        impact_context: dict,
        impact_ratio: float,
        backup_path: str,
        total_lines: int,
    ) -> UpdateResult:
        """
        Hedef bloklari teker teker degistir, dosyanin geri kalanina dokunma.
        """
        lines = original.splitlines(keepends=True)
        updated = lines[:]           # kopya uzerinde calis
        offset  = 0                  # onceki degisikliklerin satir kaymasini takip et

        new_imports: list[str] = []

        for target in targets:
            self._log(f"  PATCH: {target.kind} '{target.name}' (satir {target.start_line}-{target.end_line})")

            # Blogu cikar
            s = target.start_line - 1 + offset   # 0-bazli
            e = target.end_line     + offset      # 0-bazli, exclusive
            block_source = "".join(lines[target.start_line - 1 : target.end_line])

            # LLM'e sadece blogu gonder
            new_block_raw = self._patch_block(
                file_name    = file_path.name,
                block_source = block_source,
                change_desc  = change_desc,
                context_hint = self._build_context_hint(impact_context),
                target       = target,
            )
            new_block = _clean_llm_output(new_block_raw)

            if not new_block:
                self._log(f"  UYARI: LLM bos blok donurdu, bu hedef atlandi", "warn")
                continue

            # Import analizi: yeni import gerekiyor mu?
            extra_imports = self._detect_new_imports(block_source, new_block, original)
            new_imports.extend(extra_imports)

            # Blogu degistir
            new_block_lines = new_block.splitlines(keepends=True)
            if not new_block_lines[-1].endswith("\n"):
                new_block_lines[-1] += "\n"

            old_count = e - s
            updated[s:e] = new_block_lines
            offset += len(new_block_lines) - old_count

        # Import blogu guncelle
        if new_imports:
            updated = self._inject_imports(updated, new_imports, original)

        updated_source = "".join(updated)

        # Syntax kontrol
        ok, err = _check_syntax(updated_source) if file_path.suffix == ".py" else (True, "")
        if not ok:
            self._log(f"  Syntax hatasi, rollback: {err}", "err")
            # Yedekten geri yukle
            file_path.write_text(original, encoding="utf-8")
            return UpdateResult(
                success=False, mode="patch",
                file_path=str(file_path),
                backup_path=backup_path,
                syntax_ok=False,
                error=f"Syntax hatasi — rollback: {err}",
                impact_ratio=impact_ratio,
                total_lines=total_lines,
            )

        # Yaz
        file_path.write_text(updated_source, encoding="utf-8")

        diff, changed = _diff_summary(original, updated_source)
        self._log(f"  PATCH basarili: {changed} satir degisti", "ok")

        return UpdateResult(
            success=True, mode="patch",
            file_path=str(file_path),
            backup_path=backup_path,
            diff_summary=diff,
            changed_lines=changed,
            total_lines=total_lines,
            impact_ratio=impact_ratio,
            syntax_ok=True,
            new_imports_added=new_imports,
        )

    # ------------------------------------------------------------------
    # REWRITE modu
    # ------------------------------------------------------------------

    def _do_rewrite(
        self,
        file_path: Path,
        original: str,
        change_desc: str,
        impact_context: dict,
        impact_ratio: float,
        backup_path: str,
        total_lines: int,
    ) -> UpdateResult:
        """
        Degisim %70+ ise tam yeniden yazim. Mevcut stilin korunmasi zorunlu.
        """
        self._log(f"  REWRITE modu (oran: {impact_ratio:.0%})", "warn")

        context_hint = self._build_context_hint(impact_context)
        import_block = self._extract_import_block(original)

        prompt = f"""Mevcut dosya:
```python
{original[:4000]}
{'... (kesildi)' if len(original) > 4000 else ''}
```

Mevcut import blogu (koru):
```python
{import_block}
```

Degisiklik aciklamasi: {change_desc}
{context_hint}

Tum dosyayi yukari verilen MEVCUT DOSYA yapisini koruyarak,
sadece degisiklik aciklamasini uygulayarak yeniden yaz.
## END_OF_FILE ## ile bitir."""

        raw = self.think_local(prompt, system=SYSTEM_REWRITE)
        updated_source = _clean_llm_output(raw, stop_marker="## END_OF_FILE ##")

        if not updated_source:
            file_path.write_text(original, encoding="utf-8")
            return UpdateResult(
                success=False, mode="rewrite",
                file_path=str(file_path), backup_path=backup_path,
                error="LLM bos yanit donurdu — rollback",
                impact_ratio=impact_ratio, total_lines=total_lines,
            )

        ok, err = _check_syntax(updated_source) if file_path.suffix == ".py" else (True, "")
        if not ok:
            self._log(f"  Syntax hatasi, rollback: {err}", "err")
            file_path.write_text(original, encoding="utf-8")
            return UpdateResult(
                success=False, mode="rewrite",
                file_path=str(file_path), backup_path=backup_path,
                syntax_ok=False, error=f"Syntax hatasi — rollback: {err}",
                impact_ratio=impact_ratio, total_lines=total_lines,
            )

        file_path.write_text(updated_source, encoding="utf-8")
        diff, changed = _diff_summary(original, updated_source)
        self._log(f"  REWRITE basarili: {changed} satir degisti", "ok")

        return UpdateResult(
            success=True, mode="rewrite",
            file_path=str(file_path), backup_path=backup_path,
            diff_summary=diff, changed_lines=changed,
            total_lines=total_lines, impact_ratio=impact_ratio,
            syntax_ok=True,
        )

    # ------------------------------------------------------------------
    # LLM: Blok yamalamasi
    # ------------------------------------------------------------------

    def _patch_block(
        self,
        file_name: str,
        block_source: str,
        change_desc: str,
        context_hint: str,
        target: PatchTarget,
    ) -> str:
        label = (
            f"sinif '{target.parent}' icindeki metod '{target.name}'"
            if target.parent else f"{target.kind} '{target.name}'"
        )
        prompt = f"""Dosya: {file_name}
Degistirilecek blok ({label}):
```python
{block_source}
```

Degisiklik: {change_desc}
{context_hint}

Sadece yukaridaki BLOGUN guncellenmis halini yaz.
Dosyanin geri kalanina DOKUNMA.
## END_OF_BLOCK ## ile bitir."""

        return self.think_local(prompt, system=SYSTEM_PATCH)

    # ------------------------------------------------------------------
    # Import yonetimi
    # ------------------------------------------------------------------

    def _detect_new_imports(
        self, old_block: str, new_block: str, full_source: str
    ) -> list[str]:
        """
        Yeni blokta mevcut olmayan import ifadelerini tespit eder.
        """
        new_lines = new_block.splitlines()
        old_imports  = set(l.strip() for l in old_block.splitlines()
                           if l.strip().startswith(("import ", "from ")))
        file_imports = set(l.strip() for l in full_source.splitlines()
                           if l.strip().startswith(("import ", "from ")))
        new_imports  = [
            l.strip() for l in new_lines
            if l.strip().startswith(("import ", "from "))
            and l.strip() not in old_imports
            and l.strip() not in file_imports
        ]
        return new_imports

    def _inject_imports(
        self, lines: list[str], new_imports: list[str], original: str
    ) -> list[str]:
        """
        Yeni import'lari mevcut import blogunun sonuna ekler.
        """
        import_end = _find_import_block_end(lines)
        insert_at  = import_end + 1

        # LLM ile akilli birlestirme (kisa prompt)
        existing_block = "".join(lines[:insert_at])
        if not new_imports:
            return lines

        prompt = f"""Mevcut import blogu:
```python
{existing_block[:600]}
```

Eklenecek importlar:
{chr(10).join(new_imports)}

Birlestirilmis import bloğunu yaz (sadece import satirlari, baska hicbir sey).
Alfabetik siraya gore duzenlenmis, tekrarsiz, temiz."""

        raw = self.think_local(prompt, system=SYSTEM_IMPORTS)
        merged = _clean_llm_output(raw)

        if not merged:
            # Fallback: direkt ekle
            merged_lines = lines[:insert_at] + [i + "\n" for i in new_imports] + lines[insert_at:]
            self._log(f"  {len(new_imports)} yeni import eklendi (fallback)", "ok")
            return merged_lines

        # Mevcut import bloğunu degistir
        merged_lines_list = merged.splitlines(keepends=True)
        if not merged_lines_list[-1].endswith("\n"):
            merged_lines_list[-1] += "\n"
        result = merged_lines_list + lines[insert_at:]
        self._log(f"  Import blogu guncellendi (+{len(new_imports)} yeni)", "ok")
        return result

    def _extract_import_block(self, source: str) -> str:
        """Dosyanin sadece import satirlarini dondurur."""
        lines = source.splitlines()
        end   = _find_import_block_end(lines)
        return "\n".join(lines[:end + 1])

    # ------------------------------------------------------------------
    # Yardimcilar
    # ------------------------------------------------------------------

    def _backup(self, file_path: Path, source: str) -> str:
        """Degisiklik oncesi dosyayi yedekler."""
        ts       = int(time.time())
        bak_name = f"{file_path.stem}_{ts}{file_path.suffix}.bak"
        bak_path = self._backup_dir / bak_name
        bak_path.write_text(source, encoding="utf-8")
        return str(bak_path)

    def _build_context_hint(self, impact_context: dict) -> str:
        """ImpactAnalyzer raporundan LLM'e verilecek ozeti olusturur."""
        if not impact_context:
            return ""
        req  = impact_context.get("change_request", "")
        direct = impact_context.get("direct_impact", [])[:5]
        lines = []
        if req:
            lines.append(f"Degisiklik talebi: {req}")
        if direct:
            lines.append("Dogrudan etkilenen diger dosyalar: " + ", ".join(direct))
        return "\n".join(lines)

    def _error(self, file_path: str, msg: str) -> dict:
        self._log(f"HATA: {msg}", "err")
        return UpdateResult(
            success=False, mode="error",
            file_path=file_path, error=msg
        ).__dict__

    # ------------------------------------------------------------------
    # Rapor
    # ------------------------------------------------------------------

    def _save_report(self, r: UpdateResult) -> None:
        icon = "OK" if r.success else "HATA"
        lines = [
            "# UpdateWriter Raporu",
            "",
            f"**Durum** : {icon}  |  **Mod** : {r.mode.upper()}",
            f"**Dosya** : `{r.file_path}`",
            f"**Yedek** : `{r.backup_path}`",
            f"**Degisen satir** : {r.changed_lines} / {r.total_lines}  "
            f"(oran: {r.impact_ratio:.0%})",
            f"**Syntax OK** : {r.syntax_ok}",
        ]
        if r.new_imports_added:
            lines += ["", "**Eklenen importlar:**"]
            lines += [f"- `{i}`" for i in r.new_imports_added]
        if r.error:
            lines += ["", f"**Hata:** {r.error}"]
        if r.diff_summary:
            lines += ["", "**Diff (ilk 80 satir):**", "```diff", r.diff_summary[:2000], "```"]

        self.save_output("\n".join(lines))

        # JSON kayit
        out = {
            "timestamp"   : time.time(),
            "success"     : r.success,
            "mode"        : r.mode,
            "file_path"   : r.file_path,
            "backup_path" : r.backup_path,
            "changed_lines": r.changed_lines,
            "total_lines" : r.total_lines,
            "impact_ratio": r.impact_ratio,
            "syntax_ok"   : r.syntax_ok,
            "new_imports_added": r.new_imports_added,
            "error"       : r.error,
        }
        self.save_json(out, "uw_data.json")


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import sys

    if len(sys.argv) < 4:
        print("Kullanim: python -m modules.code_writer.update_agent <proje_dir> <dosya_yolu> <degisiklik>")
        print("Ornek   : python -m modules.code_writer.update_agent output/tercih "
              "output/tercih/app/backend/models.py 'User modeline phone_number alani ekle'")
        sys.exit(1)

    project_dir  = sys.argv[1]
    file_path    = sys.argv[2]
    change_desc  = " ".join(sys.argv[3:])

    agent = UpdateWriterAgent(project_dir=project_dir)
    result = agent.run({
        "file_path"          : file_path,
        "change_description" : change_desc,
    })

    print()
    print(f"Basari    : {result['success']}")
    print(f"Mod       : {result['mode']}")
    print(f"Degisim   : {result['changed_lines']}/{result['total_lines']} satir ({result['impact_ratio']:.0%})")
    print(f"Yedek     : {result['backup_path']}")
    if result.get("error"):
        print(f"Hata      : {result['error']}")
