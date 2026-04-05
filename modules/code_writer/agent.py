"""
CODE WRITER AGENT
==================
Her dosyayı ayrı ayrı, bağlamı taşıyarak yazar.

Felsefe:
- Bir seferde tek dosya → daha az hata
- Her dosya yazılmadan önce mevcut dosyalar okunur → tutarlı importlar
- Test agent'tan gelen hata mesajı ile dosyayı yeniden yazar
- Dosya planı (file_plan) mimari + sprint verilerinden üretilir

Çıktı yapısı:
  output/{proje}/app/
    backend/
      main.py
      src/models.py
      src/database.py
      src/schemas.py
      src/routers/users.py
      src/routers/products.py
      ...
    frontend/
      src/App.jsx
      src/pages/HomePage.jsx
      ...
"""
import sys
import os
import json
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

from core.base_agent import BaseAgent
from core.tools import write_file, ensure_dir, read_file, timestamp, md_header, md_table


SYSTEM_PROMPT = """Sen kıdemli bir yazılım geliştiricisisin.
Sana bir dosya yolunu, o dosyanın amacını ve projenin bağlamını veriyorum.
Sen bu tek dosyayı, eksiksiz, çalışan, production-kalitesinde yazıyorsun.

KURALLAR:
- Yalnızca istenen dosyanın kodunu yaz, başka hiçbir şey ekleme
- Tüm importları dahil et
- Yorum satırları Türkçe olabilir
- Hardcode değer kullanma, config/env kullan
- Hata yönetimini ihmal etme
- Dosyayı tamamen bitirdiğinde son satırda ## END_OF_FILE ## yaz

IMPORT KURALLARI (ÇOK ÖNEMLİ):
- Çalışma dizini her zaman backend/ olur.
- `from backend.database import Base` YANLIŞ → `from database import Base` DOĞRU
- `from backend import models, schemas` YANLIŞ → `import models` / `import schemas` DOĞRU
- `from backend.routers import users` YANLIŞ → `from routers import users` DOĞRU
- Asla `backend.` prefix kullanma — direkt modül adını yaz."""


