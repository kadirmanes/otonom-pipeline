"""
ADIM 3: MİMARİ TASARIM AGENT'I
=================================
PRD'yi alır ve şunları üretir:
- Sistem mimarisi (katmanlar, bileşenler)
- Veritabanı şeması (tablolar, ilişkiler)
- API endpoint listesi
- Teknoloji yığını kararları
- Mimari diyagram (metin tabanlı)
- Mimari raporu (markdown)
"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

from core.base_agent import BaseAgent
from core.tools import md_header, md_section, md_list, md_table, timestamp


SYSTEM_PROMPT = """Sen kıdemli bir yazılım mimarısın.
PRD belgelerini okuyarak sağlam, ölçeklenebilir ve sürdürülebilir sistem mimarileri tasarlarsın.
Her zaman Türkçe yanıtla. Pratik ve uygulanabilir kararlar ver."""


class ArchitectureAgent(BaseAgent):
    name = "Mimari Tasarım"
    step = 3
    output_file = "03_architecture.md"

    def run(self, input_data: dict) -> dict:
        """
        input_data: Requirements Agent'ın çıktısı
        return: {
            "tech_stack": {...},
            "system_layers": [...],
            "database_schema": {...},
            "api_endpoints": [...],
            "report_path": "..."
        }
        """
        self._section("Mimari Tasarım")

        project_name = input_data.get("project_name", "Proje")
        idea = input_data.get("customer_idea", "")
        functional = input_data.get("functional_requirements", [])
        non_functional = input_data.get("non_functional_requirements", [])
        mvp = input_data.get("mvp_scope", {})

        # 1. Teknoloji yığını
        self._log("Teknoloji yığını belirleniyor...")
        tech_stack = self._decide_tech_stack(idea, functional, non_functional)

        # 2. Sistem katmanları
        self._log("Sistem mimarisi tasarlanıyor...")
        layers = self._design_system_layers(idea, functional, tech_stack)

        # 3. Veritabanı şeması
        self._log("Veritabanı şeması oluşturuluyor...")
        db_schema = self._design_database(idea, functional, mvp)

        # 4. API endpoint'leri
        self._log("API endpoint'leri tasarlanıyor...")
        api_endpoints = self._design_api(idea, functional, mvp)

        # 5. Rapor
        self._log("Mimari raporu üretiliyor...", "ok")
        report = self._build_report(
            project_name, tech_stack, layers, db_schema, api_endpoints
        )
        report_path = self.save_output(report)

        result = {
            "project_name": project_name,
            "customer_idea": idea,
            "functional_requirements": functional,
            "non_functional_requirements": non_functional,
            "mvp_scope": mvp,
            "tech_stack": tech_stack,
            "system_layers": layers,
            "database_schema": db_schema,
            "api_endpoints": api_endpoints,
            "report_path": report_path,
        }

        self.save_json(result, "03_architecture_data.json")
        self._log("Mimari tasarım tamamlandı!", "ok")
        return result

    # ── Analiz Metodları ──────────────────────────────────────────────────────

    def _get_domain_decisions(self, idea: str) -> str:
        """Proje fikrinden domain'e özgü kesinleşmiş mimari kararları döndürür."""
        idea_lower = idea.lower()
        is_yks = any(k in idea_lower for k in [
            "tyt", "ayt", "yks", "üniversite", "universite",
            "tercih", "bölüm", "bolum", "puan türü", "puan turu"
        ])
        if not is_yks:
            return ""
        return """## KESİNLEŞMİŞ MİMARİ KARARLAR (değiştirme, aynen uygula)

### Öneri Motoru Mimarisi (Hibrit)
- YAKLAŞIM: Kural tabanlı filtreleme + LLM gerekçe yazımı (scikit-learn / vektör DB KULLANILMAYACAK)
- ADIM 1 — PostgreSQL filtresi: puan_turu eşleşmesi, taban_puan ±%5 tolerans, şehir, üniversite_turu, burs, yurt → top 40 aday
- ADIM 2 — Python sıralama: puan_fark_skoru + tercih_uyum_skoru ile top 20 seçilir
- ADIM 3 — LLM gerekçe: top 20 için OpenAI/DashScope'a prompt → her bölüm için "neden uygun" metni
- Servis dosyası: `services/recommendation_service.py` bu 3 adımı orkestre eder

### Zorunlu DB Tabloları
Şemada KESİNLİKLE şu tablolar olmalı:
- `Kullanicilar` (id, email, sifre_hash, ad_soyad, created_at)
- `YKS_Sonuclari` (tüm TYT/AYT ders netleri + hesaplanan SAY/EA/SOZ/DIL puanları + obp + yerlestirme_puani)
- `Ogrenci_Tercihleri` (tercih_sehirler JSON, universite_turu, burs_tercihi, yurt_tercihi)
- `Universitetler` (ad, sehir, tur: devlet/vakif, yurt_var_mi, web_sitesi)
- `Bolumler` (universite_id FK, ad, puan_turu, taban_puan, bitis_siralama, kontenjan, burs_orani, yil)
- `Oneriler` (user_id FK, yks_sonuc_id FK, tercih_id FK, bolum_id FK, sira, uyum_skoru, gerekceler TEXT)

### Puan Hesaplama
- `utils/score_calculator.py` — katsayı tablosu sabit, OBP katkısı: yerlestirme_puani = ham_puan + (0.12 × obp)
- Input validasyon: TYT için 0-40, AYT için 0-40 arası; negatif veya limit üstü değer → HTTP 422

### Veri Stratejisi
- MVP'de scraping YOK; `scripts/seed_data.py` + `data/universities.json` + `data/departments.json`
- API endpoint: `POST /api/v1/admin/seed` — seed scripti tetikler (sadece admin)"""

    def _decide_tech_stack(self, idea: str, functional: list, non_functional: list) -> dict:
        nfr_list = "\n".join([f"- {r.get('category','')}: {r.get('metric','')}" for r in non_functional[:5]])
        fr_modules = list(set([r.get("module", "") for r in functional if r.get("module")]))
        modules_str = ', '.join(fr_modules) if fr_modules else "(proje fikrinden çıkar)"
        return self.think_json(f"""
Proje fikri:
{idea}

Modüller: {modules_str}

Fonksiyonel olmayan gereksinimler:
{nfr_list if nfr_list.strip() else "(standart: performans, güvenlik, ölçeklenebilirlik)"}

Bu proje için en uygun teknoloji yığınını seç ve gerekçele.

JSON formatında dön:
{{
  "frontend": {{"technology": "...", "reason": "Neden seçildi"}},
  "backend": {{"technology": "...", "reason": "Neden seçildi"}},
  "database": {{"technology": "...", "reason": "Neden seçildi"}},
  "cache": {{"technology": "...", "reason": "Neden seçildi"}},
  "queue": {{"technology": "...", "reason": "Neden seçildi"}},
  "hosting": {{"technology": "...", "reason": "Neden seçildi"}},
  "auth": {{"technology": "...", "reason": "Neden seçildi"}},
  "payment": {{"technology": "...", "reason": "Neden seçildi"}}
}}""", system=SYSTEM_PROMPT)

    def _design_system_layers(self, idea: str, functional: list, tech_stack: dict) -> list:
        backend = tech_stack.get("backend", {}).get("technology", "")
        frontend = tech_stack.get("frontend", {}).get("technology", "")
        domain_decisions = self._get_domain_decisions(idea)
        result = self.think_json(f"""
Proje: {idea}
Backend: {backend}
Frontend: {frontend}

{domain_decisions}

Sistem mimarisinin katmanlarını ve her katmandaki bileşenleri tasarla.
Yukarıdaki teknik kararlar varsa, ilgili bileşenlerin responsibility alanına yansıt.

JSON formatında dön:
{{
  "layers": [
    {{
      "name": "Katman adı (örn: Sunum Katmanı)",
      "description": "Katmanın görevi",
      "components": [
        {{"name": "Bileşen adı", "responsibility": "Görevi — teknik kararları yansıtsın", "technology": "Kullanılan teknoloji"}}
      ]
    }}
  ]
}}""", system=SYSTEM_PROMPT)
        return result.get("layers", [])

    def _design_database(self, idea: str, functional: list, mvp: dict) -> dict:
        mvp_features = mvp.get("mvp_features", [])
        fr_descriptions = [f"- {r.get('title','')}: {r.get('description','')}" for r in functional[:8] if r.get("title")]

        features_context = ""
        if mvp_features:
            features_context += "MVP özellikleri:\n" + chr(10).join(f"- {f}" for f in mvp_features) + "\n\n"
        if fr_descriptions:
            features_context += "Fonksiyonel gereksinimler:\n" + chr(10).join(fr_descriptions) + "\n\n"
        if not features_context:
            features_context = "NOT: Gereksinim listesi mevcut değil. Proje fikrinden tüm gerekli tabloları çıkar.\n\n"

        domain_decisions = self._get_domain_decisions(idea)

        prompt = f"""Proje fikri:
{idea}

{features_context}
{domain_decisions}
Bu proje için DETAYLI veritabanı şemasını tasarla.

ZORUNLU KURALLAR:
- KESİNLİKLE EN AZ 5 FARKLI TABLO üret (daha az tablo KABUL EDİLMEZ)
- Her tabloda EN AZ 5 sütun olsun
- Kullanıcı tablosu, varlık tabloları, ilişki tabloları hepsini dahil et
- Projenin TÜM fonksiyonel gereksinimlerini karşılayacak tablolar ekle
- Yukarıdaki teknik kararlar varsa, belirtilen tablolar MUTLAKA şemada yer alsın

JSON formatında dön:
{{
  "tables": [
    {{
      "name": "tablo_adi",
      "description": "Tablonun amacı",
      "columns": [
        {{"name": "sutun_adi", "type": "VARCHAR/INT/TIMESTAMP/...", "description": "Açıklama", "constraints": "PRIMARY KEY/NOT NULL/..."}}
      ],
      "relations": ["İlişki açıklaması (örn: orders.user_id → users.id)"]
    }}
  ]
}}"""

        result = self.think_json(prompt, system=SYSTEM_PROMPT)
        tables = result.get("tables", [])

        # Validasyon: en az 5 tablo zorunlu
        if len(tables) < 5:
            self._log(f"Veritabanı şeması yetersiz ({len(tables)} tablo). Yeniden üretiliyor...", "warn")
            retry_prompt = prompt + f"\n\nUYARI: Önceki yanıtta sadece {len(tables)} tablo üretildi. Bu KABUL EDİLEMEZ. Şimdi KESİNLİKLE EN AZ 5 farklı tablo içeren eksiksiz bir şema üret."
            result = self.think_json(retry_prompt, system=SYSTEM_PROMPT)

        return result

    def _design_api(self, idea: str, functional: list, mvp: dict) -> list:
        mvp_features = mvp.get("mvp_features", [])
        fr_titles = [r.get("title", "") for r in functional[:8] if r.get("title")]

        context = ""
        if mvp_features:
            context += "MVP özellikleri:\n" + chr(10).join(f"- {f}" for f in mvp_features) + "\n\n"
        if fr_titles:
            context += "Gereksinimler:\n" + chr(10).join(f"- {t}" for t in fr_titles) + "\n\n"
        if not context:
            context = "NOT: Gereksinim listesi mevcut değil. Proje fikrinden tüm gerekli endpoint'leri çıkar.\n\n"

        domain_decisions = self._get_domain_decisions(idea)

        prompt = f"""Proje fikri:
{idea}

{context}
{domain_decisions}
Bu proje için DETAYLI RESTful API endpoint'lerini tasarla.

ZORUNLU KURALLAR:
- KESİNLİKLE EN AZ 12 FARKLI ENDPOINT üret (daha az KABUL EDİLMEZ)
- Auth endpoint'leri (register, login, me) zorunlu dahil et
- Her kaynak için CRUD endpoint'leri ekle (GET list, GET detail, POST, PUT, DELETE)
- Projenin TÜM fonksiyonel gereksinimlerini karşılayacak endpoint'leri ekle

JSON formatında dön:
{{
  "endpoints": [
    {{
      "method": "GET/POST/PUT/DELETE",
      "path": "/api/v1/...",
      "description": "Ne yapar",
      "auth_required": true,
      "request_body": {{}},
      "response": {{}}
    }}
  ]
}}"""

        result = self.think_json(prompt, system=SYSTEM_PROMPT)
        endpoints = result.get("endpoints", [])
        if not endpoints:
            for key, val in result.items():
                if isinstance(val, list) and len(val) > 0:
                    endpoints = val
                    break

        # Validasyon: en az 12 endpoint zorunlu
        if len(endpoints) < 12:
            self._log(f"API endpoint'leri yetersiz ({len(endpoints)} adet). Yeniden üretiliyor...", "warn")
            retry_prompt = prompt + f"\n\nUYARI: Önceki yanıtta sadece {len(endpoints)} endpoint üretildi. Bu KABUL EDİLEMEZ. Şimdi KESİNLİKLE EN AZ 12 farklı endpoint içeren eksiksiz bir liste üret."
            result = self.think_json(retry_prompt, system=SYSTEM_PROMPT)
            endpoints = result.get("endpoints", [])
            if not endpoints:
                for key, val in result.items():
                    if isinstance(val, list) and len(val) > 0:
                        endpoints = val
                        break

        return endpoints

    # ── Rapor Üretici ────────────────────────────────────────────────────────

    def _build_report(self, project_name, tech_stack, layers, db_schema, api_endpoints) -> str:
        lines = [
            md_header(f"Mimari Tasarım Belgesi: {project_name}"),
            f"> Oluşturulma: {timestamp()}\n",

            "## Teknoloji Yığını\n\n",
        ]

        # Tech stack tablosu
        tech_rows = []
        for category, info in tech_stack.items():
            if isinstance(info, dict):
                tech_rows.append([
                    category.capitalize(),
                    info.get("technology", ""),
                    info.get("reason", "")
                ])
        if tech_rows:
            lines.append(md_table(["Katman", "Teknoloji", "Gerekçe"], tech_rows))

        # Sistem katmanları
        lines.append("\n## Sistem Mimarisi\n\n")
        for layer in layers:
            lines.append(f"### {layer.get('name', '')}\n")
            lines.append(f"{layer.get('description', '')}\n\n")
            components = layer.get("components", [])
            if components:
                comp_rows = [[c.get("name", ""), c.get("technology", ""), c.get("responsibility", "")]
                              for c in components]
                lines.append(md_table(["Bileşen", "Teknoloji", "Görev"], comp_rows))

        # Veritabanı şeması
        lines.append("\n## Veritabanı Şeması\n\n")
        for table in db_schema.get("tables", []):
            lines.append(f"### `{table.get('name', '')}`\n")
            lines.append(f"*{table.get('description', '')}*\n\n")
            cols = table.get("columns", [])
            if cols:
                col_rows = [[c.get("name", ""), c.get("type", ""), c.get("constraints", ""), c.get("description", "")]
                             for c in cols]
                lines.append(md_table(["Sütun", "Tip", "Kısıtlar", "Açıklama"], col_rows))
            relations = table.get("relations", [])
            if relations:
                lines.append("\n**İlişkiler:**\n")
                lines.append(md_list(relations))
            lines.append("\n")

        # API endpoint'leri
        lines.append("## API Endpoint'leri\n\n")
        if api_endpoints:
            ep_rows = []
            for ep in api_endpoints:
                auth = "✓" if ep.get("auth_required") else "—"
                ep_rows.append([
                    f"`{ep.get('method', '')}`",
                    f"`{ep.get('path', '')}`",
                    ep.get("description", ""),
                    auth
                ])
            lines.append(md_table(["Method", "Path", "Açıklama", "Auth"], ep_rows))

        lines += [
            "\n---\n",
            f"*Bu rapor AI tarafından otomatik üretilmiştir. Adım 3/7*\n"
        ]

        return "".join(lines)
