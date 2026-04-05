"""
FAZ 2: Impact Analyzer — Hibrit Etki Analizi
=============================================
Bir degisiklik talebi (change_request) geldiginde:
  1. AST Analizi   : degisen dosyayi import eden tum dosyalari tarar
  2. Registry      : ArtifactRegistry.invalidate_dependents() ile DERIVED/TEST zincirini cikarir
  3. LLM Analizi   : AST'nin yakalayamadigini (is mantigi, dinamik baglar) Gemini ile yorumlar
  4. Action Plan   : source → derived → test sirasinda guncelleme plani uretir
  5. Rapor         : impact_report.json + impact_report.md olusturur

Kullanim:
    from modules.impact_analyzer.agent import ImpactAnalyzerAgent

    agent = ImpactAnalyzerAgent(project_dir="output/tercih")
    report = agent.run({
        "change_request": "User modelina phone_number alani eklenecek",
        "changed_files": ["app/backend/models.py"],
    })
"""

import ast
import json
import os
import time
from pathlib import Path
from typing import Optional

from core.base_agent import BaseAgent
from state.artifact_registry import ArtifactRegistry, ArtifactKind
from state.project_state import ProjectState


# ---------------------------------------------------------------------------
# Sabitleri
# ---------------------------------------------------------------------------

UPDATE_ORDER: list[ArtifactKind] = [
    ArtifactKind.SOURCE,
    ArtifactKind.CONFIG,
    ArtifactKind.DERIVED,
    ArtifactKind.TEST,
    ArtifactKind.DOC,
]

SYSTEM_PROMPT = """Sen bir yazilim mimarisisin. Verilen degisiklik talebi ve etkilenen dosyalar icin:
- Hangi is mantigi (business logic) parcalari bozulabilir?
- Hangi uç noktalarin (API endpoint) davranisi degisebilir?
- Test senaryolarinda hangi mock/fixture'lar guncellenmeli?
Sadece SOMUT, spesifik dosya isimleri ve nedenlerini listele. Tahmin yurut, genel konusma yapma."""


# ---------------------------------------------------------------------------
# AST Import Tarayici
# ---------------------------------------------------------------------------

def _extract_imports(source: str) -> list[str]:
    """
    Bir Python kaynak dosyasindan tum import edilen modul/paket isimlerini cikarir.
    Hem 'import x' hem de 'from x import y' bicimlerini yakalar.
    """
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []

    imports: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.append(alias.name)
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                imports.append(node.module)
    return imports


def _module_to_path_candidates(module_name: str) -> list[str]:
    """
    'models', 'routers.users', 'services.recommendation_service' gibi
    modul adi → olasi dosya yolu adaylarina donusturur.
    Hem 'app/backend/X.py' hem de 'output/.../X.py' pattern'lerini uretir.
    """
    parts = module_name.replace(".", "/")
    return [
        f"{parts}.py",
        f"app/backend/{parts}.py",
        f"app/backend/{parts}/__init__.py",
    ]


class ASTScanner:
    """
    Proje dosya agacini tarayarak import grafini olusturur.
    Sonuc: {dosya_path: [bu_dosyayi_import_eden_dosyalar]}  (ters graf)
    """

    def __init__(self, root: Path):
        self.root = root
        self._reverse_graph: dict[str, list[str]] = {}  # imported → [importers]
        self._built = False

    def build(self, file_hashes: dict[str, str]) -> None:
        """state.json'daki tum .py dosyalari uzerinden import grafini kurar."""
        self._reverse_graph = {}
        for rel_path in file_hashes:
            if not rel_path.endswith(".py"):
                continue
            abs_path = self.root / rel_path.replace("/", os.sep)
            try:
                source = abs_path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            for module in _extract_imports(source):
                for candidate in _module_to_path_candidates(module):
                    self._reverse_graph.setdefault(candidate, [])
                    if rel_path not in self._reverse_graph[candidate]:
                        self._reverse_graph[candidate].append(rel_path)
        self._built = True

    def who_imports(self, rel_path: str) -> list[str]:
        """
        Verilen dosyayi dogrudan import eden tum dosyalari dondurur.
        Hem tam path hem de sadece dosya adi uzerinden eslesir.
        """
        if not self._built:
            return []
        result: set[str] = set()
        # Tam path eslesme
        for candidate, importers in self._reverse_graph.items():
            # relative path sonu candidate ile eslesiyor mu?
            norm = rel_path.replace("\\", "/")
            cand_norm = candidate.replace("\\", "/")
            if norm.endswith(cand_norm) or cand_norm.endswith(norm):
                result.update(importers)
        # Ayni sonucu kendi uzerinde dondurmemek icin filtrele
        result.discard(rel_path)
        return sorted(result)


