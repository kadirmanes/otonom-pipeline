"""
PROJE YÖNETİCİSİ (PM) AGENT
==============================
Her pipeline adımının çıktısını değerlendirir.
Kalite skoru üretir ve devam/tekrar/dur kararı verir.
Proje günlüğü (project_log.json) tutar.

Human-in-the-loop kriterleri:
  - CT MAX_CYCLES aşıldı ve hala başarısız testler var
  - Aynı kaynak dosya 3+ kez fix edildi, hata devam ediyor
  - Backend openapi.json üretilemedi (FW başlatılmamalı)
  - Kritik model değişikliği: CT source fix modellerde kolon ekledi/sildi
  - Deploy: production environment değişkenleri eksik

Durum dosyası:
  output/<proje>/project_log.json → [{adım, durum, karar, skor, notlar, zaman}]
"""
import sys
import os
import json
import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

from core.base_agent import BaseAgent

SYSTEM_PROMPT = """Sen deneyimli bir yazılım proje yöneticisisin.
Bir pipeline adımının çıktısını alıyorsun ve şunları yapıyorsun:
1. Çıktının kalitesini 0-100 arası puanlıyorsun
2. Devam edilip edilmeyeceğine karar veriyorsun
3. Sorunları net olarak belirtiyorsun
4. İnsan müdahalesi gereken durumları işaretliyorsun

Her zaman Türkçe yanıt ver. Kararını JSON formatında döndür."""


# Adım bazında minimum kalite eşikleri
QUALITY_THRESHOLDS = {
    1:    60,   # Discovery — esnekbölge
    2:    65,   # Requirements — biraz daha katı
    3:    70,   # Architecture — önemli
    4:    60,   # Sprint
    "35": 75,   # Contract — kritik
    "CW": 70,   # CodeWriter
    "TW": 65,   # TestWriter
    "CT": 50,   # CodeTester — partial pass kabul
    7:    70,   # Deploy
}

# Human-in-the-loop tetikleyicileri
HUMAN_LOOP_TRIGGERS = {
    "CT": [
        lambda r: r.get("total_failed", 0) > 0 and len(r.get("fix_history", [])) >= 9,  # MAX_CYCLES*3
        lambda r: r.get("final_status") == "no_tests",
    ],
    "CW": [
        lambda r: len(r.get("failed_files", [])) > len(r.get("written_files", [])) * 0.3,
    ],
    7: [
        lambda r: not r.get("deploy_files"),
    ],
}