class CodeWriterAgent(BaseAgent):
    name = "Kod Yazici"
    step = "CW"
    output_file = "cw_report.md"

    def run(self, input_data: dict) -> dict:
        """
        input_data:
          - project_name, tech_stack, db_schema, api_endpoints, mvp_scope
          - file_plan: [{path, purpose, depends_on}]  ← opsiyonel, yoksa üretilir
          - fix_request: {path, error, current_code}  ← test'ten gelen düzeltme isteği
        """
        self._section("Kod Yazici")

        project_name  = input_data.get("project_name", "Proje")
        idea          = input_data.get("customer_idea", "")
        tech_stack    = input_data.get("tech_stack", {})
        db_schema     = input_data.get("database_schema", {})
        api_endpoints = input_data.get("api_endpoints", [])
        mvp           = input_data.get("mvp_scope", {})
        functional    = input_data.get("functional_requirements", [])
        fix_request   = input_data.get("fix_request")   # CodeTester'dan gelir
        contract      = input_data.get("contract", {})  # Step 3.5'ten gelir

        app_dir = os.path.join(self.project_dir, "app")
        ensure_dir(app_dir)

        # ── Düzeltme modu ────────────────────────────────────────────────────
        if fix_request:
            return self._fix_file(fix_request, app_dir, input_data)

        # ── Yeni yazım modu ──────────────────────────────────────────────────

        # 1. Dosya planı: önce kaydedilmiş planı dene, yoksa üret
        file_plan_path = os.path.join(self.project_dir, "cw_file_plan.json")
        file_plan = input_data.get("file_plan")

        if not file_plan and os.path.exists(file_plan_path):
            try:
                with open(file_plan_path, "r", encoding="utf-8") as f:
                    file_plan = json.load(f)
                self._log(f"Dosya plani onceki calismadan yuklendi: {len(file_plan)} dosya.", "ok")
            except Exception:
                file_plan = None

        if not file_plan:
            file_plan = self._make_file_plan(
                tech_stack, db_schema, api_endpoints, functional, idea
            )
            # Planı hemen kaydet — bir sonraki çalışmada tutarlı olsun
            try:
                with open(file_plan_path, "w", encoding="utf-8") as f:
                    json.dump(file_plan, f, ensure_ascii=False, indent=2)
                self._log(f"Dosya plani kaydedildi: {file_plan_path}", "ok")
            except Exception as e:
                self._log(f"Dosya plani kaydedilemedi: {e}", "warn")

        self._log(f"{len(file_plan)} dosya yazilacak.")

        # Contract özeti — her dosyaya prompt olarak enjekte edilecek
        contract_summary = self._build_contract_summary(contract, file_plan)

        written_files = []
        failed_files  = []
        written_context = {}  # path → kod özeti (import bağlamı için)

        for i, file_spec in enumerate(file_plan, 1):
            path    = file_spec.get("path", "")
            purpose = file_spec.get("purpose", "")
            depends = file_spec.get("depends_on", [])

            if not path:
                continue

            self._log(f"[{i}/{len(file_plan)}] {path}")

            # Bağımlı dosyaların kodunu oku
            dep_context = self._gather_context(depends, written_context, app_dir)

            # Kodu üret
            code = self._write_single_file(
                path             = path,
                purpose          = purpose,
                dep_context      = dep_context,
                tech_stack       = tech_stack,
                db_schema        = db_schema,
                api_endpoints    = api_endpoints,
                mvp              = mvp,
                project_name     = project_name,
                idea             = idea,
                contract_summary = contract_summary,
            )

            if code and not code.startswith("HATA"):
                # ── Syntax kontrolü (ast.parse) ──────────────────────────────
                syntax_ok, syntax_err = self._check_syntax(path, code)
                if not syntax_ok:
                    self._log(f"  Syntax hatası, düzeltiliyor: {syntax_err[:80]}", "warn")
                    code = self._fix_syntax(path, code, syntax_err, contract_summary)
                    syntax_ok, _ = self._check_syntax(path, code)
                    if not syntax_ok:
                        failed_files.append({"path": path, "error": syntax_err})
                        self._log(f"  ✗ Syntax düzeltilemedi: {path}", "err")
                        continue

                full_path = os.path.join(app_dir, path)
                ensure_dir(os.path.dirname(full_path))
                write_file(full_path, code)
                written_files.append({"path": path, "full_path": full_path, "purpose": purpose})
                written_context[path] = self._code_summary(code)
                self._log(f"  ✓ {path}", "ok")
            else:
                failed_files.append({"path": path, "error": code})
                self._log(f"  ✗ {path}: {code[:80]}", "err")

            # Rate limit koruması: dosyalar arası 8s bekle
            if i < len(file_plan):
                time.sleep(8)

        # Post-write: çapraz import doğrulama ve düzeltme
        self._log("Çapraz import doğrulaması yapılıyor...")
        self._validate_and_fix_imports(app_dir, written_files)

        # Rapor
        report = self._build_report(project_name, written_files, failed_files, app_dir)
        report_path = self.save_output(report)

        result = {
            **input_data,
            "app_dir":       app_dir,
            "file_plan":     file_plan,
            "written_files": written_files,
            "failed_files":  failed_files,
            "report_path":   report_path,
        }
        self.save_json(result, "cw_data.json")
        self._log(f"{len(written_files)} dosya yazildi, {len(failed_files)} basarisiz.", "ok")
        return result

    # ── Dosya Planı Üretimi ───────────────────────────────────────────────────

    def _make_file_plan(self, tech_stack, db_schema, api_endpoints, functional, idea="") -> list:
        backend  = tech_stack.get("backend",  {}).get("technology", "fastapi")
        frontend = tech_stack.get("frontend", {}).get("technology", "react")
        tables   = [t.get("name","") for t in db_schema.get("tables", [])]
        modules  = list(set(r.get("module","") for r in functional if r.get("module")))

        result = self.think_json_local(f"""
Proje aciklamasi: {idea}
Backend teknoloji: {backend}
Frontend teknoloji: {frontend}
DB tablolari: {tables if tables else '(proje fikrinden cikar)'}
Uygulama modulleri: {modules if modules else '(proje fikrinden cikar)'}
API endpoint sayisi: {len(api_endpoints)}

Bu proje icin yazilacak tum dosyalarin sirali listesini cikar.
Once temel dosyalar, sonra bunlara bagimli dosyalar gelmeli.
Her dosya icin kisa bir amac yaz.

ONEMLI: "files" anahtari altinda en az 8 dosya olmali.
Backend icin: main.py, database.py, models.py, schemas.py, crud.py,
  her modul icin routers/ altinda bir dosya, requirements.txt, .env.example
Frontend icin: package.json, src/App.jsx, src/index.js, src/pages/*.jsx,
  src/components/*.jsx, src/services/api.js

JSON formati:
{{
  "files": [
    {{
      "path": "backend/main.py",
      "purpose": "FastAPI uygulama girisi, CORS, router kayitlari",
      "depends_on": ["backend/database.py"]
    }},
    {{
      "path": "backend/database.py",
      "purpose": "SQLAlchemy baglantisi ve session yoneticisi",
      "depends_on": []
    }}
  ]
}}""", system=SYSTEM_PROMPT)

        files = result.get("files", [])

        # LLM bos liste donerse teknolojiye gore fallback plan uret
        if not files:
            self._log("LLM bos plan donurdu, fallback plan kullaniliyor.", "warn")
            files = self._fallback_file_plan(backend, frontend, tables, modules)

        return files

    def _fallback_file_plan(self, backend: str, frontend: str,
                            tables: list, modules: list) -> list:
        """LLM basarisiz olursa teknolojiye gore sabit plan."""
        b = backend.lower()
        f = frontend.lower()

        # Backend dosyaları
        be_files = [
            {"path": "backend/main.py",        "purpose": "Uygulama girisi, CORS, router kayitlari",        "depends_on": ["backend/database.py", "backend/models.py"]},
            {"path": "backend/database.py",    "purpose": "Veritabani baglantisi ve session",                "depends_on": []},
            {"path": "backend/models.py",      "purpose": "SQLAlchemy ORM modelleri",                       "depends_on": ["backend/database.py"]},
            {"path": "backend/schemas.py",     "purpose": "Pydantic request/response sema tanimlari",       "depends_on": []},
            {"path": "backend/crud.py",        "purpose": "Veritabani CRUD islemleri",                      "depends_on": ["backend/models.py", "backend/schemas.py"]},
            {"path": "backend/config.py",      "purpose": "Ortam degiskenleri ve uygulama ayarlari",        "depends_on": []},
            {"path": "backend/requirements.txt","purpose": "Python bagimliliklari",                         "depends_on": []},
            {"path": "backend/.env.example",   "purpose": "Ornek ortam degiskenleri dosyasi",               "depends_on": []},
        ]

        # Modüllere göre router dosyaları ekle
        router_mods = modules if modules else (tables if tables else ["main"])
        for mod in router_mods[:5]:
            safe = mod.lower().replace(" ", "_").replace("-", "_")
            be_files.append({
                "path":       f"backend/routers/{safe}.py",
                "purpose":    f"{mod} modulu icin API endpoint'leri",
                "depends_on": ["backend/crud.py", "backend/schemas.py"],
            })

        # Frontend dosyaları
        fe_files = []
        if "react" in f or "vue" not in f:
            fe_files = [
                {"path": "frontend/package.json",          "purpose": "Node.js bagimliliklari ve scriptler",     "depends_on": []},
                {"path": "frontend/src/index.js",          "purpose": "React uygulama giris noktasi",            "depends_on": []},
                {"path": "frontend/src/App.jsx",           "purpose": "Ana uygulama bileseni, router tanimlari", "depends_on": []},
                {"path": "frontend/src/services/api.js",   "purpose": "Axios ile API istekleri",                 "depends_on": []},
                {"path": "frontend/src/pages/HomePage.jsx","purpose": "Ana sayfa bileseni",                      "depends_on": ["frontend/src/services/api.js"]},
            ]
            for mod in router_mods[:3]:
                safe = mod.capitalize().replace(" ", "").replace("-", "")
                fe_files.append({
                    "path":       f"frontend/src/pages/{safe}Page.jsx",
                    "purpose":    f"{mod} sayfasi bileseni",
                    "depends_on": ["frontend/src/services/api.js"],
                })

        return be_files + fe_files

    # ── Tek Dosya Yazımı ─────────────────────────────────────────────────────

    def _write_single_file(self, path, purpose, dep_context,
                           tech_stack, db_schema, api_endpoints,
                           mvp, project_name, idea="", contract_summary="") -> str:
        """Tek bir dosya için LLM'den kod üret, ham kodu döndür."""

        ext = os.path.splitext(path)[1]
        lang = {
            ".py": "Python", ".js": "JavaScript", ".jsx": "React JSX",
            ".ts": "TypeScript", ".tsx": "React TSX", ".css": "CSS",
            ".html": "HTML", ".sql": "SQL", ".json": "JSON",
            ".yml": "YAML", ".yaml": "YAML", ".env": "env",
        }.get(ext, "text")

        backend  = tech_stack.get("backend",  {}).get("technology", "")
        frontend = tech_stack.get("frontend", {}).get("technology", "")
        db_tech  = tech_stack.get("database", {}).get("technology", "SQLite")
        tables   = db_schema.get("tables", [])

        # İlgili endpoint'leri filtrele
        rel_endpoints = [
            e for e in api_endpoints
            if any(seg in path for seg in e.get("path","").split("/") if len(seg) > 2)
        ] or api_endpoints[:5]

        dep_section = ""
        if dep_context:
            dep_section = "\n\nBağımlı dosyaların özeti:\n" + dep_context

        # DB tablo detayları (sütunlar dahil)
        table_details = ""
        for t in tables:
            cols = t.get("columns", [])
            col_str = ", ".join([f"{c.get('name','')}({c.get('type','')})" for c in cols[:8]])
            rels = t.get("relations", [])
            table_details += f"  - {t.get('name','')}: [{col_str}]"
            if rels:
                table_details += f" ilişkiler: {rels}"
            table_details += "\n"

        contract_section = f"\n\n## ZORUNLU İSİM SÖZLEŞMESİ\n{contract_summary}" if contract_summary else ""

        # models.py için YKS domain context
        domain_section = ""
        if "models.py" in path and idea:
            idea_lower = idea.lower()
            is_yks = any(k in idea_lower for k in ["tyt", "ayt", "yks", "universite", "tercih", "bolum"])
            if is_yks:
                domain_section = """

## YKS DOMAIN KURALLARI (models.py için zorunlu)
- StudentExamResult tablosunda TYT alanları: tyt_turkce_net, tyt_matematik_net, tyt_fen_net, tyt_sosyal_net
- StudentExamResult tablosunda AYT alanları: ayt_matematik_net, ayt_fizik_net, ayt_kimya_net, ayt_biyoloji_net, ayt_edebiyat_net, ayt_tarih1_net, ayt_cografya1_net, ayt_tarih2_net, ayt_cografya2_net, ayt_felsefe_net, ayt_din_net, ayt_yabanci_dil_net
- StudentExamResult tablosunda hesaplanan puan alanları: say_puani, ea_puani, soz_puani, dil_puani, obp (DECIMAL(5,2))
- Department tablosunda: puan_turu (SAY/EA/SÖZ/DİL), taban_puan_2023, taban_puan_2024, kontenjan, doluluk_orani
- University tablosunda: sehir_id (FK), universite_turu (Devlet/Vakıf), burs_imkani, yurt_imkani
- HER model için ayrı class yaz, duplicate YAPMA
- func import: from sqlalchemy.sql import func"""

        prompt = f"""Proje: {project_name}
Proje açıklaması: {idea}
Backend: {backend} | Frontend: {frontend} | DB: {db_tech}

Yazılacak dosya: `{path}` ({lang})
Amacı: {purpose}

DB tabloları ve sütunları:
{table_details if table_details.strip() else '(proje fikrinden çıkar)'}

İlgili endpoint'ler:
{chr(10).join(f"  {e.get('method','')} {e.get('path','')}: {e.get('description','')}" for e in rel_endpoints)}
{dep_section}{contract_section}{domain_section}

Sadece `{path}` dosyasının TAM kodunu yaz. Projeye özgü, detaylı ve çalışır kod yaz.
Markdown, açıklama veya başka metin YAZMA — yalnızca kod."""

        raw = self.think_local(prompt, system=SYSTEM_PROMPT)

        # END_OF_FILE yoksa model yarım bırakmış olabilir — devam et
        if "## END_OF_FILE ##" not in raw and len(raw.strip()) > 100:
            self._log(f"  END_OF_FILE eksik, devam isteniyor: {path}", "warn")
            continuation = self.think_local(
                f"Yazmaya devam et. Kalan kısmı tamamla ve ## END_OF_FILE ## ile bitir:\n\n{raw[-600:]}",
                system=SYSTEM_PROMPT,
            )
            raw = raw + "\n" + continuation

        # ## END_OF_FILE ## işaretini temizle
        raw = raw.replace("## END_OF_FILE ##", "").strip()

        # Markdown kod bloğu varsa çıkar
        clean = raw.strip()
        for marker in [f"```{lang.lower()}", "```python", "```javascript",
                       "```jsx", "```tsx", "```"]:
            if marker in clean:
                parts = clean.split(marker, 1)
                if len(parts) >= 2:
                    clean = parts[1].split("```")[0].strip()
                    break

        # Buffer Manager: Python dosyalarında syntax kontrolü
        if path.endswith(".py") and clean:
            import ast
            try:
                ast.parse(clean)
            except SyntaxError:
                # Truncated — son geçerli satıra kadar kes
                lines = clean.splitlines(keepends=True)
                for i in range(len(lines), 0, -1):
                    try:
                        ast.parse("".join(lines[:i]))
                        clean = "".join(lines[:i])
                        self._log(
                            f"  Buffer Manager: {path} — {len(lines)-i} satır kesildi",
                            "warn"
                        )
                        break
                    except SyntaxError:
                        continue
                else:
                    self._log(f"  Buffer Manager: {path} geçerli Python değil!", "err")

        return clean if clean else "HATA: Bos yanit"

    # ── Fix Modu ─────────────────────────────────────────────────────────────

    def _fix_file(self, fix_request: dict, app_dir: str, input_data: dict) -> dict:
        """CodeTester'dan gelen hata için tek dosyayı düzelt."""
        path         = fix_request.get("path", "")
        error        = fix_request.get("error", "")
        current_code = fix_request.get("current_code", "")
        attempt      = fix_request.get("attempt", 1)

        self._log(f"Duzeltme modu: {path} (deneme {attempt})", "warn")

        prompt = f"""Aşağıdaki dosyada test/çalıştırma hatası var.

Dosya: `{path}`
Hata:
```
{error[:1500]}
```

Mevcut kod:
```
{current_code[:3000]}
```

Hatayı gider. Sadece düzeltilmiş kodun TAM içeriğini yaz, başka hiçbir şey ekleme."""

        fixed_code = self.think_local(prompt, system=SYSTEM_PROMPT)

        # END_OF_FILE temizle
        fixed_code = fixed_code.replace("## END_OF_FILE ##", "").strip()

        # Markdown temizle
        clean = fixed_code.strip()
        for marker in ["```python", "```javascript", "```jsx", "```tsx", "```"]:
            if marker in clean:
                parts = clean.split(marker, 1)
                if len(parts) >= 2:
                    clean = parts[1].split("```")[0].strip()
                    break

        # Buffer Manager: Python syntax kontrolü
        if path.endswith(".py") and clean:
            import ast
            try:
                ast.parse(clean)
            except SyntaxError:
                lines = clean.splitlines(keepends=True)
                for i in range(len(lines), 0, -1):
                    try:
                        ast.parse("".join(lines[:i]))
                        clean = "".join(lines[:i])
                        break
                    except SyntaxError:
                        continue

        if clean:
            full_path = os.path.join(app_dir, path)
            ensure_dir(os.path.dirname(full_path))
            write_file(full_path, clean)
            self._log(f"Duzeltildi: {path}", "ok")

        # Rapor
        report_path = self.save_output(
            f"# Fix Raporu\n\nDosya: `{path}`\nDeneme: {attempt}\nDurum: {'OK' if clean else 'HATA'}\n"
        )

        result = {
            **input_data,
            "fix_applied": bool(clean),
            "fixed_path":  path,
            "report_path": report_path,
        }
        self.save_json(result, "cw_data.json")
        return result

    # ── Yardımcı ─────────────────────────────────────────────────────────────

    def _gather_context(self, depends: list, written_context: dict, app_dir: str) -> str:
        """Bağımlı dosyaların özetini bir string'e birleştir."""
        parts = []
        for dep in depends:
            if dep in written_context:
                parts.append(f"# {dep}\n{written_context[dep]}")
            else:
                # Dosya disk'te varsa oku
                full = os.path.join(app_dir, dep)
                if os.path.exists(full):
                    try:
                        code = read_file(full)
                        parts.append(f"# {dep} (disk'ten)\n{code[:800]}")
                    except Exception:
                        pass
        return "\n\n".join(parts)

    def _code_summary(self, code: str) -> str:
        """Kodun ilk 30 satırını (import + class/def tanımları) özetle."""
        lines = code.split("\n")
        important = [
            l for l in lines[:60]
            if l.strip() and (
                l.startswith("import ") or l.startswith("from ") or
                l.startswith("class ") or l.startswith("def ") or
                l.startswith("const ") or l.startswith("export ") or
                l.startswith("router") or l.startswith("app.")
            )
        ]
        return "\n".join(important[:20])

    def _validate_and_fix_imports(self, app_dir: str, written_files: list):
        """Yazılan Python dosyalarındaki import hatalarını düzelt."""
        import re

        backend_dir = os.path.join(app_dir, "backend")
        if not os.path.isdir(backend_dir):
            return

        # Backend'teki mevcut modülleri topla
        existing_modules = set()
        for root, dirs, files in os.walk(backend_dir):
            for f in files:
                if f.endswith(".py"):
                    rel = os.path.relpath(os.path.join(root, f), backend_dir)
                    mod = rel.replace(os.sep, ".").replace("/", ".")[:-3]
                    existing_modules.add(mod)
                    existing_modules.add(f[:-3])  # dosya adı da modül

        py_files = []
        for root, dirs, files in os.walk(backend_dir):
            for f in files:
                if f.endswith(".py"):
                    py_files.append(os.path.join(root, f))

        fixes_applied = 0
        for fpath in py_files:
            try:
                with open(fpath, "r", encoding="utf-8") as fh:
                    content = fh.read()
            except Exception:
                continue

            original = content

            # 1. `from backend.xxx` → `from xxx`
            content = re.sub(r'from backend\.(\w+)', r'from \1', content)
            # 2. `from backend import xxx` → `import xxx`
            content = re.sub(r'from backend import (\w+)', r'import \1', content)
            # 3. `from app.xxx import` → `from xxx import`
            content = re.sub(r'from app\.(\w+) import', r'from \1 import', content)
            # 4. `from app import xxx` → `import xxx`
            content = re.sub(r'from app import (\w+)', r'import \1', content)
            # 5. `from src.xxx import` → `from xxx import` (bazen LLM src/ prefix koyar)
            content = re.sub(r'from src\.(\w+) import', r'from \1 import', content)

            # 6. schemas'taki PostUpdate yoksa PostCreate'i kullanmayı dene
            # (Bu en sık sorun: schemas.py'de tanımlı olmayan class'lara referans)

            if content != original:
                fixes_applied += 1
                with open(fpath, "w", encoding="utf-8") as fh:
                    fh.write(content)
                rel = os.path.relpath(fpath, app_dir)
                self._log(f"  Import düzeltildi: {rel}", "ok")

        if fixes_applied:
            self._log(f"{fixes_applied} dosyada import düzeltmesi yapıldı.", "ok")
        else:
            self._log("Import doğrulaması tamamlandı, sorun bulunamadı.", "ok")

    # ── Contract Yardımcıları ─────────────────────────────────────────────────

    def _build_contract_summary(self, contract: dict, file_plan: list) -> str:
        """Contract'tan her dosyaya enjekte edilecek özet metni üret."""
        if not contract:
            return ""

        model_names  = contract.get("model_names", [])
        schema_names = contract.get("schema_names", [])
        routers      = contract.get("router_modules", [])

        # Dosya → exports haritası
        exports_map = {}
        for f in file_plan:
            path    = f.get("path", "")
            exports = f.get("exports", [])
            if exports and path:
                basename = os.path.splitext(os.path.basename(path))[0]
                exports_map[basename] = exports

        lines = []
        if model_names:
            lines.append(f"SQLAlchemy model isimleri (models.py'de): {', '.join(model_names)}")
        if schema_names:
            lines.append(f"Pydantic schema isimleri (schemas.py'de): {', '.join(schema_names)}")
        if routers:
            lines.append(f"Router modülleri (routers/ altında): {', '.join(routers)}")
        for fname, exports in exports_map.items():
            if exports:
                lines.append(f"{fname}.py dışa açıyor: {', '.join(exports[:6])}")

        lines.append("BU İSİMLERİ KULLAN — farklı isim KULLANMA.")
        return "\n".join(lines)

    # ── Syntax Kontrolü (ast.parse) ──────────────────────────────────────────

    def _check_syntax(self, path: str, code: str) -> tuple:
        """Python dosyası ise ast.parse ile syntax kontrolü yap."""
        if not path.endswith(".py"):
            return True, ""
        try:
            import ast
            ast.parse(code)
            return True, ""
        except SyntaxError as e:
            return False, f"SyntaxError satır {e.lineno}: {e.msg}"
        except Exception as e:
            return False, str(e)

    def _fix_syntax(self, path: str, code: str, error: str, contract_summary: str) -> str:
        """Syntax hatasını Qwen'e düzeltet."""
        prompt = f"""Aşağıdaki Python dosyasında syntax hatası var.

Dosya: {path}
Hata: {error}

Kod:
```python
{code[:3000]}
```

Sadece düzeltilmiş Python kodunu yaz. Hata satırını düzelt.
## END_OF_FILE ## ile bitir."""

        raw = self.think_local(prompt, system=SYSTEM_PROMPT)
        raw = raw.replace("## END_OF_FILE ##", "").strip()
        for marker in ["```python", "```"]:
            if marker in raw:
                parts = raw.split(marker, 1)
                if len(parts) >= 2:
                    raw = parts[1].split("```")[0].strip()
                    break
        return raw

    def _build_report(self, project_name, written_files, failed_files, app_dir) -> str:
        lines = [
            md_header(f"Kod Yazım Raporu: {project_name}"),
            f"> {timestamp()}\n",
            f"> Yazılan: **{len(written_files)}** | Başarısız: **{len(failed_files)}**\n",
            f"\n## Yazılan Dosyalar\n\n",
        ]
        if written_files:
            rows = [[f.get("path",""), f.get("purpose","")[:60]] for f in written_files]
            lines.append(md_table(["Dosya", "Amaç"], rows))

        if failed_files:
            lines.append(f"\n## Başarısız Dosyalar\n\n")
            for f in failed_files:
                lines.append(f"- `{f.get('path','')}` — {f.get('error','')[:80]}\n")

        lines += ["\n---\n", "*CodeWriter Agent — otomatik üretilmiştir*\n"]
        return "".join(lines)