# ---------------------------------------------------------------------------
# ImpactAnalyzerAgent
# ---------------------------------------------------------------------------

class ImpactAnalyzerAgent(BaseAgent):
    """
    Hibrit etki analiz motoru.

    run() girdisi:
        {
            "change_request": str,      # "User modeline phone_number eklendi"
            "changed_files": [str],     # ["app/backend/models.py"]
            "project_name": str,        # opsiyonel, proje_dir turetilebilir
        }

    run() ciktisi:
        {
            "direct_impact": [...],
            "indirect_impact": [...],
            "invalidated_artifacts": [...],
            "action_plan": [...],
            "llm_notes": str,
            "report_path": str,
        }
    """

    name = "ImpactAnalyzerAgent"
    step = 0  # Bagimsiz modul, adim numarasi yok

    def __init__(self, project_dir: str):
        super().__init__(project_dir)
        self.root = Path(project_dir).parent.parent  # output/proje → pipeline koku
        # Eger project_dir pipeline koku ise ayarla
        if not (self.root / "state").exists():
            self.root = Path(project_dir)

        self._registry = ArtifactRegistry(self.root)
        self._ast_scanner = ASTScanner(self.root)
        self._state: Optional[dict] = None

    # ------------------------------------------------------------------
    # Ana giri noktasi
    # ------------------------------------------------------------------

    def run(self, input_data: dict) -> dict:
        change_request: str = input_data.get("change_request", "")
        changed_files: list[str] = input_data.get("changed_files", [])

        if not changed_files:
            self._log("[UYARI] changed_files bos — analiz atlanıyor")
            return {"error": "changed_files bos"}

        self._log(f"Etki analizi basliyor: {len(changed_files)} dosya")

        # 1. Durum yukle
        self._load_state()

        # 2. AST grafini kur
        self._log("AST import grafi olusturuluyor...")
        self._ast_scanner.build(self._state["files"])

        # 3. Registry yukle/guncelle
        self._registry.build(self._state)

        # 4. Her degisen dosya icin etki topla
        direct_impact: list[str] = []
        indirect_impact: list[str] = []
        invalidated: list[str] = []

        for changed in changed_files:
            d, i, inv = self._analyze_single(changed)
            direct_impact.extend(d)
            indirect_impact.extend(i)
            invalidated.extend(inv)

        # Tekrar edenleri kaldir, degisen dosyalarin kendisini cikar
        changed_set = set(changed_files)
        direct_impact  = _dedup([x for x in direct_impact  if x not in changed_set])
        indirect_impact = _dedup([x for x in indirect_impact if x not in changed_set and x not in direct_impact])
        invalidated     = _dedup(invalidated)

        # 5. LLM semantik analizi
        self._log("LLM semantik analizi yapiliyor...")
        llm_notes = self._semantic_analysis(change_request, changed_files, direct_impact)

        # 6. Action plan
        action_plan = self._build_action_plan(changed_files, direct_impact, indirect_impact, invalidated)

        # 7. Kaydet
        report = {
            "timestamp": time.time(),
            "change_request": change_request,
            "changed_files": changed_files,
            "direct_impact": direct_impact,
            "indirect_impact": indirect_impact,
            "invalidated_artifacts": invalidated,
            "action_plan": action_plan,
            "llm_notes": llm_notes,
        }
        report_path = self._save_report(report)
        report["report_path"] = report_path

        self._log(f"Tamamlandi: {len(direct_impact)} direkt, {len(indirect_impact)} dolayli etki")
        return report

    # ------------------------------------------------------------------
    # Tek dosya analizi
    # ------------------------------------------------------------------

    def _analyze_single(self, rel_path: str) -> tuple[list[str], list[str], list[str]]:
        """
        Bir dosya icin:
          - direct: AST import grafi (bu dosyayi kim import ediyor)
          - indirect: onlarin da importcilari (1 katman derinlik)
          - invalidated: registry'den DERIVED/TEST zinciri
        """
        # --- Direkt AST ---
        direct = self._ast_scanner.who_imports(rel_path)

        # --- Dolayli AST (1 katman) ---
        indirect: list[str] = []
        for d in direct:
            second_level = self._ast_scanner.who_imports(d)
            indirect.extend(second_level)

        # --- Registry invalidation ---
        invalidated = self._registry.invalidate_dependents(rel_path)

        return direct, indirect, invalidated

    # ------------------------------------------------------------------
    # LLM semantik analizi
    # ------------------------------------------------------------------

    def _semantic_analysis(
        self,
        change_request: str,
        changed_files: list[str],
        direct_impact: list[str],
    ) -> str:
        """
        AST'nin yakalayamadigi is mantigi bagimliligini Gemini ile yorumla.
        """
        if not change_request:
            return "(degisiklik talebi belirtilmedi — LLM analizi atlanıyor)"

        # Context olarak sadece ilk 10 direkt etkilenen dosyayi ver (token tasarrufu)
        impact_sample = "\n".join(f"  - {p}" for p in direct_impact[:10])
        if len(direct_impact) > 10:
            impact_sample += f"\n  ... ve {len(direct_impact) - 10} dosya daha"

        prompt = f"""Degisiklik talebi: {change_request}

Degisen dosyalar:
{chr(10).join(f'  - {f}' for f in changed_files)}

AST analizi sonucu dogrudan etkilenen dosyalar:
{impact_sample if impact_sample else '  (AST bagimliligi bulunamadi)'}

Soru: Bu degisiklik;
1. Hangi API endpoint davranisini bozabilir?
2. Hangi test senaryolari guncellenmeli?
3. Hangi is mantigi parcasi sessizce (silent) yanlis calisabilir?

Cevabini maddeler halinde, kisa ve spesifik yaz."""

        try:
            return self.think(prompt, system=SYSTEM_PROMPT)
        except Exception as e:
            return f"(LLM analizi basarisiz: {e})"

    # ------------------------------------------------------------------
    # Action plan
    # ------------------------------------------------------------------

    def _build_action_plan(
        self,
        changed_files: list[str],
        direct_impact: list[str],
        indirect_impact: list[str],
        invalidated: list[str],
    ) -> list[dict]:
        """
        Degisiklik siralamasi: SOURCE → DERIVED → TEST → DOC
        Her adim: {step, files, action, reason}
        """
        plan: list[dict] = []
        step_no = 1

        # Degisen dosyalarin turlerini bul
        all_direct = changed_files + direct_impact

        buckets: dict[ArtifactKind, list[str]] = {k: [] for k in ArtifactKind}

        for f in all_direct:
            art = self._registry.get(f)
            kind = art.kind if art else ArtifactKind.SOURCE
            buckets[kind].append(f)

        # DERIVED ve TEST icin invalidated listesini de ekle
        for f in invalidated:
            art = self._registry.get(f)
            if art:
                if art.kind not in buckets:
                    buckets[art.kind] = []
                if f not in buckets[art.kind]:
                    buckets[art.kind].append(f)

        action_map = {
            ArtifactKind.SOURCE:   ("Kaynak kodu guncelle", "is mantigi degisikligi — once ana kaynaklar"),
            ArtifactKind.CONFIG:   ("Konfigurasyon guncelle", "bagimlilık veya yapilandirma degisebilir"),
            ArtifactKind.DERIVED:  ("Turetilen dosyalari yenile", "openapi.json ve contract stale"),
            ArtifactKind.TEST:     ("Testleri guncelle/calistir", "fixture/mock veya assertion uyumsuzlugu"),
            ArtifactKind.DOC:      ("Belgeleri guncelle", "PRD/Architecture artik eski"),
        }

        for kind in UPDATE_ORDER:
            files = buckets.get(kind, [])
            if not files:
                continue
            action, reason = action_map[kind]
            plan.append({
                "step": step_no,
                "kind": kind.value,
                "action": action,
                "reason": reason,
                "files": files,
            })
            step_no += 1

        # Dolayli etkiler ek not olarak
        if indirect_impact:
            plan.append({
                "step": step_no,
                "kind": "INDIRECT",
                "action": "Dolayli etkileri dogrula",
                "reason": "2. derece bagimlilik — manuel inceleme onerilir",
                "files": indirect_impact[:20],  # cok uzun olmasi engelleniyor
            })

        return plan

    # ------------------------------------------------------------------
    # Rapor kaydetme
    # ------------------------------------------------------------------

    def _save_report(self, report: dict) -> str:
        """impact_report.json ve impact_report.md olusturur."""
        out_dir = Path(self.project_dir)
        out_dir.mkdir(parents=True, exist_ok=True)

        # JSON
        json_path = out_dir / "impact_report.json"
        json_path.write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
        )

        # Markdown
        md_path = out_dir / "impact_report.md"
        md_path.write_text(self._render_md(report), encoding="utf-8")

        return str(json_path)

    def _render_md(self, r: dict) -> str:
        lines = [
            "# Etki Analiz Raporu",
            "",
            f"**Tarih**: {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(r['timestamp']))}",
            f"**Talep**: {r['change_request'] or '—'}",
            "",
            "## Degisen Dosyalar",
            *[f"- `{f}`" for f in r["changed_files"]],
            "",
            f"## Direkt Etki ({len(r['direct_impact'])} dosya)",
            *(([f"- `{f}`" for f in r["direct_impact"]]) or ["_(yok)_"]),
            "",
            f"## Dolayli Etki ({len(r['indirect_impact'])} dosya)",
            *(([f"- `{f}`" for f in r["indirect_impact"]]) or ["_(yok)_"]),
            "",
            f"## Gecersiz Artifact'lar ({len(r['invalidated_artifacts'])} dosya)",
            *(([f"- `{f}`" for f in r["invalidated_artifacts"]]) or ["_(yok)_"]),
            "",
            "## Aksiyon Plani",
        ]
        for step in r.get("action_plan", []):
            lines.append(f"\n### Adim {step['step']}: {step['action']} [{step['kind']}]")
            lines.append(f"_{step['reason']}_")
            for f in step["files"]:
                lines.append(f"- `{f}`")

        lines += [
            "",
            "## LLM Semantik Analizi",
            r.get("llm_notes", "_(yok)_"),
        ]
        return "\n".join(lines)

    # ------------------------------------------------------------------
    # Yardimci
    # ------------------------------------------------------------------

    def _load_state(self) -> None:
        ps = ProjectState(self.root)
        state = ps.load()
        if state is None:
            self._log("state.json bulunamadi, yeniden taraniyor...")
            state = ps.save()
        self._state = state

    def _log(self, msg: str) -> None:
        print(f"[ImpactAnalyzer] {msg}")


