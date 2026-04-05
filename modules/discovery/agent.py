"""
ADIM 1: KEŞİF & ANALİZ AGENT'I
================================
Müşteri fikrini alır ve şunları üretir:
- Sorun tanımı
- Hedef kitle analizi
- Rakip analizi
- Teknik fizibilite değerlendirmesi
- Keşif raporu (markdown)
"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

from core.base_agent import BaseAgent
from core.tools import md_header, md_section, md_list, md_table, timestamp


SYSTEM_PROMPT = """Sen deneyimli bir yazilim danismanisin ve urun analisti.
Musteri fikirlerini analiz ederek guclu, zayif yonleri, hedef kitleyi ve teknik fizibilitesi hakkinda profesyonel bir keşif raporu uretirsin.
Her zaman Turkce yanitla. Somut ve uygulanabilir analiz yap."""


class DiscoveryAgent(BaseAgent):
    name = "Kesif & Analiz"
    step = 1
    output_file = "01_discovery_report.md"

    def run(self, input_data: dict) -> dict:
        """
        input_data: {
            "project_name": "...",
            "customer_idea": "Müşterinin ham fikri"
        }
        return: {
            "problem_statement": "...",
            "target_audience": [...],
            "competitors": [...],
            "feasibility": {...},
            "report_path": "..."
        }
        """
        self._section("Keşif & Analiz")

        project_name = input_data.get("project_name", "Proje")
        idea = input_data.get("customer_idea", "")

        if not idea:
            raise ValueError("Musteri fikri (customer_idea) bos olamaz")

        # 1. Sorun tanımı
        self._log("Sorun tanimlanıyor...")
        problem = self._analyze_problem(idea)

        # 2. Hedef kitle
        self._log("Hedef kitle analiz ediliyor...")
        audience = self._analyze_audience(idea, problem)

        # 3. Rakip analizi
        self._log("Rakip analizi yapılıyor...")
        competitors = self._analyze_competitors(idea)

        # 4. Fizibilite
        self._log("Teknik fizibilite değerlendiriliyor...")
        feasibility = self._analyze_feasibility(idea, problem)

        # 5. Rapor üret
        self._log("Rapor üretiliyor...", "ok")
        report = self._build_report(
            project_name, idea, problem, audience, competitors, feasibility
        )
        report_path = self.save_output(report)

        result = {
            "project_name": project_name,
            "customer_idea": idea,
            "problem_statement": problem.get("statement", ""),
            "target_audience": audience,
            "competitors": competitors,
            "feasibility": feasibility,
            "report_path": report_path,
        }

        self.save_json(result, "01_discovery_data.json")
        self._log("Keşif tamamlandı!", "ok")
        return result

    # ── Yardımcı ──────────────────────────────────────────────────────────────

    def _extract_list(self, result: dict, key_candidates: list) -> list:
        """Gemini'nin döndürdüğü JSON'dan listeyi çıkar. Birden fazla olası anahtar dener."""
        if not isinstance(result, dict):
            return []
        for key in key_candidates:
            val = result.get(key)
            if isinstance(val, list) and len(val) > 0:
                return val
        for key, val in result.items():
            if isinstance(val, list) and len(val) > 0:
                self._log(f"  Beklenen anahtar bulunamadı, '{key}' kullanılıyor", "warn")
                return val
        return []

    # ── Analiz Metodları ──────────────────────────────────────────────────────

    def _analyze_problem(self, idea: str) -> dict:
        return self.think_json(f"""
Müşteri fikri:
{idea}

Bu fikrin çözdüğü problemi analiz et.

JSON formatında don:
{{
  "statement": "Tek cümlelik sorun tanımı",
  "pain_points": ["acı nokta 1", "acı nokta 2", "acı nokta 3"],
  "current_solutions": ["mevcut çözüm 1", "mevcut çözüm 2"],
  "opportunity": "Bu projenin fırsatı nedir"
}}""", system=SYSTEM_PROMPT)

    def _analyze_audience(self, idea: str, problem: dict) -> list:
        result = self.think_json(f"""
Müşteri fikri:
{idea}

Sorun: {problem.get('statement', '')}

Hedef kitleyi analiz et. EN AZ 3 segment tanımla.

