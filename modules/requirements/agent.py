"""
ADIM 2: GEREKSİNİM & PRD AGENT'I
===================================
Discovery raporunu alır ve şunları üretir:
- Kullanıcı hikayeleri (User Stories)
- Fonksiyonel gereksinimler
- Fonksiyonel olmayan gereksinimler
- MVP kapsamı
- PRD raporu (markdown)
"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

from core.base_agent import BaseAgent
from core.tools import md_header, md_section, md_list, md_table, timestamp


SYSTEM_PROMPT = """Sen deneyimli bir ürün yöneticisisin (Product Manager).
Müşteri keşif analizini alarak profesyonel bir PRD (Product Requirements Document) oluşturursun.
Her zaman Türkçe yanıtla. Somut, ölçülebilir ve uygulanabilir gereksinimler yaz."""


class RequirementsAgent(BaseAgent):
    name = "Gereksinim & PRD"
    step = 2
    output_file = "02_requirements_prd.md"

    def run(self, input_data: dict) -> dict:
        """
        input_data: Discovery Agent'ın çıktısı
        return: {
            "user_stories": [...],
            "functional_requirements": [...],
            "non_functional_requirements": [...],
            "mvp_scope": {...},
            "report_path": "..."
        }
        """
        self._section("Gereksinim & PRD")

        project_name = input_data.get("project_name", "Proje")
        idea = input_data.get("customer_idea", "")
        problem = input_data.get("problem_statement", "")
        audience = input_data.get("target_audience", [])
        feasibility = input_data.get("feasibility", {})

        # 1. Kullanıcı hikayeleri
        self._log("Kullanıcı hikayeleri oluşturuluyor...")
        user_stories = self._generate_user_stories(idea, problem, audience)

        # 2. Fonksiyonel gereksinimler
        self._log("Fonksiyonel gereksinimler belirleniyor...")
        functional = self._define_functional_requirements(idea, user_stories)

        # Doğrulama: boş sonuçları logla
        self._log(f"  → user_stories: {len(user_stories)} adet", "ok" if user_stories else "err")
        self._log(f"  → functional_requirements: {len(functional)} adet", "ok" if functional else "err")

        # 3. Fonksiyonel olmayan gereksinimler
        self._log("Fonksiyonel olmayan gereksinimler belirleniyor...")
        non_functional = self._define_non_functional_requirements(idea, feasibility)

        # 4. MVP kapsamı
        self._log("MVP kapsamı belirleniyor...")
        mvp = self._define_mvp_scope(functional, feasibility, idea)

        # 5. Rapor üret
        self._log("PRD raporu üretiliyor...", "ok")
        report = self._build_report(
            project_name, problem, user_stories, functional, non_functional, mvp
        )
        report_path = self.save_output(report)

        result = {
            "project_name": project_name,
            "customer_idea": idea,
            "problem_statement": problem,
            "user_stories": user_stories,
            "functional_requirements": functional,
            "non_functional_requirements": non_functional,
            "mvp_scope": mvp,
            "report_path": report_path,
        }

        self.save_json(result, "02_requirements_data.json")
        self._log("Gereksinim analizi tamamlandı!", "ok")
        return result

    # ── Yardımcı ──────────────────────────────────────────────────────────────

    def _extract_list(self, result: dict, key_candidates: list) -> list:
        """Gemini'nin döndürdüğü JSON'dan listeyi çıkar. Birden fazla olası anahtar dener."""
        if not isinstance(result, dict):
            return []
        # 1. Bilinen anahtar adlarını dene
        for key in key_candidates:
            val = result.get(key)
            if isinstance(val, list) and len(val) > 0:
                return val
        # 2. Dict içindeki ilk list değerini bul (fallback)
        for key, val in result.items():
            if isinstance(val, list) and len(val) > 0:
                self._log(f"  Beklenen anahtar bulunamadı, '{key}' kullanılıyor", "warn")
                return val
        return []

    # ── Analiz Metodları ──────────────────────────────────────────────────────

    def _generate_user_stories(self, idea: str, problem: str, audience: list) -> list:
        audience_names = ", ".join([a.get("name", "") for a in audience]) if audience else "genel kullanıcılar"
        result = self.think_json(f"""
Müşteri fikri:
{idea}

Sorun: {problem}

