"""
ADIM 4: SPRINT PLANLAMA AGENT'I
=================================
Mimari kararları ve PRD'yi alır ve şunları üretir:
- Sprint planları (2 haftalık sprintler)
- Her sprint için görevler ve story point'ler
- Ekip rolleri ve sorumluluklar
- Gantt çizelgesi (metin tabanlı)
- Sprint raporu (markdown)
"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

from core.base_agent import BaseAgent
from core.tools import md_header, md_section, md_list, md_table, timestamp


SYSTEM_PROMPT = """Sen deneyimli bir Scrum Master ve proje yöneticisisin.
Mimari belgeler ve gereksinimlerden hareketle gerçekçi sprint planları oluşturursun.
Her zaman Türkçe yanıtla. Pratik, önceliklendirilmiş ve uygulanabilir planlar yap."""


class SprintAgent(BaseAgent):
    name = "Sprint Planlama"
    step = 4
    output_file = "04_sprint_plan.md"

    def run(self, input_data: dict) -> dict:
        """
        input_data: Architecture Agent'ın çıktısı
        return: {
            "sprints": [...],
            "team_roles": [...],
            "total_story_points": int,
            "report_path": "..."
        }
        """
        self._section("Sprint Planlama")

        project_name = input_data.get("project_name", "Proje")
        idea = input_data.get("customer_idea", "")
        functional = input_data.get("functional_requirements", [])
        mvp = input_data.get("mvp_scope", {})
        tech_stack = input_data.get("tech_stack", {})
        db_schema = input_data.get("database_schema", {})
        api_endpoints = input_data.get("api_endpoints", [])

        # 1. Ekip rolleri
        self._log("Ekip rolleri belirleniyor...")
        team_roles = self._define_team_roles(tech_stack, functional)

        # 2. Görev listesi
        self._log("Görev listesi oluşturuluyor...")
        tasks = self._generate_tasks(functional, mvp, db_schema, api_endpoints, idea)

        # 3. Sprint'lere dağıt
        self._log("Sprint'lere dağıtılıyor...")
        sprints = self._plan_sprints(tasks, mvp)

        # 4. Rapor
        self._log("Sprint raporu üretiliyor...", "ok")
        total_points = sum(
            sum(t.get("story_points", 0) for t in s.get("tasks", []))
            for s in sprints
        )
        report = self._build_report(project_name, team_roles, sprints, total_points)
        report_path = self.save_output(report)

        result = {
            "project_name": project_name,
            "customer_idea": input_data.get("customer_idea", ""),
            "functional_requirements": functional,
            "non_functional_requirements": input_data.get("non_functional_requirements", []),
            "mvp_scope": mvp,
            "tech_stack": tech_stack,
            "system_layers": input_data.get("system_layers", []),
            "database_schema": db_schema,
            "api_endpoints": api_endpoints,
            "team_roles": team_roles,
            "sprints": sprints,
            "total_story_points": total_points,
            "report_path": report_path,
        }

        self.save_json(result, "04_sprint_data.json")
        self._log("Sprint planlaması tamamlandı!", "ok")
        return result

    # ── Analiz Metodları ──────────────────────────────────────────────────────

    def _define_team_roles(self, tech_stack: dict, functional: list) -> list:
        frontend = tech_stack.get("frontend", {}).get("technology", "")
        backend = tech_stack.get("backend", {}).get("technology", "")
        result = self.think_json(f"""
Frontend: {frontend}
Backend: {backend}
Gereksinim sayısı: {len(functional)}

Bu proje için gereken ekip rollerini ve sorumluluklarını tanımla.

