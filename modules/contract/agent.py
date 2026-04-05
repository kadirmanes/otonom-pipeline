"""
ADIM 3.5: FILE CONTRACT AGENT
================================
Mimari çıktısını alır, kod yazıcı için bağlayıcı bir sözleşme üretir.

Sözleşme şunları kesin olarak tanımlar:
- Tüm dosya yolları ve amaçları (file_tree)
- Her dosyadaki sınıf isimleri (class_names)
- Model isimleri (SQLAlchemy) ve schema isimleri (Pydantic)
- Router prefix'leri
- Bağımlılık sırası (depends_on)

CW bu sözleşmeyi her dosyayı yazarken context olarak alır.
Böylece her dosya aynı isimleri kullanır → import hataları sıfıra iner.
"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

from core.base_agent import BaseAgent
from core.tools import timestamp, md_header, md_section


SYSTEM_PROMPT = """Sen kıdemli bir yazılım mimarısın.
Sana bir projenin mimari tasarımını veriyorum.
Sen bu mimariyi alıp kod yazıcı için KESİN ve BAĞLAYICI bir sözleşme üreteceksin.
Sözleşmedeki isimler tutarlı, Python uyumlu ve birbirleriyle çelişmez olmalı.
CW (Code Writer) bu isimleri BİREBİR kullanmak zorundadır.
Her zaman JSON formatında yanıt ver."""


class ContractAgent(BaseAgent):
    name = "Dosya Sozlesmesi"
    step = "35"
    output_file = "035_contract.md"

    def run(self, input_data: dict) -> dict:
        self._section("Dosya Sozlesmesi (Step 3.5)")

        tech_stack    = input_data.get("tech_stack", {})
        db_schema     = input_data.get("database_schema", {})
        api_endpoints = input_data.get("api_endpoints", [])
        functional    = input_data.get("functional_requirements", [])
        idea          = input_data.get("customer_idea", "")
        project_name  = input_data.get("project_name", "Proje")

        backend  = tech_stack.get("backend",  {}).get("technology", "fastapi")
        frontend = tech_stack.get("frontend", {}).get("technology", "react")
        db_tech  = tech_stack.get("database", {}).get("technology", "postgresql")
        tables   = db_schema.get("tables", [])

        # ── 1. Model ve Schema isimlerini üret ──────────────────────────────
        self._log("Model ve schema isimleri belirleniyor...")
        naming = self._generate_naming(tables, api_endpoints, idea)

        # ── 2. Dosya ağacını üret ────────────────────────────────────────────
        self._log("Dosya ağacı oluşturuluyor...")
        file_tree = self._generate_file_tree(
            backend, frontend, db_tech, naming, api_endpoints, functional, idea
        )

        # ── 3. Sözleşmeyi birleştir ──────────────────────────────────────────
        contract = {
            "model_names":    naming.get("model_names", []),
            "schema_names":   naming.get("schema_names", []),
            "router_modules": naming.get("router_modules", []),
            "class_map":      naming.get("class_map", {}),
            "file_tree":      file_tree,
        }

        self._log(f"Sözleşme: {len(contract['model_names'])} model, "
                  f"{len(contract['schema_names'])} schema, "
                  f"{len(file_tree)} dosya")

        # ── Rapor ────────────────────────────────────────────────────────────
        report = self._build_report(project_name, contract)
        report_path = self.save_output(report)

        result = {
            **input_data,
            "contract":    contract,
            "file_plan":   file_tree,   # CW direkt kullanır
            "report_path": report_path,
        }
        self.save_json(result, "035_contract_data.json")
        return result

    # ── İsim Üretimi ─────────────────────────────────────────────────────────

    def _sanitize_naming(self, result: dict) -> dict:
        """
        LLM çıktısını temizle:
        - Tekrarlı modelleri kaldır (aynı anlama gelen farklı isimler)
        - Plural→singular düzelt (Users→User, Universities→University vb.)
        - Yalnızca İngilizce PascalCase bırak (Türkçe isimleri çıkar)
        - Schema ve router'ları model listesiyle senkronize et
        """
        plural_map = {
            "Users": "User", "Universities": "University", "Departments": "Department",
            "Cities": "City", "Recommendations": "Recommendation",
            "Studentexamresults": "StudentExamResult", "StudentExamResults": "StudentExamResult",
            "Userpreferences": "UserPreference", "UserPreferences": "UserPreference",
            "Userpreferredcities": "UserPreferredCity", "UserPreferredCities": "UserPreferredCity",
            "Userfavorites": "UserFavorite", "UserFavorites": "UserFavorite",
        }
        # Türkçe veya bozuk isim tespiti: ASCII dışı veya bilinen Türkçe kökler
        turkish_roots = {"Kullanici", "Sinav", "Tercih", "Universite", "Bolum",
                         "Oneri", "Sehir", "Fakulte", "Favori"}

        import re

        def to_snake(pascal: str) -> str:
            return re.sub(r'(?<!^)(?=[A-Z])', '_', pascal).lower()

        def to_plural_router(snake: str) -> str:
            """İngilizce düzensiz çoğul kuralları."""
            irregular = {
                "city": "cities", "university": "universities",
                "country": "countries", "category": "categories",
                "faculty": "faculties",
            }
            for singular, plural in irregular.items():
                if snake == singular or snake.endswith("_" + singular):
                    return snake[:-len(singular)] + plural
            return snake + ("s" if not snake.endswith("s") else "")

        raw_models = result.get("model_names", [])
        clean_models, seen = [], set()
        for m in raw_models:
            fixed = plural_map.get(m, m)
            # Türkçe isim → tam eşleşme veya prefix kontrolü (substring değil)
            fixed_lower = fixed.lower()
            is_turkish = any(
                fixed_lower == root.lower() or
                fixed_lower.startswith(root.lower() + "_")
                for root in turkish_roots
            )
            if is_turkish:
                continue
            if fixed not in seen:
                seen.add(fixed)
                clean_models.append(fixed)

        if not clean_models:
            clean_models = raw_models  # fallback: orijinali koru

        # Schema ve router'ları temiz model listesinden türet
        schema_names, router_modules, class_map = [], [], {}
        for model in clean_models:
            snake = to_snake(model)
            router = to_plural_router(snake)
            schemas = [f"{model}Create", f"{model}Update", f"{model}Response"]
            schema_names.extend(schemas)
            router_modules.append(router)
            class_map[model] = {"table": to_plural_router(snake), "router": router, "schemas": schemas}

        return {
            "model_names":    clean_models,
            "schema_names":   schema_names,
            "router_modules": router_modules,
            "class_map":      class_map,
        }

    def _generate_naming(self, tables: list, endpoints: list, idea: str) -> dict:
        """Tablo isimlerinden tutarlı model/schema/router isimleri üret."""

        table_names = [t.get("name", "") for t in tables if t.get("name")]
        endpoint_modules = list(set(
            e.get("module", "") or e.get("path", "").split("/")[3] if len(e.get("path","").split("/")) > 3 else ""
            for e in endpoints
        ))
        endpoint_modules = [m for m in endpoint_modules if m]

        try:
            result = self.think_json_local(f"""