Hedef kitle: {audience_names}

Bu proje için EN AZ 5 adet kullanıcı hikayesi (User Stories) oluştur.
Her hikaye "Bir [kullanıcı türü] olarak, [hedef] için [eylem] yapmak istiyorum" formatında olsun.

ÖNEMLİ: Yanıtını MUTLAKA aşağıdaki formatta dön. "stories" anahtarını AYNEN kullan:
{{
  "stories": [
    {{
      "id": "US-001",
      "role": "Kullanıcı rolü",
      "action": "Yapmak istediği eylem",
      "benefit": "Sağladığı fayda",
      "priority": "Yüksek/Orta/Düşük",
      "acceptance_criteria": ["Kabul kriteri 1", "Kabul kriteri 2"]
    }}
  ]
}}""", system=SYSTEM_PROMPT)
        stories = self._extract_list(result, ["stories", "user_stories", "data", "items", "hikayeler"])
        if not stories:
            self._log("UYARI: Kullanıcı hikayeleri boş döndü, tekrar deneniyor...", "warn")
            result = self.think_json(f"""
Aşağıdaki proje için EN AZ 5 kullanıcı hikayesi yaz.

Proje: {idea}
Problem: {problem}
Hedef kitle: {audience_names}

SADECE şu formatta JSON dön, başka hiçbir şey yazma:
{{
  "stories": [
    {{"id": "US-001", "role": "rol", "action": "eylem", "benefit": "fayda", "priority": "Yüksek", "acceptance_criteria": ["kriter1"]}}
  ]
}}""", system=SYSTEM_PROMPT)
            stories = self._extract_list(result, ["stories", "user_stories", "data", "items"])
        if stories:
            self._log(f"{len(stories)} kullanıcı hikayesi oluşturuldu.", "ok")
        else:
            self._log("HATA: Kullanıcı hikayeleri oluşturulamadı!", "err")
        return stories

    def _define_functional_requirements(self, idea: str, stories: list) -> list:
        story_list = "\n".join([f"- {s.get('role','')}: {s.get('action','')} → {s.get('benefit','')}" for s in stories[:10]])
        if not story_list:
            story_list = "(Kullanıcı hikayeleri boş — doğrudan proje fikrinden çıkar)"

        domain_constraints = self._extract_domain_constraints(idea)

        result = self.think_json(f"""
Müşteri fikri:
{idea}

Kullanıcı hikayeleri:
{story_list}

{domain_constraints}

Bu projenin fonksiyonel gereksinimlerini belirle. EN AZ 6 gereksinim olsun. Her gereksinim bir özellik/modül olsun.
Yukarıdaki teknik kısıtlar varsa, bunları description alanında açıkça yansıt.

ÖNEMLİ: Yanıtını MUTLAKA aşağıdaki formatta dön. "requirements" anahtarını AYNEN kullan:
{{
  "requirements": [
    {{
      "id": "FR-001",
      "module": "Modül adı",
      "title": "Gereksinim başlığı",
      "description": "Detaylı açıklama — teknik kısıtları içersin",
      "priority": "Yüksek/Orta/Düşük",
      "complexity": "Basit/Orta/Karmaşık"
    }}
  ]
}}""", system=SYSTEM_PROMPT)
        reqs = self._extract_list(result, ["requirements", "functional_requirements", "data", "items", "gereksinimler"])
        if not reqs:
            self._log("UYARI: Fonksiyonel gereksinimler boş döndü, tekrar deneniyor...", "warn")
            result = self.think_json(f"""
Aşağıdaki proje için EN AZ 6 fonksiyonel gereksinim yaz.

Proje: {idea}

