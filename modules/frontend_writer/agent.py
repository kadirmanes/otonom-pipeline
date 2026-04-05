"""
Frontend Writer Agent
=====================
PRD + openapi.json (veya contract_data) uzerinden
React/Next.js + TypeScript + Tailwind CSS frontend'i yazar.

Felsefe (CW ile ayni):
  - Bir seferde tek dosya
  - Her dosyadan once kaynak dosyalar (services, types) okunur
  - "Hayali" data yok: tum tipler ve endpoint'ler backend'den turetilir
  - Eksik API alani tespit edilirse PM Agent uzerinden backend talep gonderilir

Giris kaynak onceligi (stale contract korunmasi):
  1. app/backend/openapi.json        (en guncel — FastAPI generate)
  2. output/<proje>/CT_CONTEXT.md    (CT derlemesi)
  3. 035_contract_data.json          (sadece naming/model icin)

Cikti:
  app/frontend/
    src/
      types/api.ts            — Tum API model tipleri
      services/               — Her router icin ayri servis dosyasi
        authService.ts
        netResultsService.ts
        ...
      hooks/                  — useQuery/useMutation sarmalayicilari
        useAuth.ts
        useRecommendations.ts
        ...
      pages/                  — Sayfa bilesenleri (React Router)
        LoginPage.tsx
        NetResultsPage.tsx
        RecommendationsPage.tsx
        FavoritesPage.tsx
      components/             — Yeniden kullanilabilir UI bilesenleri
        Navbar.tsx
        RecommendationCard.tsx
        ScoreForm.tsx
      App.tsx
      main.tsx
    package.json
    tsconfig.json
    tailwind.config.js
    vite.config.ts
"""

import json
import os
import re
import time
from pathlib import Path
from typing import Optional

from core.base_agent import BaseAgent
from core.tools import write_file, ensure_dir, read_file

# ---------------------------------------------------------------------------
# Sistem promptlari
# ---------------------------------------------------------------------------

SYSTEM_TS = """Sen uzman bir React + TypeScript geliştiricisisin.
Tailwind CSS kullanan, production-kalitesinde frontend kodu yazarsın.

KURALLAR:
- Tüm API çağrılarında backend'in gerçek endpoint ve tiplerini kullan
- Hiçbir zaman mock/fake data oluşturma
- TypeScript tip güvenliğini koru (any kullanma)
- Tailwind class'larıyla stillendir, ayrı CSS yazma
- Her component default export olmalı
- Dosyayı bitirince ## END_OF_FILE ## yaz
- Açıklama veya markdown ekleme, sadece kod"""

SYSTEM_TYPES = """Sen TypeScript tip tanımlama uzmanısın.
Verilen OpenAPI/JSON şemasından doğru TypeScript interface ve type'ları üretirsin.
Sadece tip tanımları yaz, başka hiçbir şey ekleme.
Dosyayı ## END_OF_FILE ## ile bitir."""

SYSTEM_UPDATE = """Sen uzman bir React + TypeScript geliştiricisisin.
Mevcut bir frontend dosyasını, yeni backend değişikliğine göre MINIMAL YAMAYLA güncellersin.
Dosyanın genel yapısını, stilini ve mantığını koru.
Sadece değişen kısmı güncelle.
## END_OF_FILE ## ile bitir."""

# ---------------------------------------------------------------------------
# Dosya plani sabiti
# ---------------------------------------------------------------------------