ÖNEMLİ: "segments" anahtarını AYNEN kullan:
{{
  "segments": [
    {{
      "name": "Segment adı",
      "description": "Kim bunlar",
      "needs": ["ihtiyaç 1", "ihtiyaç 2"],
      "size": "Küçük/Orta/Büyük"
    }}
  ]
}}""", system=SYSTEM_PROMPT)
        segments = self._extract_list(result, ["segments", "audience", "target_audience", "data", "items"])
        return segments

    def _analyze_competitors(self, idea: str) -> list:
        result = self.think_json(f"""
Müşteri fikri:
{idea}

Rakip ve alternatif çözümleri analiz et. EN AZ 3 rakip/alternatif tanımla.

ÖNEMLİ: "competitors" anahtarını AYNEN kullan:
{{
  "competitors": [
    {{
      "name": "Rakip adı veya kategori",
      "strengths": ["güçlü yön 1"],
      "weaknesses": ["zayıf yön 1"],
      "our_advantage": "Bizim avantajımız"
    }}
  ]
}}""", system=SYSTEM_PROMPT)
        return self._extract_list(result, ["competitors", "alternatives", "data", "items"])

    def _analyze_feasibility(self, idea: str, problem: dict) -> dict:
        return self.think_json(f"""
Müşteri fikri:
{idea}

Sorun: {problem.get('statement', '')}

Teknik ve iş fizibilitesini değerlendir.

JSON formatında don:
{{
  "technical_complexity": "Düşük/Orta/Yüksek",
  "estimated_duration": "Tahmini süre (örn: 2-3 ay)",
  "risks": [
    {{"risk": "Risk adı", "level": "Düşük/Orta/Yüksek", "mitigation": "Önlem"}}
  ],
  "recommended_tech": ["teknoloji 1", "teknoloji 2"],
  "verdict": "GO/NO-GO/CONDITIONAL",
  "verdict_reason": "Neden bu karar"
}}""", system=SYSTEM_PROMPT)

    # ── Rapor Üretici ────────────────────────────────────────────────────────

    def _build_report(self, project_name, idea, problem, audience, competitors, feasibility) -> str:
        verdict = feasibility.get("verdict", "N/A")
        verdict_emoji = {"GO": "✅", "NO-GO": "❌", "CONDITIONAL": "⚠️"}.get(verdict, "❓")

        lines = [
            md_header(f"Keşif & Analiz Raporu: {project_name}"),
            f"> Oluşturulma: {timestamp()}\n",

            md_section("Müşteri Fikri", f"_{idea}_"),

            "## Sorun Tanımı\n\n",
            f"**{problem.get('statement', '')}**\n",
            "\n### Acı Noktaları\n",
            md_list(problem.get("pain_points", [])),
            "\n### Mevcut Çözümler\n",
            md_list(problem.get("current_solutions", [])),
            f"\n**Fırsat:** {problem.get('opportunity', '')}\n",

            "\n## Hedef Kitle\n\n",
        ]

        for seg in audience:
            lines.append(f"\n#### {seg.get('name','')}\n")
            lines.append(f"{seg.get('description','')}  *(Pazar büyüklüğü: {seg.get('size','')})*\n")
            lines.append(f"**İhtiyaçlar:** {', '.join(seg.get('needs', []))}\n")

        lines.append("\n## Rakip Analizi\n\n")
        if competitors:
            rows = []
            for c in competitors:
                rows.append([
                    c.get("name", ""),
                    ", ".join(c.get("strengths", [])),
                    ", ".join(c.get("weaknesses", [])),
                    c.get("our_advantage", "")
                ])
            lines.append(md_table(
                ["Rakip", "Güçlü Yanları", "Zayıf Yanları", "Bizim Avantajımız"],
                rows
            ))

        lines += [
            "\n## Teknik Fizibilite\n\n",
            f"- **Karmaşıklık:** {feasibility.get('technical_complexity', '')}\n",
            f"- **Tahmini Süre:** {feasibility.get('estimated_duration', '')}\n",
            f"- **Önerilen Teknolojiler:** {', '.join(feasibility.get('recommended_tech', []))}\n",
            "\n### Riskler\n",
        ]

        for risk in feasibility.get("risks", []):
            lines.append(
                f"- **{risk.get('risk','')}** *(Seviye: {risk.get('level','')})*"
                f" → {risk.get('mitigation','')}\n"
            )

        lines += [
            f"\n## Karar: {verdict_emoji} {verdict}\n",
            f"{feasibility.get('verdict_reason', '')}\n",
            "\n---\n",
            f"*Bu rapor AI tarafından otomatik üretilmiştir. Adım 1/7*\n"
        ]

        return "".join(lines)