# ---------------------------------------------------------------------------
# Yardimci fonksiyon
# ---------------------------------------------------------------------------

def _dedup(lst: list) -> list:
    seen = set()
    return [x for x in lst if not (x in seen or seen.add(x))]


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import sys

    if len(sys.argv) < 3:
        print("Kullanim: python -m modules.impact_analyzer.agent <proje_dir> <degisen_dosya> [degisiklik_talebi]")
        print("Ornek   : python -m modules.impact_analyzer.agent output/tercih app/backend/models.py 'User modeline phone_number eklendi'")
        sys.exit(1)

    project_dir = sys.argv[1]
    changed_file = sys.argv[2]
    change_request = " ".join(sys.argv[3:]) if len(sys.argv) > 3 else ""

    agent = ImpactAnalyzerAgent(project_dir=project_dir)
    result = agent.run({
        "change_request": change_request,
        "changed_files": [changed_file],
    })

    print("\n--- OZET ---")
    print(f"Direkt etki  : {len(result.get('direct_impact', []))} dosya")
    print(f"Dolayli etki : {len(result.get('indirect_impact', []))} dosya")
    print(f"Gecersiz     : {len(result.get('invalidated_artifacts', []))} artifact")
    print(f"Rapor        : {result.get('report_path', '?')}")