# Her proje icin temel dosyalar + YKS'ye ozgu sayfalar
BASE_FILE_PLAN = [
    # Altyapi
    {"path": "src/types/api.ts",               "kind": "types",    "priority": 1, "desc": "Tum backend model ve response tipleri"},
    {"path": "src/lib/apiClient.ts",            "kind": "infra",    "priority": 2, "desc": "Axios instance, interceptor, token yonetimi"},
    {"path": "src/services/authService.ts",     "kind": "service",  "priority": 3, "desc": "register, login, logout, getProfile"},
    {"path": "src/services/netResultsService.ts","kind": "service", "priority": 4, "desc": "TYT/AYT net kaydetme, listeleme, guncelleme"},
    {"path": "src/services/recommendationService.ts","kind": "service","priority": 5,"desc": "Oneri olusturma, listeleme, detay"},
    {"path": "src/services/favoriteService.ts", "kind": "service",  "priority": 6, "desc": "Favori ekleme, listeleme, silme"},
    {"path": "src/services/preferenceService.ts","kind": "service", "priority": 7, "desc": "Tercih kaydetme ve getirme"},
    # Hook'lar
    {"path": "src/hooks/useAuth.ts",            "kind": "hook",     "priority": 8, "desc": "Auth durumu, login/logout hook'u"},
    {"path": "src/hooks/useRecommendations.ts", "kind": "hook",     "priority": 9, "desc": "Oneri listesi ve olusturma hook'u"},
    # Paylasilabilir bilesenler
    {"path": "src/components/Navbar.tsx",       "kind": "component","priority": 10,"desc": "Navigasyon cubugu, kullanici bilgisi"},
    {"path": "src/components/ScoreForm.tsx",    "kind": "component","priority": 11,"desc": "TYT/AYT net giris formu (30+ alan)"},
    {"path": "src/components/RecommendationCard.tsx","kind": "component","priority": 12,"desc": "Tek oneri karti, universite/bolum/puan"},
    {"path": "src/components/FavoriteButton.tsx","kind": "component","priority": 13,"desc": "Favoriye ekle/cikar dugmesi"},
    # Sayfalar
    {"path": "src/pages/LoginPage.tsx",         "kind": "page",     "priority": 14,"desc": "Giris ve kayit sekmeleri"},
    {"path": "src/pages/DashboardPage.tsx",     "kind": "page",     "priority": 15,"desc": "Ana panel: puan ozeti, son oneriler"},
    {"path": "src/pages/NetResultsPage.tsx",    "kind": "page",     "priority": 16,"desc": "Net girisi ve gecmis sonuclar tablosu"},
    {"path": "src/pages/RecommendationsPage.tsx","kind": "page",    "priority": 17,"desc": "Oneri listesi, filtreleme, siralamaone"},
    {"path": "src/pages/FavoritesPage.tsx",     "kind": "page",     "priority": 18,"desc": "Favori bolumler, notlar, arsiv"},
    {"path": "src/pages/PreferencesPage.tsx",   "kind": "page",     "priority": 19,"desc": "Tercih ayarlari: sehir, tur, burs"},
    # Uygulama giris
    {"path": "src/App.tsx",                     "kind": "app",      "priority": 20,"desc": "Router, protected routes, theme"},
    {"path": "src/main.tsx",                    "kind": "app",      "priority": 21,"desc": "React entry point"},
    # Konfigurasyon
    {"path": "package.json",                    "kind": "config",   "priority": 22,"desc": "Dependencies: react, typescript, vite, tailwind, axios"},
    {"path": "tsconfig.json",                   "kind": "config",   "priority": 23,"desc": "TypeScript derleyici ayarlari"},
    {"path": "tailwind.config.js",              "kind": "config",   "priority": 24,"desc": "Tailwind tema ayarlari"},
    {"path": "vite.config.ts",                  "kind": "config",   "priority": 25,"desc": "Vite dev server, proxy /api -> backend"},
    {"path": "index.html",                      "kind": "config",   "priority": 26,"desc": "HTML giris noktasi"},
]


# ---------------------------------------------------------------------------
# FrontendWriterAgent
# ---------------------------------------------------------------------------