JSON formatında dön:
{{
  "roles": [
    {{
      "role": "Rol adı",
      "count": 1,
      "responsibilities": ["Sorumluluk 1", "Sorumluluk 2"],
      "required_skills": ["Beceri 1", "Beceri 2"]
    }}
  ]
}}""", system=SYSTEM_PROMPT)
        return result.get("roles", [])

    def _generate_tasks(self, functional: list, mvp: dict, db_schema: dict, api_endpoints: list, idea: str = "") -> list:
        mvp_features = mvp.get("mvp_features", [])
        fr_list = "\n".join([f"- [{r.get('priority','')}] [{r.get('complexity','')}] {r.get('title','')}: {r.get('description','')}"
                              for r in functional])

        context = f"Proje açıklaması: {idea}\n\n" if idea else ""
        if mvp_features:
            context += "MVP özellikleri:\n" + chr(10).join(f"- {f}" for f in mvp_features) + "\n\n"
        if fr_list:
            context += f"Fonksiyonel gereksinimler:\n{fr_list}\n\n"
        if not mvp_features and not fr_list:
            context += "NOT: Gereksinim listesi boş. Proje fikrinden tüm görevleri çıkar.\n\n"

        tables = db_schema.get("tables", [])
        table_names = [t.get("name", "") for t in tables]

        # Projeye özel teknik kararlar — CW bu görev açıklamalarını okuyarak doğru kod üretir
        technical_decisions = self._extract_technical_decisions(idea, functional)

        result = self.think_json(f"""{context}
DB tabloları: {table_names if table_names else '(proje fikrinden çıkar)'}
API endpoint'leri: {len(api_endpoints)} adet

## KESİNLEŞMİŞ TEKNİK KARARLAR
Aşağıdaki kararlar kesinleşmiştir. Görev açıklamalarında bu kararlara uygun detay ver:

{technical_decisions}

Tüm görevleri listele (teknik görevler dahil: DB kurulumu, API geliştirme, frontend, test, veri yükleme vb.)
EN AZ 15 görev olsun. Her görevin description alanı en az 2 cümle olsun ve yukarıdaki teknik kararları yansıtsın.

JSON formatında dön:
{{
  "tasks": [
    {{
      "id": "T-001",
      "title": "Görev başlığı",
      "description": "Açıklama — teknik kararları yansıtacak kadar detaylı",
      "category": "Backend/Frontend/Database/DevOps/Test/Design/Data",
      "story_points": 3,
      "dependencies": ["T-002"],
      "sprint_suggestion": 1
    }}
  ]
}}""", system=SYSTEM_PROMPT)
        tasks = result.get("tasks", [])
        if not tasks:
            for key, val in result.items():
                if isinstance(val, list) and len(val) > 0:
                    tasks = val
                    break

        # Validasyon: en az 10 görev
        if len(tasks) < 10:
            self._log(f"Görev listesi yetersiz ({len(tasks)} görev). Yeniden üretiliyor...", "warn")
            result = self.think_json(f"""{context}
UYARI: Önceki yanıtta sadece {len(tasks)} görev üretildi. KESİNLİKLE EN AZ 15 görev üret.

{technical_decisions}

DB tabloları: {table_names}

JSON formatında dön:
{{
  "tasks": [
    {{
      "id": "T-001",
      "title": "Görev başlığı",
      "description": "Açıklama — teknik kararları yansıtacak kadar detaylı",
      "category": "Backend/Frontend/Database/DevOps/Test/Design/Data",
      "story_points": 3,
      "dependencies": [],
      "sprint_suggestion": 1
    }}
  ]
}}""", system=SYSTEM_PROMPT)
            tasks = result.get("tasks", [])
            if not tasks:
                for key, val in result.items():
                    if isinstance(val, list) and len(val) > 0:
                        tasks = val
                        break

        return tasks

    def _extract_technical_decisions(self, idea: str, functional: list) -> str:
        """
        Proje fikrinden projeye özgü teknik kararları çıkarır ve sabit metin olarak döndürür.
        YKS/tercih robotu için özelleştirilmiş kararlar içerir.
        """
        idea_lower = idea.lower()

        # YKS / üniversite tercih projesi tespiti
        is_yks = any(k in idea_lower for k in ["tyt", "ayt", "yks", "üniversite", "universite", "tercih", "bölüm", "bolum", "say", "söz", "puan"])

        if is_yks:
            return """### 1. Veri Yükleme Stratejisi (Data Ingestion)
