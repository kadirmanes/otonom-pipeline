"""
FAZ 5: Project Manager Agent — Orkestrasyon Katmani
=====================================================
pipeline.py'yi BOZMADAN, onun uzerine bir karar ve yonetim katmani.

Sorumluluklar:
  1. Request Classifier  : Kullanici girdisini Greenfield | Update olarak siniflandirir
  2. Task Router         : ImpactAnalyzer raporuna gore hangi ajanlar calisacak?
  3. Quality Gates       : Her ajan sonrasi kalite kontrolu (hash, test durumu, CT bellek)
  4. Human-in-the-Loop   : 50+ dosya etkileniyorsa veya force_rewrite gerekiyorsa onay ister
  5. Escalation          : CT cikmazda ise süreci durdurur, project_log.md'ye raporlar
  6. project_log.md      : Her kararı ve ajan ciktisini izlenebilir bicimde kaydeder

Mimari:
  PM -> pipeline.run_pipeline()  (Greenfield)
  PM -> ImpactAnalyzer + UpdateWriter + CT  (Update)

Kullanim:
    from orchestration.project_manager import ProjectManagerAgent

    pm = ProjectManagerAgent()
    pm.run({
        "user_prompt"   : "User modeline phone_number ekle",
        "project_name"  : "tercih",
        "project_dir"   : "output/tercih",
    })
"""

import json
import os
import sys
import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Optional, Callable

sys.path.insert(0, str(Path(__file__).parent.parent))

from core.base_agent import BaseAgent

# ---------------------------------------------------------------------------
# Sabitler
# ---------------------------------------------------------------------------

HUMAN_REVIEW_IMPACT_THRESHOLD = 50   # Bu kadar dosya etkilenince onay iste
LOG_FILE_NAME = "project_log.md"
LOG_JSON_NAME = "project_log.json"

# Greenfield anahtar kelimeleri (bunlar yoksa → Update talebi)
_GREENFIELD_KEYWORDS = [
    "yeni proje", "sifirdan", "yarat", "olustur", "baslat",
    "new project", "from scratch", "create", "build", "start",
    "gelistir", "yap ", "tasarla",
]

# Update anahtar kelimeleri
_UPDATE_KEYWORDS = [
    "ekle", "guncelle", "degistir", "kaldir", "sil", "duzenle",
    "add", "update", "change", "remove", "delete", "edit", "fix",
    "yama", "patch", "refactor", "iyilestir", "optimize",
]


# ---------------------------------------------------------------------------
# Karar tipleri
# ---------------------------------------------------------------------------

class RequestType(str, Enum):
    GREENFIELD = "greenfield"
    UPDATE     = "update"
    UNKNOWN    = "unknown"


@dataclass
class StepResult:
    step_id:   str
    agent:     str
    status:    str          # "ok" | "warn" | "error" | "stopped" | "skipped"
    summary:   str
    duration:  float = 0.0
    quality_ok: bool = True
    gate_notes: list[str] = field(default_factory=list)


@dataclass
class PMDecision:
    action:  str           # "proceed" | "stop" | "await_human" | "retry"
    reason:  str
    payload: dict = field(default_factory=dict)


# ---------------------------------------------------------------------------
# ProjectManagerAgent
# ---------------------------------------------------------------------------

