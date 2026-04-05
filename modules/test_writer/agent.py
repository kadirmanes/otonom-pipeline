"""
TEST WRITER AGENT
==================
Yazılan kodları okuyarak gerçek, çalışabilir test dosyaları üretir.

Felsefe:
- Önce KODU OKU, sonra test yaz → template değil, gerçeğe dayalı test
- Her router/modül için ayrı test dosyası
- Senaryo tablosu + test kodu birlikte üretilir
- Hem pozitif (başarılı) hem negatif (hatalı input) senaryolar

Üretilen dosyalar:
  backend/tests/
    test_main.py        ← health check, startup
    test_users.py       ← kullanıcı CRUD testleri
    test_products.py    ← ürün CRUD testleri
    conftest.py         ← pytest fixtures
  frontend/src/__tests__/
    App.test.jsx
    components/...
"""
import sys
import os
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

from core.base_agent import BaseAgent
from core.tools import write_file, ensure_dir, read_file, timestamp, md_header, md_table, md_list


SYSTEM_PROMPT = """Sen kıdemli bir QA mühendisisin. Verilen kaynak kodu okuyarak
gerçekçi, çalışabilir testler yazarsın (pytest / jest).

TEMEL KURALLAR:
- Önce kodu anla, sonra test yaz
- Edge case'leri kapsayan senaryolar ekle
- Fixture'ları temiz tut, bağımsız testler yaz
- Her test fonksiyonunun ne test ettiği açık olsun
- Dosyayı tamamen bitirdiğinde son satırda ## END_OF_FILE ## yaz

MOCK ZORUNLULUĞU (ÇOK ÖNEMLİ):
- PostgreSQL, Redis, Celery, dış API gibi bağımlılıkları DOĞRUDAN test etme
- Bunları pytest-mock veya unittest.mock ile MOCK'LA
- Veritabanı testleri için SQLite in-memory kullan (DATABASE_URL override)
- Her test bağımsız çalışabilmeli — dış servis olmadan da geçmeli
- conftest.py'de: app.dependency_overrides ile get_db'yi SQLite'a yönlendir
- openai, redis, celery çağrıları: unittest.mock.patch ile mock'la

ÖRNEK MOCK PATTERN:
```python
from unittest.mock import patch, MagicMock
@patch("routers.ai_service.openai.ChatCompletion.create")
def test_ai_endpoint(mock_openai, client):
    mock_openai.return_value = MagicMock(choices=[...])
    response = client.post("/api/v1/ai/analyze", json={...})
    assert response.status_code == 200
```"""