Proje: {idea}

Veritabanı tabloları: {table_names}
API modülleri: {endpoint_modules}

Bu proje için tutarlı isim sözleşmesi belirle.

KURALLAR:
- Model isimleri: İNGİLİZCE PascalCase, TEKİL (User, StudentExamResult, Department) — Türkçe isim YASAK
- Her tablo için YALNIZCA BİR model adı — duplicate olmayacak
- Schema isimleri: PascalCase + suffix (UserCreate, UserResponse, UserUpdate)
- Router modülleri: snake_case, çoğul (users, student_exam_results, departments)
- Tüm isimler Python uyumlu olmalı

JSON formatı:
{{
  "model_names": ["User", "StudentExamResult", "Department", ...],
  "schema_names": ["UserCreate", "UserResponse", "StudentExamResultCreate", "StudentExamResultResponse", ...],
  "router_modules": ["users", "student_exam_results", "departments", ...],
  "class_map": {{
    "User": {{"table": "users", "router": "users", "schemas": ["UserCreate", "UserResponse"]}},
    ...
  }}
}}

ONEMLI: Tam olarak {len(table_names)} model olmalı — her tablo için bir tane, Türkçe veya duplicate YASAK.
""", system=SYSTEM_PROMPT)
        except Exception as e:
            self._log(f"  LLM naming failed: {str(e)[:50]}... - fallback kullanılıyor", "warn")
            result = None

        # Fallback: tablo isimlerinden otomatik üret
        if not result or not result.get("model_names"):
            result = self._fallback_naming(table_names, endpoint_modules)

        # ── 1.1 YKS Domain Modellerini Garantile ─────────────────────────────
        domain_models = self._get_domain_models(idea)
        if domain_models:
            before_count = len(result["model_names"])
            for dm in domain_models:
                p = dm["pascal"]
                if p not in result["model_names"]:
                    result["model_names"].append(p)
                    result["schema_names"] += [f"{p}Create", f"{p}Update", f"{p}Response"]
                    result["router_modules"].append(dm["snake"] + "s")
                    result["class_map"][p] = {
                        "table":   dm["snake"] + "s",
                        "router":  dm["snake"] + "s",
                        "schemas": [f"{p}Create", f"{p}Update", f"{p}Response"],
                    }
            after_count = len(result["model_names"])
            if after_count > before_count:
                self._log(f"YKS modelleri: LLM {before_count} model verdi, {after_count - before_count} domain modeli eklendi", "warn")

        # Son temizlik: duplicate/Türkçe isimleri kaldır, tutarlılığı garantile
        result = self._sanitize_naming(result)
        return result

    def _get_domain_models(self, idea: str) -> list:
        """YKS projeleri için zorunlu model listesini döndürür."""
        idea_lower = idea.lower()
        is_yks = any(k in idea_lower for k in [
            "tyt", "ayt", "yks", "üniversite", "universite",
            "tercih", "bölüm", "bolum", "puan"
        ])
        if not is_yks:
            return []
        
        return [
            {"pascal": "User",              "snake": "user"},
            {"pascal": "StudentExamResult", "snake": "student_exam_result"},
            {"pascal": "UserPreference",    "snake": "user_preference"},
            {"pascal": "City",              "snake": "city"},
            {"pascal": "UserPreferredCity", "snake": "user_preferred_city"},
            {"pascal": "University",        "snake": "university"},
            {"pascal": "Department",        "snake": "department"},
            {"pascal": "Recommendation",    "snake": "recommendation"},
            {"pascal": "UserFavorite",      "snake": "user_favorite"},
        ]

    def _fallback_naming(self, table_names: list, modules: list) -> dict:
        """LLM başarısız olursa tablo isimlerinden otomatik üret."""
        model_names, schema_names, router_modules, class_map = [], [], [], {}

        sources = table_names if table_names else modules
        for name in sources:
            # snake_case → PascalCase
            pascal = "".join(w.capitalize() for w in name.replace("-", "_").split("_"))
            snake  = name.lower().replace("-", "_")
            # Çoğul router adı
            router = snake + ("s" if not snake.endswith("s") else "")

            model_names.append(pascal)
            schema_names += [f"{pascal}Create", f"{pascal}Update", f"{pascal}Response"]
            router_modules.append(router)
            class_map[pascal] = {
                "table":   snake,
                "router":  router,
                "schemas": [f"{pascal}Create", f"{pascal}Update", f"{pascal}Response"],
            }

        return {
            "model_names":    model_names,
            "schema_names":   schema_names,
            "router_modules": router_modules,
            "class_map":      class_map,
        }

    # ── Dosya Ağacı ──────────────────────────────────────────────────────────

    def _get_domain_files(self, idea: str) -> list:
        """Proje fikrinden projeye özgü zorunlu dosyaları döndürür."""
        idea_lower = idea.lower()
        is_yks = any(k in idea_lower for k in [
            "tyt", "ayt", "yks", "üniversite", "universite",
            "tercih", "bölüm", "bolum", "puan"
        ])
        if not is_yks:
            return []
        
        return [
            # === FR-001: Puan Hesaplama ===
            {
                "path": "backend/utils/score_calculator.py",
                "purpose": "TYT/AYT net→puan hesaplama; SAY/EA/SÖZ/DİL katsayı tablosu; OBP katkısı: YP = HP + (0.12 × OBP)",
                "depends_on": [],
                "exports": ["calculate_yks_scores", "SCORE_COEFFICIENTS", "compute_obp"]
            },
            # === FR-003: Tavsiye Motoru ===
            {
                "path": "backend/services/recommendation_service.py",
                "purpose": "Hibrit öneri motoru: 1) PostgreSQL filtresi top-40, 2) Python sıralaması top-20, 3) LLM gerekçe metni",
                "depends_on": ["backend/models.py", "backend/utils/score_calculator.py", "backend/utils/ai_recommendation.py"],
                "exports": ["get_recommendations", "hybrid_ranking", "filter_by_criteria"]
            },
            # === FR-004: LLM Gerekçeleri ===
            {
                "path": "backend/utils/ai_recommendation.py",
                "purpose": "DashScope/OpenAI LLM çağrısı; top-20 bölüm için 'neden uygun' gerekçe metni üretir",
                "depends_on": [],
                "exports": ["generate_justifications", "call_llm_api"]
            },
            # === Sprint 3: Celery + RabbitMQ ===
            {
                "path": "backend/config/celery_config.py",
                "purpose": "Celery ve RabbitMQ konfigürasyonu (asenkron görevler için Sprint 3)",
                "depends_on": ["backend/config.py"],
                "exports": ["celery_app", "CELERY_BROKER_URL", "CELERY_RESULT_BACKEND"]
            },
            {
                "path": "backend/workers/celery_worker.py",
                "purpose": "Celery worker süreci ve task registry (Sprint 3)",
                "depends_on": ["backend/config/celery_config.py"],
                "exports": ["celery_app", "worker"]
            },
            # === Sprint 4: Redis + Async Tasks ===
            {
                "path": "backend/cache/redis_config.py",
                "purpose": "Redis caching konfigürasyonu ve client (Sprint 4)",
                "depends_on": ["backend/config.py"],
                "exports": ["redis_client", "cache_get", "cache_set", "cache_delete"]
            },
            {
                "path": "backend/tasks/recommendation_tasks.py",
                "purpose": "Asenkron tavsiye üretim görevleri: generate_recommendations_task, generate_justifications_task (Sprint 4)",
                "depends_on": ["backend/config/celery_config.py", "backend/services/recommendation_service.py", "backend/utils/ai_recommendation.py", "backend/crud.py"],
                "exports": ["generate_recommendations_task", "generate_justifications_task", "update_recommendation_cache_task"]
            },
            # === Master Data ===
            {
                "path": "backend/scripts/seed_data.py",
                "purpose": "data/universities.json ve data/departments.json'dan PostgreSQL'e başlangıç verisi yükler",
                "depends_on": ["backend/models.py", "backend/database.py", "backend/crud.py"],
                "exports": ["seed_database"]
            },
            {
                "path": "data/universities.json",
                "purpose": "En az 50 üniversite: id, name, city_id, type (devlet/vakıf), scholarship, dorm",
                "depends_on": [],
                "exports": []
            },
            {
                "path": "data/departments.json",
                "purpose": "En az 200 bölüm: id, university_id, name, exam_type, min_score, quota, ranking",
                "depends_on": [],
                "exports": []
            },
        ]

    def _generate_file_tree(self, backend, frontend, db_tech,
                            naming, endpoints, functional, idea) -> list:
        """Sözleşmeyle uyumlu dosya ağacı üret.
        
        KRİTİK GARANTILER:
        - Tüm 9 model backend/models.py'da listelenecek
        - Tüm domain dosyalar (3 FR + 4 async + 2 data) eklenecek
        - LLM başarısız olsa bile fallback %100 kapsamlı olacak
        """

        router_modules = naming.get("router_modules", [])
        model_names    = naming.get("model_names", [])
        schema_names   = naming.get("schema_names", [])
        domain_files   = self._get_domain_files(idea)
        is_yks         = len(domain_files) > 0  # YKS projesi mi?

        # ── 1. DOMAIN DOSYALARI + TÜM MODELLERİ KEsin ŞEKILDE TARIFı LER ────
        domain_files_exact = ""
        if domain_files:
            domain_files_exact = "\n\n" + "="*70
            domain_files_exact += "\n⚠️  ZORUNLU YÖNETMECİLER (YKS PROJESİ - MUTLAKA EKSİK OLMAMALI)\n"
            domain_files_exact += "="*70
            for i, f in enumerate(domain_files, 1):
                domain_files_exact += f"\n{i}. path: {f['path']}"
                domain_files_exact += f"\n   purpose: {f['purpose']}"
                domain_files_exact += f"\n   exports: {', '.join(f.get('exports', []))}"
                if f.get("depends_on"):
                    domain_files_exact += f"\n   depends_on: {', '.join(f['depends_on'])}"
            domain_files_exact += "\n" + "="*70 + "\n"

        # ── 2. LLM PROMPT - %100 KESIN VE AÇIK ─────────────────────────────
        prompt = f"""PROJENIN KAPSAMLI DOSYA AĞACI