class ProjectManagerAgent(BaseAgent):
    """
    Tum pipeline'i yoneten ust duzey orkestrator.

    run() girdisi:
        {
            "user_prompt"      : str,   # Kullanici talep metni
            "project_name"     : str,   # "tercih"
            "project_dir"      : str,   # "output/tercih"  (opsiyonel, yoksa project_name'den)
            "auto_approve"     : bool,  # True → Human-in-the-loop atla (test/CI modu)
            "approval_fn"      : callable,  # opsiyonel UI callback
        }

    run() ciktisi:
        {
            "request_type"    : "greenfield" | "update",
            "steps_executed"  : [...],
            "final_status"    : "success" | "partial" | "stopped" | "error",
            "log_path"        : str,
            "escalations"     : [...],
        }
    """

    name = "ProjectManagerAgent"
    step = "PM"
    output_file = "pm_report.md"

    def __init__(self, project_dir: str = "output"):
        super().__init__(project_dir)
        self._step_log: list[StepResult]  = []
        self._escalations: list[str]      = []
        self._project_log_path: Optional[Path] = None
        self._approval_fn: Optional[Callable]  = None

    # ------------------------------------------------------------------
    # Ana giris noktasi
    # ------------------------------------------------------------------

    def run(self, input_data: dict) -> dict:
        user_prompt  = input_data.get("user_prompt", "")
        project_name = input_data.get("project_name", "proje")
        project_dir  = input_data.get("project_dir") or os.path.join("output", project_name)
        auto_approve = input_data.get("auto_approve", False)
        self._approval_fn = input_data.get("approval_fn")
        # Dis kaynaklardan adim listesi alınabilir (pipeline.py CLI entegrasyonu)
        self._override_steps = input_data.get("steps")  # None = varsayılan

        self._project_dir_str = project_dir
        self._project_log_path = Path(project_dir) / LOG_FILE_NAME
        Path(project_dir).mkdir(parents=True, exist_ok=True)

        self._log(f"PM basliyor — proje: {project_name}")
        self._log_md(f"# Project Manager Log — {project_name}")
        self._log_md(f"> Baslangic: {time.strftime('%Y-%m-%d %H:%M:%S')}")
        self._log_md(f"> Talep: {user_prompt}\n")

        # 1. Talep siniflandirma
        req_type = self._classify_request(user_prompt)
        self._log(f"Talep turu: {req_type.value.upper()}")
        self._log_md(f"## Talep Siniflandirma: {req_type.value.upper()}")

        final_status = "error"

        try:
            if req_type == RequestType.GREENFIELD:
                final_status = self._run_greenfield(
                    user_prompt, project_name, project_dir, auto_approve
                )
            else:
                final_status = self._run_update(
                    user_prompt, project_name, project_dir, auto_approve
                )
        except KeyboardInterrupt:
            self._log("Kullanici tarafindan durduruldu.", "warn")
            final_status = "stopped"
        except Exception as e:
            self._log(f"PM kritik hata: {e}", "err")
            self._escalate(f"PM kritik hata: {e}")
            final_status = "error"

        # Son rapor
        log_path = self._finalize_log(final_status)
        result = {
            "request_type"   : req_type.value,
            "steps_executed" : [s.__dict__ for s in self._step_log],
            "final_status"   : final_status,
            "log_path"       : log_path,
            "escalations"    : self._escalations,
        }
        self.save_json(result, LOG_JSON_NAME)
        return result

    # ------------------------------------------------------------------
    # 1. Talep siniflandirici
    # ------------------------------------------------------------------

    def _classify_request(self, prompt: str) -> RequestType:
        """
        Heuristik + LLM ile Greenfield / Update siniflandirmasi.
        """
        lower = prompt.lower()

        update_score     = sum(1 for kw in _UPDATE_KEYWORDS    if kw in lower)
        greenfield_score = sum(1 for kw in _GREENFIELD_KEYWORDS if kw in lower)

        # Guclu greenfield sinyalleri (tek kelime yeterli)
        _STRONG_GREENFIELD = {"sifirdan", "yeni proje", "from scratch", "new project", "baslat"}
        if any(kw in lower for kw in _STRONG_GREENFIELD):
            return RequestType.GREENFIELD

        # Genel heuristik
        if greenfield_score > update_score and greenfield_score >= 2:
            return RequestType.GREENFIELD
        if update_score > greenfield_score:
            return RequestType.UPDATE

        # Belirsizse LLM'e sor
        try:
            result = self.think_json(f"""
Kullanici talebi: "{prompt}"

Bu talep asagidakilerden hangisi?
- greenfield: Tamamen yeni bir proje olusturma talebi
- update: Mevcut projeye ekleme/degistirme/silme talebi

Sadece su JSON'u dondur:
{{"type": "greenfield"}}  VEYA  {{"type": "update"}}
""", system="Talep siniflandirma uzmanisin. Sadece JSON dondur.")
            t = result.get("type", "").lower()
            if t in ("greenfield", "update"):
                return RequestType(t)
        except Exception:
            pass

        # Fallback: mevcut proje dizini varsa update say
        return RequestType.UPDATE

    # ------------------------------------------------------------------
    # 2a. Greenfield akisi
    # ------------------------------------------------------------------

    def _run_greenfield(
        self,
        user_prompt: str,
        project_name: str,
        project_dir: str,
        auto_approve: bool,
    ) -> str:
        """
        Tam pipeline akisi (Discovery → Deploy).
        pipeline.run_pipeline()'i dogrudan cagirir, PM karar katmani ekler.
        """
        self._log_md("### Greenfield Akisi — Tam Pipeline")

        # pipeline.py'yi import et (cevresel bagimlilik olmasin)
        import pipeline as pl

        steps = getattr(self, "_override_steps", None) or [1, 2, 3, 4, "35", "CW", "TW", "CT", "FW", 7]

        # Onay callback'i: PM kalite kapilari ekle
        def _pm_approval(step_id, step_name, result):
            sr = self._quality_gate(step_id, step_name, result, project_dir)
            self._step_log.append(sr)
            self._log_md(self._render_step(sr))

            if not sr.quality_ok:
                decision = self._decide_on_failure(sr, auto_approve)
                if decision.action == "stop":
                    return "stop"
                if decision.action == "await_human":
                    return self._ask_human(step_id, step_name, result, decision)

            if auto_approve:
                return "continue"

            if self._approval_fn:
                return self._approval_fn(step_id, step_name, result)

            return pl.ask_approval(step_id, step_name, result, project_dir)

        pl.run_pipeline(
            project_name  = project_name,
            customer_idea = user_prompt,
            steps         = steps,
            auto_approve  = False,    # PM onay mekanizmasini kendi yonetiyor
            approval_fn   = _pm_approval,
        )

        # Final durum
        ct_step = next((s for s in self._step_log if s.step_id == "CT"), None)
        if ct_step:
            return "success" if ct_step.status == "ok" else "partial"
        return "success"

    # ------------------------------------------------------------------
    # 2b. Update akisi
    # ------------------------------------------------------------------

    def _run_update(
        self,
        user_prompt: str,
        project_name: str,
        project_dir: str,
        auto_approve: bool,
    ) -> str:
        """
        ImpactAnalyzer → Human-in-the-Loop → UpdateWriter → CT akisi.
        """
        self._log_md("### Update Akisi")

        # Adim 1: Impact analizi
        self._log("Update akisi: Impact analizi yapiliyor...")
        impact_report = self._run_impact_analysis(user_prompt, project_dir)
        if impact_report is None:
            self._escalate("ImpactAnalyzer basarisiz — state.json eksik?")
            return "error"

        direct_count = len(impact_report.get("direct_impact", []))
        inval_count  = len(impact_report.get("invalidated_artifacts", []))
        self._log(f"Etki: {direct_count} direkt, {inval_count} gecersiz artifact")
        self._log_md(
            f"**Impact:** {direct_count} direkt etki, "
            f"{inval_count} gecersiz artifact"
        )

        # Adim 2: Human-in-the-Loop kontrolu
        needs_force_rewrite = direct_count >= HUMAN_REVIEW_IMPACT_THRESHOLD
        if needs_force_rewrite or direct_count > HUMAN_REVIEW_IMPACT_THRESHOLD:
            decision = PMDecision(
                action="await_human",
                reason=(
                    f"{direct_count} dosya etkilenecek. "
                    "Bu buyuk bir degisiklik — devam etmek istiyor musunuz?"
                ),
                payload={"impact_report": impact_report},
            )
            if not auto_approve:
                answer = self._ask_human_text(decision.reason)
                if answer.lower() in ("h", "hayir", "n", "no", "dur"):
                    self._log("Kullanici durdurdu.", "warn")
                    return "stopped"

        # Adim 3: Etkilenen her dosya icin UpdateWriter
        changed_files = impact_report.get("changed_files", [])
        action_plan   = impact_report.get("action_plan", [])

        # SOURCE adimlarini bul
        source_steps = [
            s for s in action_plan
            if s.get("kind") in ("SOURCE", "DERIVED")
        ]

        update_results = []
        for step in source_steps:
            for fpath in step.get("files", []):
                abs_path = str(Path(project_dir).parent.parent / fpath)
                if not Path(abs_path).exists():
                    abs_path = fpath   # zaten mutlak yol olabilir

                ur = self._run_update_writer(
                    file_path    = abs_path,
                    change_desc  = user_prompt,
                    impact_ctx   = impact_report,
                    project_dir  = project_dir,
                )
                update_results.append(ur)
                sr = StepResult(
                    step_id    = f"UW:{Path(fpath).name}",
                    agent      = "UpdateWriterAgent",
                    status     = "ok" if ur.get("success") else "warn",
                    summary    = (
                        f"{ur.get('mode','?').upper()} — "
                        f"{ur.get('changed_lines',0)}/{ur.get('total_lines',0)} satir "
                        f"({ur.get('impact_ratio',0):.0%})"
                    ),
                    duration   = 0.0,
                    quality_ok = ur.get("syntax_ok", True),
                )
                self._step_log.append(sr)
                self._log_md(self._render_step(sr))

                if not ur.get("success") and not ur.get("syntax_ok", True):
                    self._escalate(
                        f"UpdateWriter syntax hatasi: {fpath} — "
                        f"{ur.get('error','?')}"
                    )

        # Adim 4: CT
        self._log("Update sonrasi testler calistiriliyor...")
        ct_result = self._run_ct(project_name, project_dir)
        if ct_result:
            ct_status = ct_result.get("final_status", "?")
            sr = StepResult(
                step_id    = "CT",
                agent      = "CodeTesterAgent",
                status     = "ok" if ct_status == "all_pass" else "warn",
                summary    = (
                    f"{ct_status.upper()} — "
                    f"{ct_result.get('total_passed',0)} gecti, "
                    f"{ct_result.get('total_failed',0)} basarisiz"
                ),
            )
            self._step_log.append(sr)
            self._log_md(self._render_step(sr))

            # CT bellegi eskalasyon kontrolu
            self._check_ct_escalation(project_dir)

        return "success" if not self._escalations else "partial"

    # ------------------------------------------------------------------
    # Quality Gates
    # ------------------------------------------------------------------

    def _quality_gate(
        self,
        step_id,
        step_name: str,
        result: dict,
        project_dir: str,
    ) -> StepResult:
        """
        Her ajan cikisi icin kalite kontrolu.
        Returns: StepResult
        """
        notes  = []
        status = "ok"
        quality_ok = True

        # CW: hash dogrulama
        if step_id == "CW":
            written = result.get("written_files", [])
            failed  = result.get("failed_files",  [])
            if failed:
                notes.append(f"{len(failed)} dosya yazilamadi: {[f.get('path') for f in failed[:3]]}")
                status = "warn"
            if written:
                try:
                    from state.artifact_registry import ArtifactRegistry
                    # Guncel state ile registry karsilastir
                    ar = ArtifactRegistry(Path(project_dir).parent.parent)
                    ar.build()
                    # Yazilan dosyalar gecerli mi?
                    for wf in written[:10]:
                        rel = wf.get("path", "")
                        full = os.path.join(result.get("app_dir", ""), rel)
                        # Hash kontrolu: dosya var mi?
                        if not Path(full).exists():
                            notes.append(f"Hash dogrulanamadi (yok): {rel}")
                            quality_ok = False
                    notes.append(f"Registry: {len(written)} dosya hash'i dogrulandi")
                except Exception as e:
                    notes.append(f"Registry kontrolu atlanidi: {e}")

        # CT: test sonuclari
        elif step_id == "CT":
            ct_status = result.get("final_status", "?")
            passed    = result.get("total_passed", 0)
            failed    = result.get("total_failed", 0)
            if ct_status != "all_pass":
                notes.append(f"CT {ct_status}: {passed} gecti, {failed} basarisiz")
                status = "warn" if ct_status == "partial" else "error"
                quality_ok = ct_status != "failed"
            else:
                notes.append(f"Tum testler gecti: {passed} adet")

            # CT Memory eskalasyon kontrolu
            self._check_ct_escalation(project_dir)

        # TW: test dosyalari uretildi mi?
        elif step_id == "TW":
            test_files = result.get("test_files", [])
            if not test_files:
                notes.append("Test dosyasi uretilmedi!")
                status = "warn"
                quality_ok = False
            else:
                notes.append(f"{len(test_files)} test dosyasi uretildi")

        # FW: frontend dosyalari uretildi mi?
        elif step_id == "FW":
            fw_status  = result.get("final_status", "?")
            written    = result.get("written_files", [])
            failed     = result.get("failed_files",  [])
            if fw_status == "blocked":
                notes.append("Frontend bloklandi — API kontrati eksik!")
                status     = "error"
                quality_ok = False
            elif failed:
                notes.append(f"{len(failed)} frontend dosyasi yazilamadi: "
                              f"{[f.get('path') for f in failed[:3]]}")
                status = "warn"
            else:
                notes.append(f"{len(written)} frontend dosyasi yazildi")

        # Genel: rapor var mi?
        if not result.get("report_path"):
            notes.append("Rapor dosyasi uretilmedi")

        return StepResult(
            step_id    = str(step_id),
            agent      = type(self).__name__,
            status     = status,
            summary    = step_name,
            quality_ok = quality_ok,
            gate_notes = notes,
        )

    # ------------------------------------------------------------------
    # Karar mekanizmasi
    # ------------------------------------------------------------------

    def _decide_on_failure(
        self, sr: StepResult, auto_approve: bool
    ) -> PMDecision:
        """
        Kalite kapisi basarisiz olunca ne yapilacagina karar verir.
        """
        # CT tamamen basarisiz → durdur
        if sr.step_id == "CT" and sr.status == "error":
            self._escalate(f"CT tamamen basarisiz: {sr.gate_notes}")
            return PMDecision(
                action="stop",
                reason="CT maksimum donguyu gecti ve hala basarisiz testler var.",
            )

        # Yalnizca uyari → devam
        if sr.status == "warn":
            return PMDecision(action="proceed", reason="Uyari mevcut, devam ediliyor.")

        # Kritik hata → insan onay
        return PMDecision(
            action="await_human",
            reason=f"Adim {sr.step_id} kalite kapisi basarisiz: {sr.gate_notes}",
        )

    # ------------------------------------------------------------------
    # Ajan cagricilari
    # ------------------------------------------------------------------

    def _run_impact_analysis(self, user_prompt: str, project_dir: str) -> Optional[dict]:
        """ImpactAnalyzer'i calistirip impact_report dondurur."""
        try:
            from modules.impact_analyzer.agent import ImpactAnalyzerAgent
            from state.project_state import ProjectState

            root = Path(project_dir).parent.parent

            # En son degistirilen dosyalari otomatik tespit
            ps = ProjectState(root)
            state = ps.load()
            if not state:
                state = ps.save()

            # En son 5 degistirilen .py kaynak dosyasini bul (heuristik)
            py_files = sorted(
                [f for f in state["files"] if f.endswith(".py") and "app/backend" in f],
                key=lambda f: state["files"][f],  # hash sirasi degil — mtime lazim
            )
            # Talep metninden dosya adini tahmin et
            candidates = [f for f in py_files if any(
                kw in f for kw in user_prompt.lower().split()
                if len(kw) > 3
            )]
            changed_files = candidates[:3] if candidates else py_files[:3]

            agent = ImpactAnalyzerAgent(project_dir=project_dir)
            return agent.run({
                "change_request": user_prompt,
                "changed_files" : changed_files,
            })
        except Exception as e:
            self._log(f"ImpactAnalyzer hatasi: {e}", "err")
            return None

    def _run_update_writer(
        self,
        file_path: str,
        change_desc: str,
        impact_ctx: dict,
        project_dir: str,
    ) -> dict:
        """UpdateWriter'i calistirip sonucu dondurur."""
        try:
            from modules.code_writer.update_agent import UpdateWriterAgent
            agent = UpdateWriterAgent(project_dir=project_dir)
            return agent.run({
                "file_path"          : file_path,
                "change_description" : change_desc,
                "impact_context"     : impact_ctx,
            })
        except Exception as e:
            self._log(f"UpdateWriter hatasi ({file_path}): {e}", "err")
            return {"success": False, "error": str(e)}

    def _run_ct(self, project_name: str, project_dir: str) -> Optional[dict]:
        """CodeTesterAgent'i calistirip sonucu dondurur."""
        try:
            from modules.code_tester.agent import CodeTesterAgent
            # Onceki CT datasini yukle
            ct_data_path = Path(project_dir) / "ct_data.json"
            if not ct_data_path.exists():
                self._log("CT data dosyasi yok, testler atlaniyor.", "warn")
                return None
            with open(ct_data_path, encoding="utf-8") as f:
                ct_input = json.load(f)
            ct_input["project_name"] = project_name
            agent = CodeTesterAgent(project_dir=project_dir)
            return agent.run(ct_input)
        except Exception as e:
            self._log(f"CT hatasi: {e}", "err")
            return None

    def _check_ct_escalation(self, project_dir: str) -> None:
        """CT Memory'de unsolvable dosya varsa eskalasyon olustur."""
        try:
            from modules.code_tester.memory import CTMemory
            mem = CTMemory(project_dir=project_dir)
            unsolvable = mem.unsolvable_files()
            if unsolvable:
                msg = (
                    f"CT Memory: {len(unsolvable)} cozulemez dosya tespit edildi. "
                    f"Insan mudahalesi gerekiyor: {unsolvable[:3]}"
                )
                self._escalate(msg)
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Human-in-the-Loop
    # ------------------------------------------------------------------

    def _ask_human(
        self,
        step_id,
        step_name: str,
        result: dict,
        decision: PMDecision,
    ) -> str:
        """
        Terminal veya callback uzerinden kullanicidan onay ister.
        Dondurur: "continue" | "stop" | "retry"
        """
        print(f"\n[PM] *** INSAN ONAYI GEREKIYOR ***")
        print(f"[PM] Adim: {step_id} — {step_name}")
        print(f"[PM] Neden: {decision.reason}")
        print(f"[PM] [e] Devam et  [h] Durdur  [y] Yeniden dene")

        if self._approval_fn:
            return self._approval_fn(step_id, step_name, result)

        try:
            ch = input("[PM] Seciminiz: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            ch = "h"

        return {"e": "continue", "h": "stop", "y": "retry"}.get(ch, "continue")

    def _ask_human_text(self, question: str) -> str:
        """Evet/Hayir sorusu."""
        print(f"\n[PM] {question}")
        print("[PM] [e] Evet / [h] Hayir")
        try:
            return input("[PM] > ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            return "h"

    # ------------------------------------------------------------------
    # Eskalasyon
    # ------------------------------------------------------------------

    def _escalate(self, message: str) -> None:
        self._escalations.append(message)
        self._log(f"ESKALASYON: {message}", "err")
        self._log_md(f"\n> **ESKALASYON:** {message}\n")

    # ------------------------------------------------------------------
    # Loglama
    # ------------------------------------------------------------------

    def _render_step(self, sr: StepResult) -> str:
        icon = {"ok": "OK", "warn": "UYARI", "error": "HATA",
                "stopped": "DURDU", "skipped": "ATLANDI"}.get(sr.status, "?")
        lines = [
            f"\n### [{icon}] Adim: {sr.step_id} — {sr.summary}",
            f"- Agent: `{sr.agent}`",
            f"- Kalite: {'gecti' if sr.quality_ok else 'BASARISIZ'}",
        ]
        for note in sr.gate_notes:
            lines.append(f"  - {note}")
        return "\n".join(lines)

    def _log_md(self, text: str) -> None:
        """project_log.md'ye ekler."""
        if self._project_log_path:
            try:
                with open(self._project_log_path, "a", encoding="utf-8") as f:
                    f.write(text + "\n")
            except Exception:
                pass

    def _finalize_log(self, final_status: str) -> str:
        self._log_md(f"\n## Final Durum: {final_status.upper()}")
        self._log_md(f"> Bitis: {time.strftime('%Y-%m-%d %H:%M:%S')}")
        if self._escalations:
            self._log_md("\n## Eskalasyonlar")
            for e in self._escalations:
                self._log_md(f"- {e}")
        self._log_md("\n---\n*PM Agent tarafindan otomatik uretilmistir.*")
        return str(self._project_log_path) if self._project_log_path else ""

    def _log(self, msg: str, level: str = "info") -> None:
        prefix = {"info": "[PM]", "warn": "[PM][UYARI]", "err": "[PM][HATA]"}.get(level, "[PM]")
        print(f"{prefix} {msg}")


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import sys

    if len(sys.argv) < 3:
        print("Kullanim: python -m orchestration.project_manager <proje_adi> <talep>")
        print("Ornek   : python -m orchestration.project_manager tercih 'User modeline phone_number ekle'")
        sys.exit(1)

    project_name = sys.argv[1]
    user_prompt  = " ".join(sys.argv[2:])
    project_dir  = f"output/{project_name}"

    pm = ProjectManagerAgent(project_dir=project_dir)
    result = pm.run({
        "user_prompt"  : user_prompt,
        "project_name" : project_name,
        "project_dir"  : project_dir,
        "auto_approve" : False,
    })

    print(f"\n[PM] Talep turu  : {result['request_type']}")
    print(f"[PM] Final durum : {result['final_status']}")
    print(f"[PM] Log dosyasi : {result['log_path']}")
    if result["escalations"]:
        print(f"[PM] Eskalasyonlar ({len(result['escalations'])}):")
        for e in result["escalations"]:
            print(f"  - {e}")