SADECE şu formatta JSON dön:
{{
  "requirements": [
    {{"id": "FR-001", "module": "modül", "title": "başlık", "description": "açıklama", "priority": "Yüksek", "complexity": "Orta"}}
  ]
}}""", system=SYSTEM_PROMPT)
            reqs = self._extract_list(result, ["requirements", "functional_requirements", "data", "items"])
        if reqs:
            self._log(f"{len(reqs)} fonksiyonel gereksinim belirlendi.", "ok")
        else:
            self._log("HATA: Fonksiyonel gereksinimler oluşturulamadı!", "err")
        return reqs

    def _enforce_domain_requirements(self, idea: str, functional: list) -> list:
        """
        LLM'in ürettiği FR listesine domain'e özgü kritik FR'ları garantiler.
        Mevcut FR'larda varsa günceller, yoksa ekler.
        """
        idea_lower = idea.lower()
        is_yks = any(k in idea_lower for k in [
            "tyt", "ayt", "yks", "üniversite", "universite",
            "tercih", "bölüm", "bolum", "puan türü", "puan turu"
        ])
        if not is_yks:
            return functional

        # Zorunlu YKS FR tanımları
        required_frs = {
            "FR-001": {
                "id": "FR-001",
                "module": "Puan Hesaplama",
                "title": "TYT/AYT Net Girişi ve Puan Türü Hesaplama",
                "description": (
                    "Kullanıcının TYT ve AYT sınavlarındaki her ders için doğru ve yanlış sayılarını "
                    "girmesine olanak tanır. Validasyon: her alan 0-40 arası tam sayı; negatif veya limit "
                    "aşımı durumunda HTTP 422 hatası döner. Hesaplama: Net = (Doğru × 1.0) - (Yanlış × 0.25); "
                    "ÖSYM ağırlık katsayıları ile SAY/EA/SÖZ/DİL ham puanları hesaplanır. "
                    "İsteğe bağlı OBP (Ortaöğretim Başarı Puanı) girişiyle: "
                    "Yerleştirme Puanı = Ham Puan + (0.12 × OBP). "
                    "Ham puan ve yerleştirme puanı ayrı ayrı gösterilir. "
                    "Katsayı tablosu utils/score_calculator.py içinde sabit olarak tanımlıdır."
                ),
                "priority": "Yüksek",
                "complexity": "Orta"
            },
            "FR-003": {
                "id": "FR-003",
                "module": "Öneri Motoru",
                "title": "Hibrit Öneri Motoru: Kural Tabanlı Filtreleme + LLM Gerekçelendirme",
                "description": (
                    "3 aşamalı hibrit mimariyle çalışır. "
                    "Adım 1 (PostgreSQL filtresi): puan_turu eşleşmesi, taban_puan ±%%5 tolerans, "
                    "şehir, universite_turu, burs_orani, yurt_var_mi kriterleriyle top 40 aday seçilir. "
                    "Adım 2 (Python sıralama): puan_fark_skoru + tercih_uyum_skoru ile top 20 bölüm belirlenir. "
                    "Adım 3 (LLM gerekçe): top 20 bölüm için OpenAI/DashScope API'ye prompt gönderilir, "
                    "her bölüm için 'neden uygun' metni üretilir. "
                    "Tüm akış services/recommendation_service.py içinde orkestre edilir. "
                    "scikit-learn veya vektör DB KULLANILMAZ."
                ),
                "priority": "Yüksek",
                "complexity": "Karmaşık"
            },
            "FR-DATA": {
                "id": "FR-DATA",
                "module": "Veri Yönetimi",
                "title": "Üniversite ve Bölüm Veri Yükleme (Seed)",
                "description": (
                    "MVP'de ÖSYM/YÖK scraping yapılmaz. "
                    "Üniversite ve bölüm verileri data/universities.json ve data/departments.json "
                    "dosyalarından scripts/seed_data.py ile PostgreSQL'e yüklenir. "
                    "Başlangıç seed: en az 50 üniversite, 200+ bölüm; "
                    "taban_puan, bitis_siralama, kontenjan, burs_orani, yurt_var_mi alanlarını içerir. "
                    "Admin yetkisiyle POST /api/v1/admin/seed endpoint'i seed scripti tetikler. "
                    "Otomatik scraping MVP sonrasına ertelenir."
                ),
                "priority": "Yüksek",
                "complexity": "Orta"
            }
        }

        # Mevcut FR'larda FR-001 ve FR-003'ü güncelle, FR-DATA'yı ekle
        existing_ids = {fr.get("id"): i for i, fr in enumerate(functional)}

        for fr_id, fr_data in required_frs.items():
            if fr_id in existing_ids:
                # Mevcut FR'ın description ve title'ını güncelle
                functional[existing_ids[fr_id]]["description"] = fr_data["description"]
                functional[existing_ids[fr_id]]["title"] = fr_data["title"]
                self._log(f"  {fr_id} güncellendi (domain kararları eklendi)", "ok")
            else:
                # Yeni FR olarak ekle
                # FR-DATA için sona ekle; FR-001/003 bulunamadıysa da sona
                functional.append(fr_data)
                self._log(f"  {fr_id} eklendi (domain zorunlu FR)", "ok")

        return functional

    def _extract_domain_constraints(self, idea: str) -> str:
        """
        Proje fikrinden projeye özgü teknik kısıtları çıkarır.
        YKS/tercih projesi tespit edilirse özelleştirilmiş kısıtlar döner.
        """
        idea_lower = idea.lower()
        is_yks = any(k in idea_lower for k in [
            "tyt", "ayt", "yks", "üniversite", "universite",
            "tercih", "bölüm", "bolum", "say", "söz", "puan türü", "puan turu"
        ])

        if not is_yks:
            return ""

        return """## ZORUNLU TEKNİK KISITLAR (bu gereksinimler kesinlikle FR olarak çıkmalı)