- MVP'de YÖK/ÖSYM scraping YAPILMAYACAK (karmaşıklık ve yasal risk)
- Üniversite ve bölüm verileri `scripts/seed_data.py` scripti ile JSON/CSV'den PostgreSQL'e yüklenecek
- Başlangıç verisi: en az 50 üniversite, 200 bölüm, taban puan ve sıralama bilgileriyle seed dosyası
- Görev: `scripts/seed_data.py` yazılacak, `data/universities.json` ve `data/departments.json` hazırlanacak

### 2. Puan Hesaplama Algoritması
- Ham puan ≠ Yerleştirme puanı; OBP (Ortaöğretim Başarı Puanı) katsayısı eklenir: YP = HP + (0.12 × OBP)
- TYT ham puan: her ders için (doğru × 1.0) - (yanlış × 0.25) = net; netlerin ağırlıklı toplamı
- AYT ham puan: aynı net hesabı, puan türüne göre farklı ağırlık katsayıları uygulanır
- SAY, EA, SÖZ, DİL için ayrı ağırlık tablosu `utils/score_calculator.py` içinde sabit olarak tanımlanacak
- OBP alanı kullanıcıdan isteğe bağlı alınacak, girilmezse hesaplamada 0 olarak işlenecek
- Görev: `utils/score_calculator.py` — hesaplama mantığı ve katsayı tabloları bu dosyada olacak

### 3. AI Öneri Motoru Mimarisi (YASAK: scikit-learn, vektör DB, ML model eğitimi)
- Yaklaşım: Kural tabanlı filtreleme + saf Python sıralama + LLM gerekçe yazımı
- scikit-learn, pytorch, tensorflow, vektör DB (Pinecone, Chroma vb.) KULLANILMAYACAK
- Adım 1 — Filtreleme (PostgreSQL): puan türü eşleşmesi, taban puan kontrolü (±%5 tolerans), şehir ve üniversite türü filtresi, burs/yurt kriterleri → top 40 aday
- Adım 2 — Sıralama (Python): puan_fark_skoru + tercih_uyum_skoru formülüyle top 20 seçilir — ML model YOK
- Adım 3 — Gerekçe (LLM): top 20 bölüm için DashScope/OpenAI'a prompt → her bölüm için "neden uygun" metni
- LLM çağrısı `utils/ai_recommendation.py` içinde, OpenAI/DashScope uyumlu olacak
- Görev: `services/recommendation_service.py` — bu 3 adımı orkestre edecek ana servis"""

        # Genel proje için varsayılan teknik kararlar
        return """### 1. Veri Yükleme Stratejisi
- MVP'de harici veri çekme (scraping/API entegrasyonu) yapılmayacak
- Başlangıç verileri `scripts/seed_data.py` ile JSON/CSV'den yüklenecek

### 2. İş Mantığı Karmaşıklığı
- Hesaplama ve iş kuralları ayrı `services/` klasöründe toplanacak
- Her servis tek bir sorumluluğa sahip olacak (SRP)

### 3. AI/Öneri Entegrasyonu
- Kural tabanlı filtreleme önce uygulanacak, sonuç LLM'e gerekçe için gönderilecek
- LLM çağrıları `utils/ai_service.py` içinde merkezi olarak yönetilecek"""

    def _plan_sprints(self, tasks: list, mvp: dict) -> list:
        task_list = "\n".join([
            f"- {t.get('id','')} [{t.get('category','')}] SP:{t.get('story_points',0)} Sprint:{t.get('sprint_suggestion',1)} — {t.get('title','')}"
            for t in tasks
        ])
        result = self.think_json(f"""
Görevler ({len(tasks)} adet — HEPSİ sprintlere dahil edilmeli):
{task_list}

MVP süresi: {mvp.get('mvp_duration', '2-3 ay')}

Bu görevleri 2 haftalık sprintlere dağıt. Her sprint 20-30 story point olmalı.
ÖNEMLİ: Listedeki TÜM {len(tasks)} görevi sprintlere ekle, hiçbirini atlama.