class ProjectManagerAgent(BaseAgent):
    name = "Proje Yöneticisi"
    step = "PM"
    output_file = "pm_report.md"

    def evaluate_step(self, step_id, step_name: str, result: dict) -> dict:
        """
        Bir adım çıktısını değerlendir.

        Returns:
          {
            "decision":     "continue" | "retry" | "human_required",
            "score":        0-100,
            "issues":       [...],
            "suggestions":  [...],
            "human_reason": str | None,
          }
        """
        self._log(f"PM değerlendiriyor: Adım {step_id} — {step_name}")

        # Human-in-the-loop kontrolü (kural bazlı, hızlı)
        human_reason = self._check_human_triggers(step_id, result)
        if human_reason:
            self._log(f"  ⚠ İnsan müdahalesi gerekli: {human_reason}", "warn")
            evaluation = {
                "decision":     "human_required",
                "score":        0,
                "issues":       [human_reason],
                "suggestions":  ["Lütfen durumu manuel inceleyin ve pipeline'a devam kararı verin."],
                "human_reason": human_reason,
            }
            self._log_to_project(step_id, step_name, evaluation)
            return evaluation

        # LLM değerlendirmesi
        summary = self._build_step_summary(step_id, result)
        threshold = QUALITY_THRESHOLDS.get(step_id, 60)

        try:
            evaluation = self.think_json(f"""
Pipeline adımı tamamlandı. Çıktıyı değerlendir.

## Adım: {step_id} — {step_name}
## Minimum Kalite Eşiği: {threshold}/100

## Çıktı Özeti:
{summary}

## Değerlendirme Kriterleri:
- Çıktı beklenen formatta mı?
- Kritik alanlar dolu mu?
- Sonraki adım için yeterli veri üretildi mi?
- Hata veya uyarı var mı?

JSON formatında dön:
{{
  "score": 75,
  "issues": ["Varsa sorunlar listesi"],
  "suggestions": ["İyileştirme önerileri"],
  "decision": "continue"
}}

Karar kuralları:
- score >= {threshold} ve kritik sorun yok → "continue"
- score < {threshold} veya kritik sorun var → "retry"
- score >= {threshold} ama küçük sorunlar var → "continue" (suggestions doldur)
""", system=SYSTEM_PROMPT)
        except Exception as e:
            self._log(f"  PM LLM hatası: {e}, varsayılan devam kararı.", "warn")
            evaluation = {
                "decision":    "continue",
                "score":       70,
                "issues":      [],
                "suggestions": [],
                "human_reason": None,
            }

        evaluation.setdefault("human_reason", None)
        evaluation.setdefault("issues", [])
        evaluation.setdefault("suggestions", [])

        score = evaluation.get("score", 0)
        decision = evaluation.get("decision", "continue")
        self._log(
            f"  Skor: {score}/100 — Karar: {decision.upper()}",
            "ok" if decision == "continue" else "warn"
        )

        self._log_to_project(step_id, step_name, evaluation)
        return evaluation

    def run(self, input_data: dict) -> dict:
        """
        Toplu değerlendirme (pipeline tamamlandıktan sonra özet rapor için).
        input_data: {"results": {step_id: result, ...}, "project_name": str}
        """
        self._section("Proje Yöneticisi — Final Rapor")
        project_name = input_data.get("project_name", "Proje")
        results = input_data.get("results", {})

        evaluations = {}
        for step_id, result in results.items():
            step_name = str(step_id)
            eval_result = self.evaluate_step(step_id, step_name, result)
            evaluations[str(step_id)] = eval_result

        report = self._build_report(project_name, evaluations)
        report_path = self.save_output(report)

        return {
            "project_name": project_name,
            "evaluations":  evaluations,
            "report_path":  report_path,
        }

    # ── Yardımcı Metodlar ────────────────────────────────────────────────────

    def _check_human_triggers(self, step_id, result: dict) -> str | None:
        """Kural bazlı human-in-the-loop kontrolü. Tetiklenirse neden döner."""
        triggers = HUMAN_LOOP_TRIGGERS.get(step_id, [])
        for trigger_fn in triggers:
            try:
                if trigger_fn(result):
                    # Hangi trigger'ın ateşlendiğini anlamlı şekilde açıkla
                    if step_id == "CT":
                        if result.get("total_failed", 0) > 0 and len(result.get("fix_history", [])) >= 9:
                            return (
                                f"CT maksimum düzeltme döngüsüne ulaştı: "
                                f"{result.get('total_failed')} test hala başarısız, "
                                f"{len(result.get('fix_history',[]))} düzeltme denendi."
                            )
                        if result.get("final_status") == "no_tests":
                            return "Test bulunamadı veya hiç test çalışmadı."
                    if step_id == "CW":
                        failed = len(result.get("failed_files", []))
                        written = len(result.get("written_files", []))
                        return f"Kod yazımında yüksek başarısızlık: {failed}/{written+failed} dosya yazılamadı."
                    if step_id == 7:
                        return "Deploy dosyaları üretilemedi."
            except Exception:
                continue
        return None

    def _build_step_summary(self, step_id, result: dict) -> str:
        """Adıma özel kısa özet metni üretir."""
        lines = []
        summaries = {
            1:    [("problem_statement", "Sorun tanımı"), ("target_audience", "Hedef kitle"),
                   ("feasibility", "Fizibilite")],
            2:    [("user_stories", "Kullanıcı hikayeleri"), ("functional_requirements", "Fonksiyonel gereksinimler"),
                   ("mvp_scope", "MVP kapsamı")],
            3:    [("tech_stack", "Tech stack"), ("database_schema", "DB şeması"),
                   ("api_endpoints", "API endpoint'leri")],
            4:    [("sprints", "Sprintler"), ("total_story_points", "Story points")],
            "35": [("model_names", "Model isimleri"), ("file_tree", "Dosya ağacı")],
            "CW": [("written_files", "Yazılan dosyalar"), ("failed_files", "Başarısız dosyalar")],
            "TW": [("test_files", "Test dosyaları"), ("test_scenarios", "Senaryolar")],
            "CT": [("final_status", "Durum"), ("total_passed", "Geçen testler"),
                   ("total_failed", "Başarısız testler"), ("fix_history", "Fix geçmişi")],
            7:    [("deploy_files", "Deploy dosyaları"), ("checklist", "Checklist")],
        }
        for key, label in summaries.get(step_id, []):
            val = result.get(key)
            if val is None:
                lines.append(f"- {label}: YOK")
            elif isinstance(val, list):
                lines.append(f"- {label}: {len(val)} adet")
            elif isinstance(val, dict):
                lines.append(f"- {label}: {list(val.keys())[:5]}")
            else:
                lines.append(f"- {label}: {str(val)[:100]}")
        return "\n".join(lines) if lines else str(result)[:500]

    def _log_to_project(self, step_id, step_name: str, evaluation: dict):
        """Değerlendirmeyi project_log.json'a ekle."""
        log_path = os.path.join(self.project_dir, "project_log.json")
        try:
            if os.path.exists(log_path):
                with open(log_path, encoding="utf-8") as f:
                    log = json.load(f)
            else:
                log = []
        except Exception:
            log = []

        log.append({
            "step_id":      str(step_id),
            "step_name":    step_name,
            "timestamp":    datetime.datetime.now().isoformat(),
            "score":        evaluation.get("score"),
            "decision":     evaluation.get("decision"),
            "issues":       evaluation.get("issues", []),
            "suggestions":  evaluation.get("suggestions", []),
            "human_reason": evaluation.get("human_reason"),
        })

        try:
            with open(log_path, "w", encoding="utf-8") as f:
                json.dump(log, f, ensure_ascii=False, indent=2)
        except Exception as e:
            self._log(f"  project_log.json yazılamadı: {e}", "warn")

    def _build_report(self, project_name: str, evaluations: dict) -> str:
        from core.tools import timestamp, md_header, md_table
        lines = [
            md_header(f"PM Raporu: {project_name}"),
            f"> Oluşturulma: {timestamp()}\n\n",
            "## Adım Değerlendirmeleri\n\n",
        ]
        rows = []
        for step_id, ev in evaluations.items():
            decision_icon = {"continue": "✅", "retry": "🔄", "human_required": "⚠️"}.get(
                ev.get("decision", ""), "❓"
            )
            rows.append([
                str(step_id),
                f"{decision_icon} {ev.get('decision', '?')}",
                str(ev.get("score", "?")),
                "; ".join(ev.get("issues", [])[:2])[:80],
            ])
        lines.append(md_table(["Adım", "Karar", "Skor", "Sorunlar"], rows))
        lines.append("\n---\n*PM Agent tarafından otomatik üretildi.*\n")
        return "".join(lines)