### Kısıt 1 — Puan Hesaplama Algoritması Spesifikasyonu
FR olarak şunlar netleşmeli:
- Ham puan hesabı: her ders için (doğru × 1.0) - (yanlış × 0.25) = net
- Puan türü ağırlık katsayıları (SAY/EA/SÖZ/DİL için farklı):
  - SAY: TYT ağırlığı ~%40, AYT(Fen) ağırlığı ~%60
  - EA: TYT ~%40, AYT(Edebiyat+Mat) ~%60
  - SÖZ: TYT ~%40, AYT(Sosyal) ~%60
  - DİL: TYT ~%40, AYT(YDil) ~%60
- OBP (Ortaöğretim Başarı Puanı) katkısı: Yerleştirme Puanı = Ham Puan + (0.12 × OBP)
- Ham puan ≠ yerleştirme puanı — CW bu farkı kod olarak yansıtmalı
- Katsayı tablosu `utils/score_calculator.py` içinde sabit olarak tanımlanacak

### Kısıt 2 — Tercih/Kişilik Soruları Yapısı
FR olarak netleşmeli: sorular statik form mu, dinamik chatbot mu?
- MVP kararı: STATİK FORM (4-6 soru, JSON schema ile tanımlı)
- Sorular: tercih_sehirler (çoklu seçim), universite_turu (devlet/vakıf), burs_tercihi, yurt_tercihi, ilgi_alanlari (opsiyonel)
- Dinamik chatbot akışı MVP sonrasına erteleniyor — LLM orkestrasyon katmanı gerektirdiğinden

### Kısıt 3 — Veri Kaynağı ve Seed Stratejisi
FR olarak netleşmeli:
- MVP'de ÖSYM/YÖK scraping YAPILMAYACAK
- Üniversite/bölüm verileri `data/universities.json` ve `data/departments.json` dosyalarından `scripts/seed_data.py` ile yüklenecek
- Başlangıç seed verisi: en az 50 üniversite, 200+ bölüm, taban puan, sıralama, kontenjan bilgileri
- Veri güncelleme mekanizması (scraping) MVP sonrası ayrı bir sprint olarak planlanacak"""

    def _define_non_functional_requirements(self, idea: str, feasibility: dict) -> list:
        tech_stack = ", ".join(feasibility.get("recommended_tech", [])) if feasibility.get("recommended_tech") else "FastAPI, React, PostgreSQL"
        result = self.think_json(f"""
Müşteri fikri:
{idea}

Önerilen teknolojiler: {tech_stack}

Bu projenin fonksiyonel olmayan gereksinimlerini belirle (performans, güvenlik, ölçeklenebilirlik vb.).

ÖNEMLİ: "requirements" anahtarını AYNEN kullan:
{{
  "requirements": [
    {{
      "category": "Kategori (Performans/Güvenlik/Ölçeklenebilirlik/Kullanılabilirlik/Güvenilirlik)",
      "title": "Gereksinim başlığı",
      "description": "Açıklama",
      "metric": "Ölçülebilir hedef (örn: sayfa yükleme < 2 sn)"
    }}
  ]
}}""", system=SYSTEM_PROMPT)
        return self._extract_list(result, ["requirements", "non_functional_requirements", "data", "items"])

    def _define_mvp_scope(self, functional: list, feasibility: dict, idea: str = "") -> dict:
        fr_list = "\n".join([f"- [{r.get('priority','')}] {r.get('title','')} ({r.get('complexity','')})"
                              for r in functional])
        if not fr_list:
            fr_list = "(Gereksinim listesi boş — doğrudan proje fikrinden çıkar)"
        duration = feasibility.get("estimated_duration", "3-4 ay")
        return self.think_json(f"""