class FrontendWriterAgent(BaseAgent):
    """
    Backend API'yi analiz ederek eksiksiz React/TS frontend'i yazar.

    run() girdisi:
        {
            "project_name"   : str,
            "project_dir"    : str,   # output/tercih
            "customer_idea"  : str,
            "file_plan"      : list,  # opsiyonel, yoksa BASE_FILE_PLAN kullanilir
            "update_request" : dict,  # {"file": "...", "change": "..."} — incremental mod
            "impact_report"  : dict,  # ImpactAnalyzer ciktisi (incremental mod icin)
        }
    """

    name = "FrontendWriterAgent"
    step = "FW"
    output_file = "fw_report.md"

    def run(self, input_data: dict) -> dict:
        self._section("Frontend Yazici")

        project_name   = input_data.get("project_name", "Proje")
        project_dir    = input_data.get("project_dir",
                         os.path.join("output", project_name.lower()))
        idea           = input_data.get("customer_idea", "")
        update_request = input_data.get("update_request")  # incremental mod
        impact_report  = input_data.get("impact_report", {})

        frontend_dir = os.path.join(project_dir, "app", "frontend")
        ensure_dir(frontend_dir)

        # 1. API kontratini yukle
        api_context = self._load_api_context(project_dir)
        if not api_context:
            self._log("API kontrati bulunamadi — PM'e eskalasyon gerekiyor", "err")
            return {
                **input_data,
                "error": "API kontrati eksik. Backend oncelikle tamamlanmali.",
                "final_status": "blocked",
            }

        self._log(f"API kontrati yuklendi: {api_context['source']}")
        self._log(f"  {len(api_context['endpoints'])} endpoint, "
                  f"{len(api_context['models'])} model")

        # 2. Incremental guncelleme modu
        if update_request:
            return self._run_incremental(
                update_request, impact_report, api_context,
                frontend_dir, project_dir, input_data
            )

        # 3. Tam yazim modu
        return self._run_full(
            project_name, idea, api_context,
            frontend_dir, project_dir, input_data
        )

    # ------------------------------------------------------------------
    # Tam yazim modu
    # ------------------------------------------------------------------

    def _run_full(
        self,
        project_name: str,
        idea: str,
        api_context: dict,
        frontend_dir: str,
        project_dir: str,
        input_data: dict,
    ) -> dict:
        file_plan = input_data.get("file_plan") or BASE_FILE_PLAN
        self._log(f"{len(file_plan)} dosya yazilacak...")

        written_files: list[dict] = []
        failed_files:  list[dict] = []
        written_context: dict[str, str] = {}   # path → kod ozeti (import bagi icin)

        for i, spec in enumerate(sorted(file_plan, key=lambda x: x.get("priority", 99)), 1):
            fpath = spec["path"]
            desc  = spec.get("desc", "")
            kind  = spec.get("kind", "")
            self._log(f"[{i}/{len(file_plan)}] {fpath}")

            code = self._write_single(
                fpath         = fpath,
                description   = desc,
                kind          = kind,
                api_context   = api_context,
                project_name  = project_name,
                idea          = idea,
                written_ctx   = written_context,
            )

            if code and not code.startswith("HATA"):
                full = os.path.join(frontend_dir, fpath.replace("/", os.sep))
                ensure_dir(os.path.dirname(full))
                write_file(full, code)
                written_files.append({"path": fpath, "full_path": full, "desc": desc})
                written_context[fpath] = self._code_summary(code)
                self._log(f"  OK: {fpath}", "ok")
            else:
                failed_files.append({"path": fpath, "error": code})
                self._log(f"  HATA: {fpath}", "err")

            # Rate-limit koruması
            if i < len(file_plan):
                time.sleep(2)

        # Rapor
        report = self._build_report(project_name, written_files, failed_files)
        report_path = self.save_output(report)

        result = {
            **input_data,
            "frontend_dir"  : frontend_dir,
            "written_files" : written_files,
            "failed_files"  : failed_files,
            "final_status"  : "ok" if not failed_files else "partial",
            "report_path"   : report_path,
        }
        self.save_json(result, "fw_data.json")
        self._log(f"Tamamlandi: {len(written_files)} OK / {len(failed_files)} basarisiz", "ok")
        return result

    # ------------------------------------------------------------------
    # Incremental guncelleme modu  (UpdateWriter mantigi, frontend icin)
    # ------------------------------------------------------------------

    def _run_incremental(
        self,
        update_request: dict,
        impact_report: dict,
        api_context: dict,
        frontend_dir: str,
        project_dir: str,
        input_data: dict,
    ) -> dict:
        """
        ImpactAnalyzer'dan gelen etki raporuna gore sadece ilgili
        frontend dosyalarini gunceller.
        """
        target_file  = update_request.get("file", "")
        change_desc  = update_request.get("change", "")
        self._log(f"Incremental guncelleme: {target_file}", "warn")
        self._log(f"  Degisiklik: {change_desc}")

        full_path = os.path.join(frontend_dir, target_file.replace("/", os.sep))
        if not os.path.exists(full_path):
            self._log(f"  Dosya yok, yeni yaziliyor: {target_file}", "warn")
            spec = next(
                (s for s in BASE_FILE_PLAN if s["path"] == target_file),
                {"path": target_file, "desc": change_desc, "kind": "component"}
            )
            code = self._write_single(
                fpath        = target_file,
                description  = spec.get("desc", change_desc),
                kind         = spec.get("kind", "component"),
                api_context  = api_context,
                project_name = input_data.get("project_name", ""),
                idea         = input_data.get("customer_idea", ""),
                written_ctx  = {},
            )
        else:
            existing = read_file(full_path)
            code = self._patch_file(
                fpath         = target_file,
                existing_code = existing,
                change_desc   = change_desc,
                api_context   = api_context,
                impact_report = impact_report,
            )

        if code and not code.startswith("HATA"):
            ensure_dir(os.path.dirname(full_path))
            write_file(full_path, code)
            self._log(f"  Guncellendi: {target_file}", "ok")
            status = "ok"
        else:
            self._log(f"  Guncelleme basarisiz: {target_file}", "err")
            status = "error"

        report_path = self.save_output(
            f"# FW Incremental Raporu\n\n"
            f"Dosya: `{target_file}`\nDegisiklik: {change_desc}\nDurum: {status}\n"
        )
        result = {
            **input_data,
            "updated_file" : target_file,
            "final_status" : status,
            "report_path"  : report_path,
        }
        self.save_json(result, "fw_data.json")
        return result

    # ------------------------------------------------------------------
    # Tek dosya yazimi
    # ------------------------------------------------------------------

    def _write_single(
        self,
        fpath: str,
        description: str,
        kind: str,
        api_context: dict,
        project_name: str,
        idea: str,
        written_ctx: dict,
    ) -> str:
        """LLM ile tek bir frontend dosyasi uretir."""

        # Bagimli dosya ozetlerini topla
        dep_summary = self._gather_deps(fpath, written_ctx)

        # Tip dosyalari icin ozel prompt
        if kind == "types" or fpath.endswith("api.ts"):
            return self._write_types(api_context)

        # Konfigurasyon dosyalari icin kisa prompt
        if kind == "config":
            return self._write_config(fpath, description, api_context)

        # Dil belirleme
        lang = "TypeScript" if fpath.endswith((".ts", ".tsx")) else (
               "JSX" if fpath.endswith(".jsx") else
               "JavaScript" if fpath.endswith(".js") else "text")

        endpoint_summary = self._relevant_endpoints(fpath, api_context["endpoints"])
        model_summary    = self._model_types_block(api_context["models"])

        prompt = f"""Proje: {project_name}
Fikir: {idea}
Framework: React + TypeScript + Tailwind CSS + Vite + React Router v6

Yazilacak dosya: `{fpath}` ({lang})
Amaci: {description}

## BACKEND API (KAYNAK GERCEK — BUNU KULLAN)
Base URL: http://localhost:8000
Auth: Bearer token (localStorage'da "access_token" key'i)

Ilgili endpoint'ler:
{endpoint_summary}

## TYPESCRIPT TİPLERİ (src/types/api.ts'den)
{model_summary[:1200]}

## MEVCUT DOSYA ÖZETLERİ (import bağlamı)
{dep_summary or "(henüz yok)"}

## GEREKSINIMLER
- Tum API cagrilarini src/lib/apiClient kullanarak yap
- Hata durumlarini kullaniciya goster (toast veya inline mesaj)
- Loading state'i goster (spinner veya skeleton)
- Tailwind ile responsive tasarim
- TypeScript: any kullanma, backend tiplerini import et

Sadece `{fpath}` dosyasinin TAM kodunu yaz. ## END_OF_FILE ## ile bitir."""

        system = SYSTEM_TS
        raw = self.think_local(prompt, system=system)
        return self._clean(raw)

    def _write_types(self, api_context: dict) -> str:
        """src/types/api.ts — tum backend tiplerini TypeScript'e donustur."""
        models_json = json.dumps(api_context["models"], ensure_ascii=False, indent=2)
        endpoints_json = json.dumps(
            [{"method": e.get("method"), "path": e.get("path"),
              "description": e.get("description", "")[:60]}
             for e in api_context["endpoints"]],
            ensure_ascii=False, indent=2
        )
        prompt = f"""Backend'deki tum model ve endpoint'lerden TypeScript tip tanimlari uret.

Modeller (DB schema):
{models_json[:3000]}

Endpoint'ler:
{endpoints_json[:1500]}

Kurallar:
- Her DB tablosu icin bir interface yaz (ornek: User, StudentExamResult)
- Her CREATE islemi icin bir ...CreateRequest tipi
- Her UPDATE islemi icin bir ...UpdateRequest tipi (Partial<...>)
- API response'lari icin bir ...Response tipi
- Login icin TokenResponse (access_token, token_type)
- Genel: ApiError, PaginatedResponse<T>
- Tum tipleri export et
## END_OF_FILE ## ile bitir."""
        raw = self.think_local(prompt, system=SYSTEM_TYPES)
        return self._clean(raw)

    def _write_config(self, fpath: str, description: str, api_context: dict) -> str:
        """package.json, tsconfig.json, tailwind.config.js, vite.config.ts vb."""
        fname = os.path.basename(fpath)
        configs = {
            "package.json": self._package_json_template(),
            "tsconfig.json": self._tsconfig_template(),
            "tailwind.config.js": self._tailwind_template(),
            "vite.config.ts": self._vite_template(),
            "index.html": self._index_html_template(),
        }
        if fname in configs:
            return configs[fname]

        # Bilinmeyen config: LLM'e gonder
        prompt = f"Yaz: {fpath} — {description}\n## END_OF_FILE ## ile bitir."
        raw = self.think_local(prompt, system=SYSTEM_TS)
        return self._clean(raw)

    def _patch_file(
        self,
        fpath: str,
        existing_code: str,
        change_desc: str,
        api_context: dict,
        impact_report: dict,
    ) -> str:
        """Mevcut dosyayi minimal yamalayla gunceller (UpdateWriter mantigi)."""
        endpoint_summary = self._relevant_endpoints(fpath, api_context["endpoints"])
        changed_backend  = ", ".join(impact_report.get("changed_files", [])[:3])

        prompt = f"""Mevcut frontend dosyasi:
```tsx
{existing_code[:4000]}
{'... (kesildi)' if len(existing_code) > 4000 else ''}
```

Backend degisikligi: {change_desc}
Degisen backend dosyalari: {changed_backend or 'bilinmiyor'}

Guncel backend endpoint'leri:
{endpoint_summary}

TALIMAT:
- Dosyanin genel yapisini ve stilini KORU
- Sadece degisiklikle ilgili kisimlari guncelle
- Yeni/degisen tipleri src/types/api.ts'den import et
- Bozmadan, minimum degisiklikle guncelle
## END_OF_FILE ## ile bitir."""
        raw = self.think_local(prompt, system=SYSTEM_UPDATE)
        return self._clean(raw)

    # ------------------------------------------------------------------
    # API kontrati yukleme (kaynak oncelik sirasi)
    # ------------------------------------------------------------------

    def _load_api_context(self, project_dir: str) -> Optional[dict]:
        """
        Kaynak onceligi:
          1. app/backend/openapi.json
          2. CT_CONTEXT.md
          3. 035_contract_data.json
        """
        # 1. openapi.json
        openapi_path = os.path.join(project_dir, "app", "backend", "openapi.json")
        if os.path.exists(openapi_path):
            try:
                spec = json.loads(Path(openapi_path).read_text(encoding="utf-8"))
                return self._parse_openapi(spec)
            except Exception as e:
                self._log(f"openapi.json okunamadi: {e}", "warn")

        # 2. CT_CONTEXT.md
        ct_ctx_path = os.path.join(project_dir, "CT_CONTEXT.md")
        if os.path.exists(ct_ctx_path):
            try:
                content = Path(ct_ctx_path).read_text(encoding="utf-8")
                return self._parse_ct_context(content)
            except Exception as e:
                self._log(f"CT_CONTEXT.md okunamadi: {e}", "warn")

        # 3. contract_data.json
        contract_path = os.path.join(project_dir, "035_contract_data.json")
        if os.path.exists(contract_path):
            try:
                data = json.loads(Path(contract_path).read_text(encoding="utf-8"))
                return self._parse_contract(data)
            except Exception as e:
                self._log(f"contract_data.json okunamadi: {e}", "warn")

        return None

    def _parse_openapi(self, spec: dict) -> dict:
        """OpenAPI 3.x spec'inden endpoint ve model listesi cikar."""
        endpoints = []
        for path, methods in spec.get("paths", {}).items():
            for method, info in methods.items():
                if method in ("get", "post", "put", "delete", "patch"):
                    endpoints.append({
                        "method"     : method.upper(),
                        "path"       : path,
                        "description": info.get("summary", info.get("description", "")),
                        "request_body": str(info.get("requestBody", {}))[:200],
                        "responses"  : list(info.get("responses", {}).keys()),
                    })
        models = []
        for name, schema in spec.get("components", {}).get("schemas", {}).items():
            props = schema.get("properties", {})
            models.append({
                "name"      : name,
                "properties": list(props.keys()),
                "required"  : schema.get("required", []),
            })
        return {"source": "openapi.json", "endpoints": endpoints, "models": models}

    def _parse_ct_context(self, content: str) -> dict:
        """CT_CONTEXT.md'den endpoint ve schema bilgisi cik."""
        endpoints: list[dict] = []
        models:    list[dict] = []

        # Endpoint satirlari: "POST /api/v1/..." biciminde
        for line in content.splitlines():
            m = re.match(r'\s*(GET|POST|PUT|DELETE|PATCH)\s+(/\S+)', line)
            if m:
                endpoints.append({
                    "method": m.group(1),
                    "path"  : m.group(2),
                    "description": line.strip(),
                })

        # Schema class'lari: "class UserCreate(BaseModel):" biciminde
        for m in re.finditer(r'class\s+(\w+)\s*\(', content):
            models.append({"name": m.group(1), "properties": [], "required": []})

        return {"source": "CT_CONTEXT.md", "endpoints": endpoints, "models": models}

    def _parse_contract(self, data: dict) -> dict:
        """035_contract_data.json'dan endpoint ve model listesi cikar."""
        endpoints = data.get("api_endpoints", [])
        tables    = data.get("database_schema", {}).get("tables", [])
        contract  = data.get("contract", {})

        models = []
        for table in tables:
            models.append({
                "name"      : table.get("name", ""),
                "properties": [c.get("name") for c in table.get("columns", [])],
                "required"  : [],
            })
        # Contract model isimleri ekle
        for mname in contract.get("model_names", []):
            if not any(m["name"] == mname for m in models):
                models.append({"name": mname, "properties": [], "required": []})

        return {"source": "contract_data.json", "endpoints": endpoints, "models": models}

    # ------------------------------------------------------------------
    # Prompt yardimcilari
    # ------------------------------------------------------------------

    def _relevant_endpoints(self, fpath: str, endpoints: list) -> str:
        """Dosya adina gore ilgili endpoint'leri filtrele."""
        fname_lower = os.path.basename(fpath).lower().replace(".ts", "").replace(".tsx", "")

        # Service dosyalari icin kesin eslesme
        mapping = {
            "authservice"          : ["/auth"],
            "netresultsservice"    : ["/net-result", "/exam"],
            "recommendationservice": ["/recommendation"],
            "favoriteservice"      : ["/favorite"],
            "preferenceservice"    : ["/preference"],
        }
        filter_paths = mapping.get(fname_lower)

        if filter_paths:
            matched = [
                e for e in endpoints
                if any(p in e.get("path", "") for p in filter_paths)
            ]
            return self._fmt_endpoints(matched or endpoints[:8])

        # Sayfa dosyalari: genel endpoint ozeti
        return self._fmt_endpoints(endpoints[:12])

    def _fmt_endpoints(self, endpoints: list) -> str:
        lines = []
        for e in endpoints:
            req = e.get("request_body", "")[:80] if e.get("request_body") else ""
            line = f"  {e.get('method','?')} {e.get('path','?')}"
            if e.get("description"):
                line += f" — {e['description'][:60]}"
            if req and req != "{}":
                line += f"\n    Body: {req}"
            lines.append(line)
        return "\n".join(lines)

    def _model_types_block(self, models: list) -> str:
        """Model listesini kisa TS interface ornekleri olarak goster."""
        lines = []
        for m in models[:12]:
            props = m.get("properties", [])
            lines.append(f"interface {m['name']} {{ {', '.join(f'{p}: ...' for p in props[:6])} }}")
        return "\n".join(lines)

    def _gather_deps(self, fpath: str, written_ctx: dict) -> str:
        """Daha once yazilan bagimli dosyalarin ozetlerini topla."""
        # Oncelik sirasi: types → lib → services → hooks → components
        priority_prefixes = [
            "src/types/", "src/lib/", "src/services/", "src/hooks/", "src/components/"
        ]
        parts = []
        for prefix in priority_prefixes:
            for wpath, summary in written_ctx.items():
                if wpath.startswith(prefix) and wpath != fpath:
                    parts.append(f"// {wpath}\n{summary[:300]}")
                if len(parts) >= 5:
                    break
        return "\n\n".join(parts[:5])

    def _code_summary(self, code: str) -> str:
        """Export ve import satirlarini 20 satirla ozetle."""
        lines = code.splitlines()
        important = [
            l for l in lines[:80]
            if any(l.strip().startswith(k) for k in
                   ("import ", "export ", "interface ", "type ", "const ", "function ", "class "))
        ]
        return "\n".join(important[:20])

    # ------------------------------------------------------------------
    # Sabit konfigurasyon sablonlari
    # ------------------------------------------------------------------

    def _package_json_template(self) -> str:
        return json.dumps({
            "name": "frontend",
            "version": "0.1.0",
            "private": True,
            "scripts": {
                "dev": "vite",
                "build": "tsc && vite build",
                "preview": "vite preview",
                "lint": "eslint . --ext ts,tsx --report-unused-disable-directives"
            },
            "dependencies": {
                "react": "^18.2.0",
                "react-dom": "^18.2.0",
                "react-router-dom": "^6.22.0",
                "axios": "^1.6.5",
                "@tanstack/react-query": "^5.17.0",
                "react-hook-form": "^7.49.3",
                "react-hot-toast": "^2.4.1"
            },
            "devDependencies": {
                "@types/react": "^18.2.43",
                "@types/react-dom": "^18.2.17",
                "@typescript-eslint/eslint-plugin": "^6.14.0",
                "@typescript-eslint/parser": "^6.14.0",
                "@vitejs/plugin-react": "^4.2.1",
                "autoprefixer": "^10.4.16",
                "eslint": "^8.55.0",
                "eslint-plugin-react-hooks": "^4.6.0",
                "postcss": "^8.4.32",
                "tailwindcss": "^3.4.0",
                "typescript": "^5.2.2",
                "vite": "^5.0.8"
            }
        }, indent=2, ensure_ascii=False)

    def _tsconfig_template(self) -> str:
        return json.dumps({
            "compilerOptions": {
                "target": "ES2020",
                "useDefineForClassFields": True,
                "lib": ["ES2020", "DOM", "DOM.Iterable"],
                "module": "ESNext",
                "skipLibCheck": True,
                "moduleResolution": "bundler",
                "allowImportingTsExtensions": True,
                "resolveJsonModule": True,
                "isolatedModules": True,
                "noEmit": True,
                "jsx": "react-jsx",
                "strict": True,
                "noUnusedLocals": True,
                "noUnusedParameters": True,
                "noFallthroughCasesInSwitch": True,
                "baseUrl": ".",
                "paths": {"@/*": ["src/*"]}
            },
            "include": ["src"],
            "references": [{"path": "./tsconfig.node.json"}]
        }, indent=2, ensure_ascii=False)

    def _tailwind_template(self) -> str:
        return """/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        primary: { DEFAULT: "#2563eb", dark: "#1d4ed8", light: "#3b82f6" },
        secondary: { DEFAULT: "#7c3aed", dark: "#6d28d9" },
      },
    },
  },
  plugins: [],
}
"""

    def _vite_template(self) -> str:
        return """import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import path from 'path'

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: { '@': path.resolve(__dirname, './src') },
  },
  server: {
    proxy: {
      '/api': {
        target: 'http://localhost:8000',
        changeOrigin: true,
      },
    },
  },
})
"""

    def _index_html_template(self) -> str:
        return """<!doctype html>
<html lang="tr">
  <head>
    <meta charset="UTF-8" />
    <link rel="icon" type="image/svg+xml" href="/vite.svg" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>YKS Tercih Asistanı</title>
  </head>
  <body>
    <div id="root"></div>
    <script type="module" src="/src/main.tsx"></script>
  </body>
</html>
"""

    # ------------------------------------------------------------------
    # Temizleme ve rapor
    # ------------------------------------------------------------------

    def _clean(self, raw: str) -> str:
        """Markdown kod blogu, END_OF_FILE marker temizler."""
        if not raw:
            return "HATA: Bos yanit"
        raw = raw.replace("## END_OF_FILE ##", "").strip()
        for marker in ["```typescript", "```tsx", "```jsx",
                       "```javascript", "```json", "```"]:
            if marker in raw:
                parts = raw.split(marker, 1)
                if len(parts) >= 2:
                    raw = parts[1].split("```")[0].strip()
                    break
        return raw

    def _build_report(
        self,
        project_name: str,
        written: list,
        failed: list,
    ) -> str:
        lines = [
            f"# Frontend Yazim Raporu: {project_name}",
            f"> {time.strftime('%Y-%m-%d %H:%M:%S')}",
            f"> Yazilan: **{len(written)}** | Basarisiz: **{len(failed)}**\n",
            "## Yazilan Dosyalar\n",
        ]
        for f in written:
            lines.append(f"- `{f['path']}` — {f['desc']}")
        if failed:
            lines += ["\n## Basarisiz Dosyalar\n"]
            for f in failed:
                lines.append(f"- `{f['path']}` — {f['error'][:60]}")
        lines += ["\n---", "*FrontendWriterAgent — otomatik uretilmistir*"]
        return "\n".join(lines)