JSON formatında dön:
{{
  "sprints": [
    {{
      "sprint_number": 1,
      "name": "Sprint 1 — [Odak konusu]",
      "duration": "2 hafta",
      "goal": "Sprint hedefi",
      "tasks": [
        {{
          "task_id": "T-001",
          "title": "Görev başlığı",
          "assignee_role": "Backend Developer",
          "story_points": 3,
          "status": "TODO"
        }}
      ],
      "deliverables": ["Teslim edilecek 1", "Teslim edilecek 2"]
    }}
  ]
}}""", system=SYSTEM_PROMPT)
        sprints = result.get("sprints", [])

        # Validasyon: tüm görevler sprintlere dağıtılmış olmalı
        total_assigned = sum(len(s.get("tasks", [])) for s in sprints)
        if total_assigned < len(tasks):
            self._log(f"Sprint dağıtımı eksik ({total_assigned}/{len(tasks)} görev). Yeniden üretiliyor...", "warn")
            result = self.think_json(f"""
Aşağıdaki {len(tasks)} görevi sprintlere dağıt. HEPSİNİ dahil et, hiçbirini atlama.

{task_list}

MVP süresi: {mvp.get('mvp_duration', '2-3 ay')}
Her sprint 20-30 story point olmalı.

JSON formatında dön:
{{
  "sprints": [
    {{
      "sprint_number": 1,
      "name": "Sprint 1 — [Odak konusu]",
      "duration": "2 hafta",
      "goal": "Sprint hedefi",
      "tasks": [
        {{
          "task_id": "T-001",
          "title": "Görev başlığı",
          "assignee_role": "Backend Developer",
          "story_points": 3,
          "status": "TODO"
        }}
      ],
      "deliverables": ["Teslim edilecek 1", "Teslim edilecek 2"]
    }}
  ]
}}""", system=SYSTEM_PROMPT)
            sprints = result.get("sprints", [])

        return sprints

    # ── Rapor Üretici ────────────────────────────────────────────────────────

    def _build_report(self, project_name, team_roles, sprints, total_points) -> str:
        lines = [
            md_header(f"Sprint Planı: {project_name}"),
            f"> Oluşturulma: {timestamp()}\n",
            f"> Toplam Story Point: **{total_points}** | Sprint Sayısı: **{len(sprints)}**\n",

            "\n## Ekip Yapısı\n\n",
        ]

        # Ekip rolleri tablosu
        if team_roles:
            role_rows = [[
                r.get("role", ""),
                str(r.get("count", 1)),
                ", ".join(r.get("required_skills", [])),
                ", ".join(r.get("responsibilities", [])[:2])
            ] for r in team_roles]
            lines.append(md_table(["Rol", "Sayı", "Beceriler", "Sorumluluklar"], role_rows))

        # Sprint özeti tablosu
        lines.append("\n## Sprint Özeti\n\n")
        if sprints:
            sprint_rows = []
            for s in sprints:
                sp = sum(t.get("story_points", 0) for t in s.get("tasks", []))
                sprint_rows.append([
                    s.get("name", ""),
                    s.get("duration", ""),
                    str(sp),
                    s.get("goal", "")
                ])
            lines.append(md_table(["Sprint", "Süre", "Story Points", "Hedef"], sprint_rows))

        # Her sprint detayı
        lines.append("\n## Sprint Detayları\n\n")
        for sprint in sprints:
            sp_total = sum(t.get("story_points", 0) for t in sprint.get("tasks", []))
            lines.append(f"### {sprint.get('name', '')}\n")
            lines.append(f"**Hedef:** {sprint.get('goal', '')}  ")
            lines.append(f"**Toplam:** {sp_total} SP\n\n")

            tasks = sprint.get("tasks", [])
            if tasks:
                task_rows = [[
                    t.get("task_id", ""),
                    t.get("title", ""),
                    t.get("assignee_role", ""),
                    str(t.get("story_points", 0)),
                    t.get("status", "TODO")
                ] for t in tasks]
                lines.append(md_table(["ID", "Görev", "Rol", "SP", "Durum"], task_rows))

            deliverables = sprint.get("deliverables", [])
            if deliverables:
                lines.append(f"\n**Teslimler:** {', '.join(deliverables)}\n")
            lines.append("\n")

        lines += [
            "\n---\n",
            f"*Bu rapor AI tarafından otomatik üretilmiştir. Adım 4/7*\n"
        ]

        return "".join(lines)