Proje fikri:
{idea}

Fonksiyonel gereksinimler:
{fr_list}

Tahmini süre: {duration}

MVP (Minimum Viable Product) kapsamını belirle. Hangi özellikler ilk sürümde olmalı?

JSON formatında dön:
{{
  "mvp_features": ["Özellik 1", "Özellik 2"],
  "excluded_features": ["Sonraki sürüme kalan özellik 1"],
  "mvp_duration": "Tahmini MVP süresi",
  "success_criteria": ["Başarı kriteri 1", "Başarı kriteri 2"],
  "launch_checklist": ["Lansman öncesi yapılacak 1", "Yapılacak 2"]
}}""", system=SYSTEM_PROMPT)

    # ── Rapor Üretici ────────────────────────────────────────────────────────

    def _build_report(self, project_name, problem, stories, functional, non_functional, mvp) -> str:
        lines = [
            md_header(f"Ürün Gereksinimleri Belgesi (PRD): {project_name}"),
            f"> Oluşturulma: {timestamp()}\n",

            md_section("Sorun Özeti", f"**{problem}**"),

            "## Kullanıcı Hikayeleri\n\n",
        ]

        # Önceliğe göre grupla
        for priority in ["Yüksek", "Orta", "Düşük"]:
            priority_stories = [s for s in stories if s.get("priority") == priority]
            if priority_stories:
                lines.append(f"\n### {priority} Öncelikli\n\n")
                for s in priority_stories:
                    lines.append(f"**{s.get('id','')}** — *{s.get('role','')}* olarak, "
                                  f"**{s.get('benefit','')}** için **{s.get('action','')}** yapmak istiyorum.\n")
                    if s.get("acceptance_criteria"):
                        lines.append("  - Kabul Kriterleri: " + " / ".join(s.get("acceptance_criteria", [])) + "\n")

        # Fonksiyonel gereksinimler tablosu
        lines.append("\n## Fonksiyonel Gereksinimler\n\n")
        if functional:
            rows = [[
                r.get("id", ""),
                r.get("module", ""),
                r.get("title", ""),
                r.get("priority", ""),
                r.get("complexity", "")
            ] for r in functional]
            lines.append(md_table(
                ["ID", "Modül", "Başlık", "Öncelik", "Karmaşıklık"],
                rows
            ))

        # FR detayları
        lines.append("\n### Gereksinim Detayları\n\n")
        for r in functional:
            lines.append(f"**{r.get('id','')} — {r.get('title','')}**\n")
            lines.append(f"{r.get('description','')}\n\n")

        # Fonksiyonel olmayan gereksinimler
        lines.append("## Fonksiyonel Olmayan Gereksinimler\n\n")
        if non_functional:
            rows = [[
                r.get("category", ""),
                r.get("title", ""),
                r.get("description", ""),
                r.get("metric", "")
            ] for r in non_functional]
            lines.append(md_table(
                ["Kategori", "Başlık", "Açıklama", "Ölçüm"],
                rows
            ))

        # MVP kapsamı
        lines.append("\n## MVP Kapsamı\n\n")
        lines.append(f"**Tahmini MVP Süresi:** {mvp.get('mvp_duration', '')}\n\n")
        lines.append("### MVP'ye Dahil Özellikler\n")
        lines.append(md_list(mvp.get("mvp_features", [])))
        lines.append("\n### Sonraki Sürüme Ertelenen\n")
        lines.append(md_list(mvp.get("excluded_features", [])))
        lines.append("\n### Başarı Kriterleri\n")
        lines.append(md_list(mvp.get("success_criteria", [])))
        lines.append("\n### Lansman Kontrol Listesi\n")
        lines.append(md_list(mvp.get("launch_checklist", [])))

        lines += [
            "\n---\n",
            f"*Bu rapor AI tarafından otomatik üretilmiştir. Adım 2/7*\n"
        ]

        return "".join(lines)