class TestWriterAgent(BaseAgent):
    name = "Test Yazici"
    step = "TW"
    output_file = "tw_report.md"

    def run(self, input_data: dict) -> dict:
        """
        input_data: CodeWriter çıktısı (written_files, app_dir, tech_stack...)
        return: test_files, test_scenarios, report_path
        """
        self._section("Test Yazici")

        project_name  = input_data.get("project_name", "Proje")
        app_dir       = input_data.get("app_dir", os.path.join(self.project_dir, "app"))
        written_files = input_data.get("written_files", [])
        tech_stack    = input_data.get("tech_stack", {})
        api_endpoints = input_data.get("api_endpoints", [])
        mvp           = input_data.get("mvp_scope", {})

        backend = tech_stack.get("backend", {}).get("technology", "fastapi").lower()
        is_python = "fastapi" in backend or "flask" in backend or "django" in backend

        # Test klasörü
        test_dir = os.path.join(app_dir, "backend", "tests")
        ensure_dir(test_dir)

        test_files     = []
        test_scenarios = []

        # ── 1. Kaynak dosyaları grupla ───────────────────────────────────────
        source_groups = self._group_source_files(written_files, app_dir)
        self._log(f"{len(source_groups)} dosya grubu bulundu.")

        # ── 2. conftest.py / test setup ─────────────────────────────────────
        if is_python:
            conftest_path = os.path.join(test_dir, "conftest.py")
            if os.path.exists(conftest_path):
                self._log("conftest.py zaten var, atlanıyor.", "ok")
                test_files.append({"path": "backend/tests/conftest.py",
                                   "type": "fixture", "full_path": conftest_path})
            else:
                conftest = self._write_conftest(app_dir, source_groups)
                if conftest:
                    write_file(conftest_path, conftest)
                    test_files.append({"path": "backend/tests/conftest.py",
                                       "type": "fixture", "full_path": conftest_path})
                    self._log("conftest.py yazildi.", "ok")

        # Diskteki mevcut test dosyalarını önceden tara
        existing_tests = set()
        if os.path.isdir(test_dir):
            existing_tests = {f for f in os.listdir(test_dir) if f.endswith(".py") or f.endswith(".js")}
        self._log(f"  Mevcut test dosyaları: {existing_tests}")

        # ── 3. Her grup için test dosyası ────────────────────────────────────
        for group_name, group_info in source_groups.items():
            fname = f"test_{group_name.lower().replace('-','_')}.py" if is_python \
                    else f"{group_name}.test.js"
            fpath = os.path.join(test_dir, fname)

            # Zaten yazılmışsa atla
            if fname in existing_tests or os.path.exists(fpath):
                self._log(f"  ⏭ {fname} zaten var, atlanıyor.")
                test_files.append({
                    "path":      f"backend/tests/{fname}",
                    "full_path": fpath,
                    "group":     group_name,
                    "type":      "pytest" if is_python else "jest",
                })
                continue

            self._log(f"Test yaziliyor: {group_name}...")
            time.sleep(10)

            scenarios, test_code = self._write_test_file(
                group_name  = group_name,
                source_code = group_info.get("code", ""),
                source_path = group_info.get("path", ""),
                api_endpoints = [
                    e for e in api_endpoints
                    if group_name.lower() in e.get("path", "").lower()
                ] or api_endpoints[:3],
                is_python   = is_python,
            )

            if test_code:
                write_file(fpath, test_code)
                test_files.append({
                    "path":      f"backend/tests/{fname}",
                    "full_path": fpath,
                    "group":     group_name,
                    "type":      "pytest" if is_python else "jest",
                })
                test_scenarios.extend(scenarios)
                self._log(f"  ✓ {fname} ({len(scenarios)} senaryo)", "ok")

        # ── 4. Ana uygulama smoke testi ──────────────────────────────────────
        smoke_path = os.path.join(test_dir, "test_smoke.py" if is_python else "smoke.test.js")
        if os.path.exists(smoke_path):
            self._log("Smoke test zaten var, atlanıyor.", "ok")
            test_files.append({
                "path": f"backend/tests/{'test_smoke.py' if is_python else 'smoke.test.js'}",
                "full_path": smoke_path,
                "type": "smoke",
            })
        else:
            smoke = self._write_smoke_test(app_dir, is_python, api_endpoints)
            if smoke:
                write_file(smoke_path, smoke)
                test_files.append({
                    "path": f"backend/tests/{'test_smoke.py' if is_python else 'smoke.test.js'}",
                    "full_path": smoke_path,
                    "type": "smoke",
                })
                self._log("Smoke test yazildi.", "ok")

        # ── Rapor ────────────────────────────────────────────────────────────
        report = self._build_report(project_name, test_files, test_scenarios)
        report_path = self.save_output(report)

        result = {
            **input_data,
            "test_dir":       test_dir,
            "test_files":     test_files,
            "test_scenarios": test_scenarios,
            "report_path":    report_path,
        }
        self.save_json(result, "tw_data.json")
        self._log(f"{len(test_files)} test dosyasi, {len(test_scenarios)} senaryo.", "ok")
        return result

    # ── Kaynak Dosya Gruplama ─────────────────────────────────────────────────

    def _group_source_files(self, written_files: list, app_dir: str) -> dict:
        """
        Yazılan dosyaları modüle göre grupla.
        routers/users.py → {"users": {path, code}}
        """
        groups = {}
        priority_paths = ["router", "route", "model", "schema", "service"]

        for f in written_files:
            path = f.get("path", "")
            full_path = f.get("full_path", os.path.join(app_dir, path))

            # Sadece backend Python/JS dosyaları
            if not ("backend" in path or "src" in path):
                continue
            ext = os.path.splitext(path)[1]
            if ext not in (".py", ".js", ".ts"):
                continue
            # Test dosyalarını atla
            if "test" in path.lower():
                continue

            # Grup adını çıkar
            basename = os.path.splitext(os.path.basename(path))[0]
            if basename in ("main", "index", "__init__", "app", "server"):
                group_name = "main"
            elif basename in ("database", "db", "connection"):
                continue  # db bağlantısı ayrı test etme
            else:
                group_name = basename

            # Kodu oku
            code = ""
            if os.path.exists(full_path):
                try:
                    code = read_file(full_path)
                except Exception:
                    code = ""

            if group_name not in groups or len(code) > len(groups[group_name].get("code", "")):
                groups[group_name] = {"path": path, "code": code, "full_path": full_path}

        return groups

    # ── conftest.py ───────────────────────────────────────────────────────────

    def _write_conftest(self, app_dir: str, source_groups: dict) -> str:
        """pytest conftest.py — TestClient fixture'ı."""
        import ast
        main_group = source_groups.get("main", {})
        main_code  = main_group.get("code", "")[:800]

        prompt = f"""FastAPI uygulamasi icin pytest conftest.py yaz.

Ana dosya icerigi (ozet):
```python
{main_code}
```

conftest.py ZORUNLU OLARAK sunlari icermeli:
1. SQLite in-memory test veritabani:
   - SQLALCHEMY_DATABASE_URL = "sqlite:///./test.db"
   - engine = create_engine(url, connect_args={{"check_same_thread": False}})
   - app.dependency_overrides[get_db] = override_get_db ile PostgreSQL'i devre disi birak

2. TestClient fixture'i:
   - @pytest.fixture def client(): yield TestClient(app)

3. Ornek test verisi fixture'lari (kullanici, icerik vs.)

4. Dis servis mock'lari:
   - @pytest.fixture(autouse=True) ile openai, redis gibi servisleri otomatik mock'la
   - from unittest.mock import patch, MagicMock kullan

SADECE Python kodunu yaz, baska hicbir sey ekleme.
Dosyayi tamamen bitirince son satira ## END_OF_FILE ## yaz."""

        raw = self.think_local(prompt, system=SYSTEM_PROMPT)

        # END_OF_FILE continuation loop
        for _ in range(3):
            if "## END_OF_FILE ##" in raw:
                raw = raw.split("## END_OF_FILE ##")[0]
                break
            continuation = self.think_local(
                f"Asagidaki Python dosyasi yarida kesildi. Kaldigi yerden devam et:\n```python\n{raw[-500:]}\n```\nDevami yaz, ## END_OF_FILE ## ile bitir.",
                system=SYSTEM_PROMPT
            )
            raw = raw + continuation

        code = self._extract_code(raw)

        # Buffer Manager — ast.parse ile truncation kontrolü
        try:
            ast.parse(code)
        except SyntaxError:
            lines = code.splitlines(keepends=True)
            for i in range(len(lines), 0, -1):
                try:
                    ast.parse("".join(lines[:i]))
                    code = "".join(lines[:i])
                    break
                except SyntaxError:
                    continue
            else:
                code = ""

        return code

    # ── Tek Modül Test Dosyası ────────────────────────────────────────────────

    def _write_test_file(self, group_name, source_code, source_path,
                         api_endpoints, is_python) -> tuple:
        """
        1. Senaryo listesini JSON ile al (kod yok, sadece metadata)
        2. Test kodunu düz metin ile al
        Dönüş: (scenarios_list, test_code_str)
        """
        if not source_code:
            return [], ""

        lang = "pytest (Python)" if is_python else "Jest (JavaScript)"

        ep_lines = "\n".join(
            f"  {e.get('method','')} {e.get('path','')}: {e.get('description','')}"
            for e in api_endpoints
        )

        # ── Adım 1: Sadece senaryo metadata (JSON, kod yok) ─────────────────
        scen_result = self.think_json_local(f"""
Asagidaki kaynak kodu icin TEST SENARYOLARI listesi cikar.
Kod YAZMA — sadece senaryo baslik ve aciklamalari.

Dosya: {source_path}
Kaynak kod (ilk 1500 karakter):
{source_code[:1500]}

JSON don:
{{
  "scenarios": [
    {{"id": "TC-001", "title": "basarili okuma", "type": "integration",
      "input": "gecerli id", "expected": "200 + JSON", "positive": true}},
    {{"id": "TC-002", "title": "gecersiz id", "type": "integration",
      "input": "olmayan id", "expected": "404", "positive": false}}
  ]
}}""", system=SYSTEM_PROMPT)

        scenarios = scen_result.get("scenarios", [])

        # ── Adım 2: Test kodu düz metin olarak ──────────────────────────────
        import ast

        raw_code = self.think_local(f"""Asagidaki kaynak kodu icin {lang} test dosyasi yaz.

Dosya: {source_path}
Kaynak kod:
```
{source_code[:2500]}
```

API endpoint'leri:
{ep_lines or '  (bilinmiyor)'}

Kurallar:
- conftest.py'deki 'client' fixture'ini kullan
- Her senaryo icin ayri test fonksiyonu
- Pozitif ve negatif durumlar dahil
- Import satirlari ekle

SADECE Python test kodunu yaz, aciklama ekleme.
Dosyayi tamamen bitirince son satira ## END_OF_FILE ## yaz.""", system=SYSTEM_PROMPT)

        # END_OF_FILE continuation loop
        for _ in range(3):
            if "## END_OF_FILE ##" in raw_code:
                raw_code = raw_code.split("## END_OF_FILE ##")[0]
                break
            continuation = self.think_local(
                f"Asagidaki Python test dosyasi yarida kesildi. Kaldigi yerden devam et:\n```python\n{raw_code[-500:]}\n```\nDevami yaz, ## END_OF_FILE ## ile bitir.",
                system=SYSTEM_PROMPT
            )
            raw_code = raw_code + continuation

        test_code = self._extract_code(raw_code)

        # Buffer Manager — ast.parse ile truncation kontrolü
        try:
            ast.parse(test_code)
        except SyntaxError:
            lines = test_code.splitlines(keepends=True)
            for i in range(len(lines), 0, -1):
                try:
                    ast.parse("".join(lines[:i]))
                    test_code = "".join(lines[:i])
                    break
                except SyntaxError:
                    continue
            else:
                test_code = ""

        return scenarios, test_code

    # ── Smoke Test ───────────────────────────────────────────────────────────

    def _write_smoke_test(self, app_dir: str, is_python: bool, api_endpoints: list) -> str:
        """Temel endpoint'lerin çalışıp çalışmadığını test eden smoke testi."""
        ep_list = "\n".join(
            f"  {e.get('method','')} {e.get('path','')}: {e.get('description','')}"
            for e in api_endpoints[:8]
        )

        import ast

        raw = self.think_local(f"""Asagidaki endpoint'ler icin smoke testi yaz ({'pytest' if is_python else 'Jest'}).

Smoke testi sadece sunlari kontrol eder:
1. Uygulama basliyor mu? (/ veya /health endpoint)
2. Her endpoint 5xx donmuyor mu?
3. Yanit JSON formatinda mi?

Endpoint'ler:
{ep_list or '  GET / — ana sayfa'}

conftest.py'deki 'client' fixture'ini kullan.
SADECE Python test kodunu yaz.
Dosyayi tamamen bitirince son satira ## END_OF_FILE ## yaz.""", system=SYSTEM_PROMPT)

        # END_OF_FILE continuation loop
        for _ in range(3):
            if "## END_OF_FILE ##" in raw:
                raw = raw.split("## END_OF_FILE ##")[0]
                break
            continuation = self.think_local(
                f"Asagidaki Python smoke test yarida kesildi. Kaldigi yerden devam et:\n```python\n{raw[-500:]}\n```\nDevami yaz, ## END_OF_FILE ## ile bitir.",
                system=SYSTEM_PROMPT
            )
            raw = raw + continuation

        code = self._extract_code(raw)

        # Buffer Manager
        try:
            ast.parse(code)
        except SyntaxError:
            lines = code.splitlines(keepends=True)
            for i in range(len(lines), 0, -1):
                try:
                    ast.parse("".join(lines[:i]))
                    code = "".join(lines[:i])
                    break
                except SyntaxError:
                    continue
            else:
                code = ""

        return code

    # ── Yardımcı: Kod Bloğu Çıkar ────────────────────────────────────────────

    def _extract_code(self, raw: str) -> str:
        """Markdown kod bloğu varsa temizle, yoksa ham metni döndür."""
        if not raw:
            return ""
        clean = raw.strip()
        for marker in ["```python", "```javascript", "```jsx", "```tsx", "```"]:
            if marker in clean:
                parts = clean.split(marker, 1)
                if len(parts) >= 2:
                    clean = parts[1].split("```")[0].strip()
                    break
        return clean

    # ── Rapor ─────────────────────────────────────────────────────────────────

    def _build_report(self, project_name, test_files, scenarios) -> str:
        pos = sum(1 for s in scenarios if s.get("positive"))
        neg = len(scenarios) - pos

        lines = [
            md_header(f"Test Yazım Raporu: {project_name}"),
            f"> {timestamp()}\n",
            f"> Dosya: **{len(test_files)}** | Senaryo: **{len(scenarios)}** "
            f"(✅ {pos} pozitif / ❌ {neg} negatif)\n",

            "\n## Test Dosyaları\n\n",
        ]
        if test_files:
            rows = [[f.get("path",""), f.get("type",""), f.get("group","")] for f in test_files]
            lines.append(md_table(["Dosya", "Tür", "Modül"], rows))

        lines.append("\n## Test Senaryoları\n\n")
        if scenarios:
            rows = [[
                str(s.get("id","")),
                str(s.get("title",""))[:50],
                str(s.get("type","")),
                "✅" if s.get("positive") else "❌",
                str(s.get("expected",""))[:40],
            ] for s in scenarios]
            lines.append(md_table(["ID", "Başlık", "Tür", "P/N", "Beklenen"], rows))

        lines += ["\n---\n", "*TestWriter Agent — otomatik üretilmiştir*\n"]
        return "".join(lines)