Proje: {idea}
Backend: {backend}, Frontend: {frontend}, DB: {db_tech}

┌─ BÖLÜM 1: MODELLER (9 ORM modeli - backend/models.py'da HEPSI olması ŞART) ─────────┐
│                                                                                        │
│ Tüm model sınıfları (TÜMÜ {', '.join(model_names)}):                                 │
│ - Bunlar HEPSI backend/models.py dosyasında tanımlanacak                              │
│ - Her biri SQLAlchemy ORM sınıfı olacak                                               │
│ - "exports" alanında tüm 9 isim yer alacak                                           │
│                                                                                        │
└────────────────────────────────────────────────────────────────────────────────────────┘

┌─ BÖLÜM 2: AYDINLATICI DOSYALAR (backend/routers) ──────────────────────────────────────┐
│                                                                                        │
│ Her router modülü için bir dosya: {', '.join(router_modules)}                        │
│ Örnek: backend/routers/users.py, backend/routers/universities.py vb.                 │
│                                                                                        │
└────────────────────────────────────────────────────────────────────────────────────────┘{domain_files_exact}
┌─ BÖLÜM 3: TEMEL BACKEND DOSYALARI (HEPSI ZORUNLU) ────────────────────────────────────┐
│                                                                                        │
│ 1. backend/config.py → ortam değişkenleri, SECRET_KEY, DATABASE_URL                  │
│ 2. backend/database.py → SQLAlchemy motor, get_db(), SessionLocal, Base               │
│ 3. backend/models.py → TÜZÜ {len(model_names)} ORM modeli → {', '.join(model_names)}  │
│ 4. backend/schemas.py → Pydantic schemas → {', '.join(schema_names[:8])} vb.         │
│ 5. backend/crud.py → create, get, update, delete vs. işlemler                         │
│ 6. backend/auth.py → JWT, get_current_user, create_access_token                      │
│ 7. backend/main.py → FastAPI app, CORS, router kayıtları                              │
│ 8. backend/requirements.txt → ALL DEPS (fastapi, sqlalchemy, psycopg2, celery, redis) │
│ 9. backend/.env.example → Örnek ortam değişkenleri                                     │
│                                                                                        │
└────────────────────────────────────────────────────────────────────────────────────────┘

┌─ BÖLÜM 4: FRONTEND ─────────────────────────────────────────────────────────────────────┐
│                                                                                        │
│ - frontend/package.json → next.js, react, axios                                       │
│ - frontend/src/index.js → React entry point                                           │
│ - frontend/src/App.jsx → Main component                                               │
│ - frontend/src/services/api.js → axios client                                         │
│                                                                                        │
└────────────────────────────────────────────────────────────────────────────────────────┘

BU DOSYALARI JSON FORMATINDA SAC:

{{
  "files": [
    {{
      "path": "backend/config.py",
      "purpose": "Uygulama yapılandırması",
      "depends_on": [],
      "exports": ["DATABASE_URL", "SECRET_KEY", "settings"]
    }},
    ... (DAHA FAZLA DOSYA) ...
  ]
}}

KURALLARI:
✓ "exports" listesinde TÜM fonksiyon/sınıf isimleri olmalı
✓ "depends_on"listesinde o dosyanın bağımlı olduğu diğer dosyaları listele
✓ backend/models.py'ın exports'unda {', '.join(model_names)} - HEPSİ
✓ Hiçbir domain dosyası atlanmamalı
✓ Minimum {len(domain_files) + 20} dosya döndür
"""

        # ── LLM TRY-CATCH: Başarısız olursa fallback kullan ──────────────────
        files = None
        try:
            files = self.think_json_local(prompt, system=SYSTEM_PROMPT)
        except Exception as e:
            self._log(f"  LLM file_tree başarısız: {str(e)[:50]}... - fallback kullanılıyor", "warn")
            files = None

        if not isinstance(files, list):
            files = files.get("files", []) if isinstance(files, dict) else None

        if not files:
            self._log("  LLM başarısız, fallback kullanılıyor...", "warn")
            files = self._fallback_file_tree(backend, frontend, naming, idea)

        # ── 3. DOMAIN DOSYALARI %100 GARANTİLİ EKLE ────────────────────────
        if domain_files:
            existing_paths = {f.get("path", "") for f in files}
            missing_count = 0
            
            for df in domain_files:
                path = df["path"]
                if path not in existing_paths:
                    files.append(df)
                    missing_count += 1
                    self._log(f"  ✓ [DOMAIN] {path} eklendi", "ok")
            
            if missing_count > 0:
                self._log(f"  ⚠️  {missing_count} domain dosyası LLM'nin atlattı, fallback ekledi", "warn")
        
        # ── 4. MODELS.PY GÜARANTİSİ - model_names'deki TÜM MODELLERİN GÖRÜLMESI ─
        # (LLM 9 verip 18 eklese de, fallback'in 9'u da, her halükarda ALL görülsün)
        existing_paths = {f.get("path", "") for f in files}
        models_entry_idx = None

        for i, f in enumerate(files):
            if f["path"] == "backend/models.py":
                models_entry_idx = i
                # Her halükarda model_names ile güncelle, boyut karşılaştırması değil
                current_exports = f.get("exports", [])
                if set(current_exports) != set(model_names):
                    files[i]["exports"] = model_names
                    files[i]["purpose"] = f"SQLAlchemy ORM: {len(model_names)} modeli - {', '.join(model_names)}"
                    self._log(f"  ✓ [MODELS] exports güncellendi ({len(current_exports)} → {len(model_names)} model)", "ok")
                break

        # Eğer models.py yoksa ekle
        if models_entry_idx is None:
            files.insert(0, {
                "path": "backend/models.py",
                "purpose": f"SQLAlchemy ORM: {len(model_names)} modeli - {', '.join(model_names)}",
                "depends_on": ["backend/database.py"],
                "exports": model_names,
            })
            self._log(f"  ✓ [MODELS] backend/models.py eklendi ({len(model_names)} model)", "ok")

            # ── 5. EKSTRA ZORUNLU DOSYALAR: domain + async + utils + data ────────
            required_files = [
                {"path": "backend/utils/score_calculator.py", "purpose": "TYT/AYT net→puan hesaplama (FR-001)", "depends_on": [], "exports": ["calculate_yks_scores", "SCORE_COEFFICIENTS", "compute_obp"]},
                {"path": "backend/services/recommendation_service.py", "purpose": "Öneri motoru: hibrit sıralama ve filtreleme (FR-003)", "depends_on": ["backend/models.py"], "exports": ["get_recommendations", "hybrid_ranking", "filter_by_criteria"]},
                {"path": "backend/utils/ai_recommendation.py", "purpose": "LLM tabanlı gerekçelendirme (FR-004)", "depends_on": [], "exports": ["generate_justifications", "call_llm_api"]},
                {"path": "backend/config/celery_config.py", "purpose": "Celery / RabbitMQ konfigürasyonu (Sprint 3)", "depends_on": ["backend/config.py"], "exports": ["celery_app", "CELERY_BROKER_URL", "CELERY_RESULT_BACKEND"]},
                {"path": "backend/workers/celery_worker.py", "purpose": "Celery worker başlangıcı (Sprint 3)", "depends_on": ["backend/config/celery_config.py"], "exports": ["celery_app", "worker"]},
                {"path": "backend/cache/redis_config.py", "purpose": "Redis client ve yardımcılar (Sprint 4)", "depends_on": [], "exports": ["redis_client", "cache_get", "cache_set", "cache_delete"]},
                {"path": "backend/tasks/recommendation_tasks.py", "purpose": "Asenkron öneri görevleri (Sprint 4)", "depends_on": ["backend/config/celery_config.py", "backend/services/recommendation_service.py"], "exports": ["generate_recommendations_task", "generate_justifications_task", "update_recommendation_cache_task"]},
                {"path": "backend/scripts/seed_data.py", "purpose": "Master data seed script", "depends_on": ["data/universities.json", "data/departments.json"], "exports": ["seed_database"]},
                {"path": "data/universities.json", "purpose": "Master üniversite listesi", "depends_on": [], "exports": []},
                {"path": "data/departments.json", "purpose": "Master bölüm listesi", "depends_on": [], "exports": []},
            ]

            for rf in required_files:
                if rf["path"] not in existing_paths:
                    files.append(rf)
                    existing_paths.add(rf["path"])
                    self._log(f"  ✓ [REQUIRED] {rf['path']} eklendi", "ok")
                else:
                    # Eğer zaten varsa, güncelleme ile exports/purpose'i garanti et
                    for j, f in enumerate(files):
                        if f.get("path") == rf["path"]:
                            updated = False
                            if set(f.get("exports", [])) != set(rf.get("exports", [])):
                                files[j]["exports"] = rf.get("exports", [])
                                updated = True
                            if f.get("purpose") != rf.get("purpose"):
                                files[j]["purpose"] = rf.get("purpose")
                                updated = True
                            if updated:
                                self._log(f"  ✓ [REQUIRED] {rf['path']} güncellendi", "ok")

            # ── 6. ROUTER DOSYALARINI SENKRONIZE ET ───────────────────────────
            for mod in router_modules:
                rpath = f"backend/routers/{mod}.py"
                if rpath not in existing_paths:
                    files.append({
                        "path": rpath,
                        "purpose": f"{mod} API endpoint'leri",
                        "depends_on": ["backend/crud.py", "backend/schemas.py", "backend/auth.py", "backend/database.py"],
                        "exports": ["router"],
                    })
                    existing_paths.add(rpath)
                    self._log(f"  ✓ [ROUTER] {rpath} eklendi", "ok")

            return files
        return files

    def _fallback_file_tree(self, backend, frontend, naming, idea: str = "") -> list:
        """LLM başarısız olursa - GARANTILI, KAPSAMLI, VERİ KAYBISIZ ŞABLON.
        
        GARANTI:
        - Tüm 10 domain dosyası (FR-001,003,004 + async + data)
        - Tüm 9 model (User, StudentExamResult, UserPreference, City, UserPreferredCity, University, Department, Recommendation, UserFavorite)
        - Tüm temel backend + routers + frontend
        """
        router_modules = naming.get("router_modules", ["items"])
        model_names    = naming.get("model_names", ["Item"])
        schema_names   = naming.get("schema_names", ["ItemCreate", "ItemResponse"])

        files = []
        
        # === 1. DOMAIN DOSYALARI (10 adet - FR + async + data) - ÖNCE EKLEYİN ===
        domain_files = self._get_domain_files(idea)
        if domain_files:
            files.extend(domain_files)
            self._log(f"  ✓ [FALLBACK] {len(domain_files)} domain dosyası eklendi", "ok")

        # === 2. TEMEL BACKEND DOSYALARI (8 adet) - GARANTILI ===
        files.extend([
            {
                "path": "backend/config.py",
                "purpose": "Uygulama yapılandırması: DATABASE_URL, SECRET_KEY, JWT ayarları",
                "depends_on": [],
                "exports": ["DATABASE_URL", "SECRET_KEY", "ALGORITHM", "ACCESS_TOKEN_EXPIRE_MINUTES", "settings"]
            },
            {
                "path": "backend/database.py",
                "purpose": "SQLAlchemy motor: Base, engine, get_db(), SessionLocal",
                "depends_on": ["backend/config.py"],
                "exports": ["Base", "engine", "get_db", "SessionLocal"]
            },
            {
                "path": "backend/models.py",
                "purpose": f"SQLAlchemy ORM: 9 modeli - {', '.join(model_names)}",
                "depends_on": ["backend/database.py"],
                "exports": model_names  # TÜM 9 model - GARANTILI
            },
            {
                "path": "backend/schemas.py",
                "purpose": f"Pydantic schemas: {', '.join(schema_names[:10])} ve daha fazlası",
                "depends_on": [],
                "exports": schema_names
            },
            {
                "path": "backend/crud.py",
                "purpose": "CRUD işlemleri: create, read, update, delete",
                "depends_on": ["backend/models.py", "backend/schemas.py", "backend/database.py"],
                "exports": ["create_user", "get_user_by_id", "update_user", "delete_user", 
                           "create_student_exam_result", "get_recommendations_for_user", "bulk_create"]
            },
            {
                "path": "backend/auth.py",
                "purpose": "JWT kimlik doğrulama: token oluşturma, doğrulama, get_current_user",
                "depends_on": ["backend/models.py", "backend/crud.py", "backend/config.py"],
                "exports": ["get_current_user", "create_access_token", "verify_password", "get_password_hash"]
            },
            {
                "path": "backend/main.py",
                "purpose": "FastAPI uygulaması: app, CORS, middleware, router kayıtları",
                "depends_on": ["backend/database.py"] + [f"backend/routers/{m}.py" for m in router_modules],
                "exports": ["app"]
            },
            {
                "path": "backend/requirements.txt",
                "purpose": "Python bağımlılıkları: FastAPI, SQLAlchemy, psycopg2, Celery, Redis, requests vb.",
                "depends_on": [],
                "exports": []
            },
            {
                "path": "backend/.env.example",
                "purpose": "Örnek ortam değişkenleri şablonu",
                "depends_on": [],
                "exports": []
            },
        ])

        # === 3. ROUTER MODÜLLERİ (her biri için ayrı dosya) ===
        for mod in router_modules:
            safe_mod = mod.rstrip("s") if mod.endswith("s") else mod
            files.append({
                "path": f"backend/routers/{mod}.py",
                "purpose": f"{safe_mod} API endpoint'leri (GET, POST, PUT, DELETE)",
                "depends_on": ["backend/crud.py", "backend/schemas.py", "backend/auth.py", "backend/database.py"],
                "exports": ["router"],
            })

        # === 4. FRONTEND DOSYALARI (4 adet) ===
        files.extend([
            {"path": "frontend/package.json",           "purpose": "Node.js bağımlılıkları (Next.js, React, Axios)", "depends_on": [], "exports": []},
            {"path": "frontend/src/index.js",           "purpose": "React uygulama giriş noktası",                   "depends_on": [], "exports": []},
            {"path": "frontend/src/App.jsx",            "purpose": "Ana React bileşeni, route'lar",                  "depends_on": [], "exports": ["App"]},
            {"path": "frontend/src/services/api.js",    "purpose": "Axios HTTP istemcisi ve API çağrı yardımcıları", "depends_on": [], "exports": ["api", "apiClient"]},
        ])

        self._log(f"  ✓ [FALLBACK] Toplam {len(files)} dosya (8 backend + {len(router_modules)} router + 4 frontend + {len(domain_files)} domain)", "ok")
        return files

    # ── Rapor ────────────────────────────────────────────────────────────────

    def _build_report(self, project_name: str, contract: dict) -> str:
        lines = [
            md_header(f"Dosya Sözleşmesi: {project_name}", 1),
            f"> {timestamp()}\n",
            md_header("Model İsimleri (SQLAlchemy)", 2),
            ", ".join(contract.get("model_names", [])),
            "",
            md_header("Schema İsimleri (Pydantic)", 2),
            ", ".join(contract.get("schema_names", [])),
            "",
            md_header("Router Modülleri", 2),
            ", ".join(contract.get("router_modules", [])),
            "",
            md_header("Dosya Ağacı", 2),
        ]
        for f in contract.get("file_tree", []):
            exports = f.get("exports", [])
            # türü daha kısa ise tümünü göster, yoksa ilk 6 + "..."
            if len(exports) <= 6:
                exp_str = f" → `{', '.join(exports)}`" if exports else ""
            else:
                exp_str = f" → `{', '.join(exports[:6])}, ... +{len(exports)-6} more`" if exports else ""
            lines.append(f"- `{f['path']}`{exp_str}")

        return "\n".join(lines)
