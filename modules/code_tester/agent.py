"""
CODE TESTER AGENT
==================
Testleri çalıştırır. Başarısız testlerde iki strateji uygular:

  1. TEST FİXER  : Test dosyası yanlış veri/assertion gönderiyorsa test dosyasını düzelt
                  (422 == 201, KeyError, yanlış hata mesajı beklentisi vb.)
  2. SOURCE FİXER: Kaynak kod hatalıysa CodeWriter'ı çağırarak düzelt
                  (ImportError, AttributeError, mantık hatası vb.)

Döngü:
  1. pytest çalıştır
  2. Başarısız testleri kategorize et → test problem | source problem
  3. Test problemlerini test dosyalarını düzelterek çöz
  4. Source problemlerini CodeWriter ile çöz
  5. Tekrar test çalıştır
  6. MAX_CYCLES kadar dene

Çıktı:
  - test_results, final_status, fix_history, report_path
"""
import sys
import os
import re
import ast

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

from core.base_agent import BaseAgent
from core.tools import run_command, read_file, write_file, timestamp, md_header, md_table, md_list


SYSTEM_PROMPT = """Sen kıdemli bir QA mühendisisin. Test çıktılarını analiz eder,
hangi kaynak dosyanın düzeltilmesi gerektiğini ve tam olarak hangi satırın sorunlu
olduğunu tespit edersin. Türkçe açıklama yaz."""

TEST_FIXER_PROMPT = """Sen uzman bir Python/FastAPI test yazarısın.
Mevcut test dosyasını, gerçek uygulama kodunu analiz ederek düzeltirsin.
Test dosyasındaki yanlış field isimleri, eksik zorunlu alanlar, yanlış assertion
değerlerini düzeltirsin. Sadece kod yaz, açıklama ekleme."""

MAX_CYCLES = 3        # Maksimum düzeltme denemesi
MAX_TEST_FIXES = 4    # Döngü başına en fazla test dosyası düzeltmesi


class CodeTesterAgent(BaseAgent):
    name = "Kod Test Edici"
    step = "CT"
    output_file = "ct_report.md"

    def run(self, input_data: dict) -> dict:
        """
        input_data: TestWriter çıktısı (test_files, written_files, app_dir, tech_stack...)
        return: test_results, final_status, fix_history, report_path
        """
        self._section("Kod Test Edici")

        project_name  = input_data.get("project_name", "Proje")
        app_dir       = os.path.abspath(input_data.get("app_dir", os.path.join(self.project_dir, "app")))
        test_dir      = os.path.abspath(input_data.get("test_dir",  os.path.join(app_dir, "backend", "tests")))
        test_files    = input_data.get("test_files", [])
        written_files = input_data.get("written_files", [])
        tech_stack    = input_data.get("tech_stack", {})

        backend = tech_stack.get("backend", {}).get("technology", "fastapi").lower()
        is_python = "fastapi" in backend or "flask" in backend or "django" in backend

        backend_dir = os.path.abspath(os.path.join(app_dir, "backend"))

        # ── Bellek Cache — schemas/routers her fix çağrısında tekrar okunmasın ──
        self._schemas_cache  = self._read_source_file(backend_dir, "schemas.py")
        self._routers_cache  = self._read_routers_summary(backend_dir)
        self._conftest_cache = self._read_source_file(
            os.path.join(backend_dir, "tests"), "conftest.py"
        )

        # ── FAZ 4: Kalıcı hata hafızası ──────────────────────────────────────
        from modules.code_tester.memory import CTMemory
        self._memory = CTMemory(project_dir=self.project_dir)

        # CodeWriter'ı lazy import (döngü için)
        from modules.code_writer.agent import CodeWriterAgent

        fix_history = []
        all_results = []
        passed = 0
        failed = 0

        # ── Başarısız deneme geçmişi (Bug #1: regression döngüsü önleme) ────
        # {test_file_rel: ["deneme özeti 1", "deneme özeti 2"]} — LLM'e context sağlar
        self._failed_attempts: dict = {}
        # Bir döngüde regression veren dosyaları bir sonraki döngüye kadar atla
        self._skip_test_files: set = set()

        # ── Test döngüsü ─────────────────────────────────────────────────────
        for cycle in range(1, MAX_CYCLES + 1):
            # Her yeni döngüde skip listesini temizle (yeni şans)
            self._skip_test_files.clear()
            self._log(f"Test döngüsü {cycle}/{MAX_CYCLES}...")

            # Testleri çalıştır
            run_result = self._run_tests(backend_dir, test_dir, is_python)
            all_results = run_result.get("results", [])
            passed      = run_result.get("passed", 0)
            failed      = run_result.get("failed", 0)
            errors_list = run_result.get("errors", [])
            raw_output  = run_result.get("raw_output", "")

            self._log(
                f"  Sonuç: {passed} geçti / {failed} başarısız / {len(errors_list)} hata",
                "ok" if failed == 0 else "warn"
            )

            # Tüm testler geçti
            if failed == 0 and not errors_list:
                self._log("Tüm testler geçti!", "ok")
                break

            # Son döngüde düzeltme yapma
            if cycle == MAX_CYCLES:
                self._log(f"Maksimum döngüye ({MAX_CYCLES}) ulaşıldı.", "warn")
                break

            # ── Hataları kategorize et ───────────────────────────────────────
            test_fixes, source_fixes = self._categorize_failures(
                raw_output, all_results, written_files, app_dir, backend_dir, test_dir
            )

            fixed_anything = False

            # ── 1. Test dosyalarını düzelt ───────────────────────────────────
            if test_fixes:
                self._log(f"{len(test_fixes)} test dosyası düzeltilecek...")
                for tf in test_fixes[:MAX_TEST_FIXES]:
                    test_rel  = tf.get("test_file", "")
                    tf_errors = tf.get("errors", [])
                    if not test_rel:
                        continue
                    # Bug #1: Bu döngüde regression veren dosyayı atla
                    if test_rel in self._skip_test_files:
                        self._log(f"  Atlandı (bu döngüde regression verdi): {test_rel}", "warn")
                        continue
                    try:
                        fixed = self._fix_test_file(
                            test_rel, tf_errors, backend_dir, app_dir, cycle
                        )
                        fix_history.append({
                            "cycle":       cycle,
                            "type":        "test_fix",
                            "source_path": test_rel,
                            "error":       "; ".join(e[:100] for e in tf_errors[:2]),
                            "fixed":       fixed,
                        })
                        if fixed:
                            fixed_anything = True
                    except Exception as e:
                        self._log(f"  Test düzeltme hatası ({test_rel}): {e}", "warn")

            # ── 2. Kaynak dosyaları düzelt (CW) ─────────────────────────────
            if source_fixes:
                self._log(f"{len(source_fixes)} kaynak dosya düzeltilecek...")
                for fix in source_fixes:
                    source_path = fix.get("source_path", "")
                    error_msg   = fix.get("error_msg", "")
                    if not source_path:
                        continue

                    full_source  = os.path.join(app_dir, source_path)
                    current_code = ""
                    if os.path.exists(full_source):
                        try:
                            current_code = read_file(full_source)
                        except Exception:
                            pass

                    self._log(f"  Kaynak düzeltiliyor: {source_path}", "warn")
                    # FAZ 4: Source fix için de unsolvable kontrolü
                    _mem = getattr(self, '_memory', None)
                    if _mem:
                        _sc = _mem.get_constraint(full_source, error_msg)
                        if _sc.is_unsolvable:
                            self._log(f"  UNSOLVABLE (hafıza): {source_path} — atlanıyor", "err")
                            continue
                    try:
                        cw = CodeWriterAgent(project_dir=self.project_dir)
                        cw_result = cw.run({
                            **input_data,
                            "fix_request": {
                                "path":         source_path,
                                "error":        error_msg,
                                "current_code": current_code,
                                "attempt":      cycle,
                            }
                        })
                        fix_applied = cw_result.get("fix_applied", False)
                        fix_history.append({
                            "cycle":       cycle,
                            "type":        "source_fix",
                            "source_path": source_path,
                            "error":       error_msg[:200],
                            "fixed":       fix_applied,
                        })
                        if fix_applied:
                            fixed_anything = True
                            # FAZ 4: Başarılı source fix — hafızayı temizle
                            if _mem:
                                _mem.record_success(full_source, error_msg)
                            # Bug #2: Source fix schemas.py veya router'ı değiştirmiş olabilir
                            # → cache'i temizle, bir sonraki _fix_test_file dosyadan okusun
                            if "schemas" in source_path or "router" in source_path or "model" in source_path:
                                self._schemas_cache = None
                                self._routers_cache = None
                                self._log("  Cache temizlendi (schemas/router değişti).", "ok")
                    except Exception as fix_err:
                        self._log(f"  Kaynak düzeltme başarısız ({fix_err})", "warn")
                        # FAZ 4: İstisna durumunda da kaydet
                        if _mem:
                            _mem.record_failure(full_source, error_msg, reasoning_used=str(fix_err)[:150])

            if not fixed_anything:
                self._log("Hiçbir düzeltme yapılamadı, döngü durduruluyor.", "warn")
                break

        # ── Final durum ───────────────────────────────────────────────────────
        if failed == 0 and passed > 0:
            final_status = "all_pass"
        elif passed > 0:
            final_status = "partial"
        elif passed == 0 and failed == 0:
            final_status = "no_tests"
        else:
            final_status = "failed"

        self._log(
            f"Final: {final_status.upper()} — "
            f"{passed} geçti, {failed} başarısız, "
            f"{len(fix_history)} düzeltme yapıldı.",
            "ok" if final_status == "all_pass" else "warn"
        )

        # ── Rapor ─────────────────────────────────────────────────────────────
        report = self._build_report(
            project_name, final_status, all_results, fix_history, passed, failed
        )
        report_path = self.save_output(report)

        result = {
            **input_data,
            "test_results":  all_results,
            "final_status":  final_status,
            "total_passed":  passed,
            "total_failed":  failed,
            "fix_history":   fix_history,
            "report_path":   report_path,
        }
        self.save_json(result, "ct_data.json")
        return result

    # ═══════════════════════════════════════════════════════════════════════════
    # TEST ÇALIŞTIRMA
    # ═══════════════════════════════════════════════════════════════════════════

    def _run_tests(self, backend_dir: str, test_dir: str, is_python: bool) -> dict:
        """pytest veya jest çalıştır, sonuçları parse et."""

        if is_python:
            # pytest + bağımlılıklar var mı?
            check = run_command("python -X utf8 -m pytest --version", timeout=10)
            if not check["success"]:
                run_command("pip install pytest pytest-asyncio httpx pytest-mock anyio -q", timeout=60)
            else:
                # pytest-mock kurulu mu? (mocker fixture için)
                mock_check = run_command("python -c \"import pytest_mock\"", timeout=10)
                if not mock_check["success"]:
                    run_command("pip install pytest-mock anyio -q", timeout=60)

            # Pytest öncesi otomatik düzeltmeler
            self._pre_fix_test_files(
                os.path.abspath(backend_dir),
                os.path.abspath(test_dir)
            )

            abs_test_dir    = os.path.abspath(test_dir)
            abs_backend_dir = os.path.abspath(backend_dir)
            cmd = (
                f"python -X utf8 -m pytest \"{abs_test_dir}\" "
                f"-v --tb=short --no-header -p no:warnings"
            )
            result = run_command(cmd, cwd=abs_backend_dir, timeout=180)

            # Debug dosyasına yaz
            try:
                with open(os.path.join(self.project_dir, "_ct_debug.txt"), "w", encoding="utf-8") as dbg:
                    dbg.write(f"CMD: {cmd}\nCWD: {backend_dir}\nTEST_DIR: {test_dir}\n")
                    dbg.write(f"SUCCESS: {result.get('success')}\n")
                    dbg.write(f"--- STDOUT ---\n{result.get('stdout','')}\n")
                    dbg.write(f"--- STDERR ---\n{result.get('stderr','')}\n")
            except Exception:
                pass

            return self._parse_pytest_output(result)

        else:
            check = run_command("npm test -- --passWithNoTests --watchAll=false",
                                cwd=backend_dir, timeout=120)
            return self._parse_jest_output(check)

    # ═══════════════════════════════════════════════════════════════════════════
    # PYTEST ÖNCESİ OTOMATİK DÜZELTİCİ
    # ═══════════════════════════════════════════════════════════════════════════

    def _pre_fix_test_files(self, backend_dir: str, test_dir: str):
        """pytest öncesi import, syntax ve fixture düzeltmesi."""
        import glob

        if not os.path.isdir(test_dir):
            return

        # ── conftest.py düzeltmeleri ─────────────────────────────────────────
        conftest = os.path.join(test_dir, "conftest.py")
        if os.path.exists(conftest):
            try:
                content = open(conftest, encoding="utf-8", errors="replace").read()

                # Geçerli Python mu?
                try:
                    ast.parse(content)
                except SyntaxError:
                    lines = content.splitlines(keepends=True)
                    for i in range(len(lines), 0, -1):
                        try:
                            ast.parse("".join(lines[:i]))
                            content = "".join(lines[:i])
                            break
                        except SyntaxError:
                            continue
                    else:
                        content = ""

                # Zorunlu env variable'lar
                env_lines = []
                if "DATABASE_URL" not in content[:500]:
                    env_lines.append('os.environ.setdefault("DATABASE_URL", "sqlite:///./test.db")')
                if "SECRET_KEY" not in content[:500]:
                    env_lines.append('os.environ.setdefault("SECRET_KEY", "test_secret_key_for_testing_only")')
                if "REDIS_URL" not in content[:500]:
                    env_lines.append('os.environ.setdefault("REDIS_URL", "redis://localhost:6379/0")')
                if "FRONTEND_URL" not in content[:500]:
                    env_lines.append('os.environ.setdefault("FRONTEND_URL", "http://localhost:3000")')
                if env_lines:
                    env_block = "\n".join(env_lines) + "\n"
                    if "import os\n" in content[:200]:
                        content = content.replace("import os\n", "import os\n" + env_block, 1)
                    else:
                        content = "import os\n" + env_block + content

                # Import düzeltmeleri
                content = re.sub(r'from backend\.(\w+) import', r'from \1 import', content)
                content = re.sub(r'from app\.(\w+) import', r'from \1 import', content)
                content = content.replace(
                    "from httpx import TestClient",
                    "from fastapi.testclient import TestClient"
                )

                # `db` fixture eksikse ekle
                if "def db(" not in content and "fixture" in content:
                    db_fixture = '''
@pytest.fixture
def db():
    """Direkt veritabanı oturumu sağlar (get_current_user testleri için)."""
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
'''
                    # pytest import var mı?
                    if "import pytest" not in content:
                        content = "import pytest\n" + content
                    # client fixture'ından sonra ekle
                    if "def client():" in content:
                        idx = content.rfind("def client():")
                        # fixture'ın sonunu bul (boş satır veya başka @pytest.fixture)
                        end = content.find("\n\n@pytest.fixture", idx)
                        if end == -1:
                            end = content.find("\n\n\n", idx)
                        if end == -1:
                            content += db_fixture
                        else:
                            content = content[:end] + db_fixture + content[end:]
                    else:
                        content += db_fixture
                    self._log("conftest.py: db fixture eklendi.", "ok")

                open(conftest, "w", encoding="utf-8").write(content)
            except Exception as exc:
                self._log(f"conftest.py düzeltme hatası: {exc}", "warn")

        # ── Diğer test dosyaları ─────────────────────────────────────────────
        for fpath in glob.glob(os.path.join(test_dir, "*.py")):
            if fpath == conftest:
                continue
            try:
                lines = open(fpath, encoding="utf-8", errors="replace").readlines()
                fixed = []
                for line in lines:
                    line = line.replace(
                        "from httpx import TestClient",
                        "from fastapi.testclient import TestClient"
                    )
                    line = re.sub(r'from backend\.(\w+) import', r'from \1 import', line)
                    line = re.sub(r'from backend import (\w+)', r'import \1', line)
                    line = re.sub(r'^import backend\.(\w+)', r'import \1', line)
                    line = re.sub(r'from app\.(\w+) import', r'from \1 import', line)
                    line = re.sub(r'from app import (\w+)', r'import \1', line)
                    # patch("backend.xxx.yyy") → patch("xxx.yyy")  (unittest.mock.patch string'leri)
                    line = re.sub(r'(patch\s*\(["\'])backend\.', r'\1', line)
                    # "field required" Pydantic v2'de büyük harf: assertion'ı lowercase'e al
                    line = re.sub(
                        r'(assert\s+["\']field required["\']\s+in\s+)(.+)',
                        lambda m: (
                            m.group(1) + m.group(2).rstrip('\n') + '.lower()\n'
                            if not m.group(2).rstrip('\n').lower().endswith('.lower()')
                            else m.group(0)
                        ),
                        line
                    )
                    fixed.append(line)

                joined = "".join(fixed)
                try:
                    ast.parse(joined)
                    open(fpath, "w", encoding="utf-8").write(joined)
                except SyntaxError:
                    for i in range(len(fixed), 0, -1):
                        try:
                            ast.parse("".join(fixed[:i]))
                            open(fpath, "w", encoding="utf-8").writelines(fixed[:i])
                            break
                        except SyntaxError:
                            continue
            except Exception as exc:
                self._log(f"Test dosyası düzeltme hatası ({os.path.basename(fpath)}): {exc}", "warn")

        self._log("Pytest öncesi otomatik düzeltmeler uygulandı.", "ok")

    # ═══════════════════════════════════════════════════════════════════════════
    # HATA KATEGORİZASYONU
    # ═══════════════════════════════════════════════════════════════════════════

    # Bunlar test DOSYASININ yanlış olduğunu gösteren paternler
    _TEST_PROBLEM_PATTERNS = [
        r'assert\s+422\s*==',                        # validation error → test yanlış veri gönderiyor
        r'assert\s+\d+\s*==\s*\d+',                  # genel status code uyuşmazlığı
        r'KeyError',                                  # response'ta beklenen key yok
        r'AssertionError.*assert',                    # genel assertion hatası
        r'TypeError.*unexpected',                     # yanlış argüman
        r'AttributeError.*NoneType',                  # None dönen fixture
        r"No module named 'backend'",                 # from backend.xxx import → from xxx import
        r"cannot import name.*from 'backend'",        # from backend import X
    ]
    # Bunlar KAYNAK kodun yanlış olduğunu gösteren paternler
    _SOURCE_PROBLEM_PATTERNS = [
        r'ImportError(?!.*backend)',                  # backend dışı ImportError
        r'ModuleNotFoundError(?!.*backend)',          # backend dışı ModuleNotFoundError
        r'SyntaxError',
        r'NameError',
        r'AttributeError.*has no attribute',
        r'sqlalchemy\.exc',
        r'OperationalError',
        r'InternalError',
    ]

    def _categorize_failures(self, raw_output: str, results: list,
                              written_files: list, app_dir: str,
                              backend_dir: str, test_dir: str):
        """
        Başarısız testleri test-fix ve source-fix olarak ayır.
        Returns: (test_fixes, source_fixes)
          test_fixes:   [{test_file, errors}]
          source_fixes: [{source_path, error_msg, fix_hint}]
        """
        test_file_errors: dict = {}   # test_file → [errors]
        ambiguous_errors: list = []   # hem test hem source olabilir

        # FAILED blokları
        for r in results:
            if r.get("status") != "FAILED":
                continue
            test_id = r.get("test", "")
            error   = r.get("error", "")
            # test dosyası adını çıkar: "tests/test_cities.py::test_xxx" → "tests/test_cities.py"
            test_file = test_id.split("::")[0] if "::" in test_id else ""

            is_test_problem = any(
                re.search(p, error, re.IGNORECASE)
                for p in self._TEST_PROBLEM_PATTERNS
            )
            is_source_problem = any(
                re.search(p, error, re.IGNORECASE)
                for p in self._SOURCE_PROBLEM_PATTERNS
            )

            if is_test_problem and not is_source_problem:
                if test_file:
                    test_file_errors.setdefault(test_file, []).append(error)
            elif is_source_problem:
                ambiguous_errors.append({"test": test_id, "error": error})
            else:
                # Ne olduğu belli değil → test dosyası dene
                if test_file:
                    test_file_errors.setdefault(test_file, []).append(error)

        # ERROR satırları (collection errors)
        error_blocks = re.findall(
            r'ERROR (tests/\S+?) - (.+?)(?=ERROR |FAILED |PASSED |\Z)',
            raw_output, re.DOTALL
        )
        for match in error_blocks:
            test_id = match[0].strip()
            error   = match[1].strip()[:300]
            test_file = test_id.split("::")[0] if "::" in test_id else test_id

            is_source_problem = any(
                re.search(p, error, re.IGNORECASE)
                for p in self._SOURCE_PROBLEM_PATTERNS
            )
            if is_source_problem:
                ambiguous_errors.append({"test": test_id, "error": error})
            elif test_file:
                test_file_errors.setdefault(test_file, []).append(error)

        # Test fix listesi: en fazla hata olan dosyalar önce
        test_fixes = [
            {"test_file": tf, "errors": errs}
            for tf, errs in sorted(
                test_file_errors.items(),
                key=lambda x: len(x[1]), reverse=True
            )
        ]

        # Source fix: LLM analizi (mevcut davranış, sadece ambiguous hatalar için)
        source_fixes = []
        if ambiguous_errors:
            source_paths = [
                f.get("path", "")
                for f in written_files
                if "test" not in f.get("path", "").lower()
            ]
            combined_errors = "\n---\n".join(
                f"{e['test']}: {e['error']}" for e in ambiguous_errors[:5]
            )
            try:
                result = self.think_json(f"""
Asagidaki test hatalari kaynak kod sorunlarindan kaynakliyor (ImportError, ModuleNotFoundError vb.).

TEST HATALARI:
```
{combined_errors[:2000]}
```

Yazilmis kaynak dosyalari:
{chr(10).join(f"  - {p}" for p in source_paths[:20])}

KURALLAR:
- requirements.txt HICBIR ZAMAN hedef olmasin
- "from backend.xxx import" → "from xxx import" duzeltmesi icin kaynak .py dosyasini hedefle
- Hedef her zaman bir .py kaynak dosyasi olmali (test dosyasi degil)

JSON formati:
{{
  "fixes": [
    {{
      "source_path": "backend/main.py",
      "error_msg": "Hatanin ozeti",
      "fix_hint": "Nasil duzeltilmeli"
    }}
  ]
}}""", system=SYSTEM_PROMPT)
                source_fixes = result.get("fixes", [])
            except Exception as e:
                self._log(f"Source analizi hatası: {e}", "warn")

        return test_fixes, source_fixes

    # ═══════════════════════════════════════════════════════════════════════════
    # TEST DOSYASI DÜZELTİCİ
    # ═══════════════════════════════════════════════════════════════════════════

    def _fix_test_file(self, test_rel: str, errors: list,
                       backend_dir: str, app_dir: str, cycle: int) -> bool:
        """
        Test dosyasını şema ile uyumlu hale getirir.
        test_rel: "tests/test_cities.py" gibi backend_dir'e göreli yol
        """
        # Tam yolları hesapla
        test_path = os.path.join(backend_dir, test_rel)
        if not os.path.exists(test_path):
            # tests/ prefix olmadan dene
            test_path = os.path.join(backend_dir, test_rel.lstrip("tests/"))
        if not os.path.exists(test_path):
            self._log(f"  Test dosyası bulunamadı: {test_rel}", "warn")
            return False

        # Test dosyasını oku
        try:
            current_test = open(test_path, encoding="utf-8", errors="replace").read()
        except Exception as e:
            self._log(f"  Test dosyası okunamadı: {e}", "warn")
            return False

        # Referans kaynak dosyaları — bellek cache'ten al (token tasarrufu)
        schemas_content  = getattr(self, '_schemas_cache',  None) or self._read_source_file(backend_dir, "schemas.py")
        routers_content  = getattr(self, '_routers_cache',  None) or self._read_routers_summary(backend_dir)
        conftest_content = getattr(self, '_conftest_cache', None) or self._read_source_file(
            os.path.join(backend_dir, "tests"), "conftest.py"
        )

        # Regresyon koruması: mevcut dosyayı yedekle, kaç test geçiyor say
        backup_code    = current_test
        baseline_pass  = self._count_file_passed(backend_dir, test_path)

        error_summary = "\n".join(f"  - {e[:200]}" for e in errors[:5])
        file_name = os.path.basename(test_path)

        self._log(f"  Test fixer: {file_name} ({len(errors)} hata)...", "warn")

        # ── FAZ 4: Kalıcı hafıza kontrolü ────────────────────────────────────
        error_combined = "; ".join(errors[:3])
        memory = getattr(self, '_memory', None)
        if memory:
            constraint = memory.get_constraint(test_path, error_combined)
            if constraint.is_unsolvable:
                self._log(
                    f"  UNSOLVABLE (hafıza): {file_name} — PM eskalasyonu gerekiyor.",
                    "err"
                )
                return False

        # Bug #1: Önceki başarısız denemeler varsa prompt'a ekle
        # (in-memory kısa döngü için, memory.py kalıcı hafızayı sağlar)
        prev_attempts = self._failed_attempts.get(test_rel, [])
        prev_context = ""
        if prev_attempts:
            prev_context = "\n## DAHA ÖNCE DENENİP BOZULAN YAKLAŞIMLAR (BUNLARI YAPMA)\n"
            for i, attempt in enumerate(prev_attempts[-3:], 1):  # son 3 deneme
                prev_context += f"{i}. {attempt}\n"
            prev_context += "\n"
        # Kalıcı hafızadan daha derin bağlam ekle
        if memory and constraint.prompt_injection:
            prev_context = constraint.prompt_injection + prev_context

        prompt = f"""Aşağıdaki test dosyasında hatalar var. Gerçek uygulama koduna bakarak düzelt.
{prev_context}

## HATA MESAJLARI
{error_summary}

## GERÇEK ŞEMA (schemas.py — field isimleri burada, bunları kullan)
```python
{schemas_content[:3000]}
```

## ROUTER ENDPOINT'LERİ ÖZETİ
{routers_content[:1500]}

## CONFTEST.PY (mevcut fixture'lar)
```python
{conftest_content[:1000]}
```

## DÜZELTİLECEK TEST DOSYASI: {file_name}
```python
{current_test[:4000]}
```

## DÜZELTME KURALLARI
1. **422 == 201 hatası** → test yanlış/eksik field gönderiyor. schemas.py'deki zorunlu field'ları ekle.
2. **KeyError: 'id'** → response'ta 'id' yok, şemadaki gerçek field adını kullan (örn: city_id, user_id).
3. **Yanlış error message** → assert'teki string ile router'daki gerçek string'i eşitle.
4. **401 == 200** → authentication header'ı eksik ya da token fixture'ı yanlış.
5. **ImportError** → yanlış import satırını düzelt (from backend.xxx → from xxx).
6. **Zorunlu field'lar** (schemas.py'den — tiplere DİKKAT ET):
   - UserCreate: email(str), first_name(str), last_name(str), password(str min 8)
   - CityCreate: city_name(str), region(str), population(int), plate_code(**STR** max 2 — "06","34" gibi, ASLA int!)
   - StudentExamResultCreate: user_id(int), exam_year(int), tyt_turkce_net(float), tyt_matematik_net(float), tyt_sosyal_net(float), tyt_fen_net(float), ayt_matematik_net(float)
   - UserPreferenceCreate: user_id(int), university_type("Devlet"|"Vakıf"|"Farketmez"), scholarship_status("Tam Burslu"|"%50 Burslu"|"Burssuz"|"Farketmez"), dormitory_preference(bool)
   - DepartmentCreate: university_id(int), department_name(str), program_type("Lisans"|"Önlisans"), score_type("SAY"|"EA"|"SÖZ"|"DİL")
   - UniversityCreate: university_name(str), city_id(int), university_type("Devlet"|"Vakıf")
7. **"field required" assertion** → Pydantic v2 büyük harf ("Field required") döner. `response.json()["detail"][0]["msg"].lower()` kullan.
8. **from backend.xxx import** → **from xxx import** şeklinde düzelt (import yolu backend/ içinden çalışır).

Düzeltilmiş test dosyasının TAM içeriğini yaz. Başka hiçbir şey ekleme."""

        # Gemini ile dene (analiz + kod düzeltme → Gemini daha uygun)
        # Başarısız olursa think_local fallback
        try:
            fixed_code = self.think(prompt, system=TEST_FIXER_PROMPT)
        except Exception as e1:
            self._log(f"  Gemini başarısız ({e1}), local LLM deneniyor...", "warn")
            try:
                fixed_code = self.think_local(prompt, system=TEST_FIXER_PROMPT)
            except Exception as e2:
                self._log(f"  LLM yanıtı alınamadı: {e2}", "warn")
                return False

        # Markdown temizle
        fixed_code = fixed_code.replace("## END_OF_FILE ##", "").strip()
        for marker in ["```python", "```"]:
            if marker in fixed_code:
                parts = fixed_code.split(marker, 1)
                if len(parts) >= 2:
                    fixed_code = parts[1].split("```")[0].strip()
                    break

        if not fixed_code or len(fixed_code) < 50:
            self._log(f"  LLM boş yanıt döndürdü: {file_name}", "warn")
            return False

        # Syntax kontrolü
        try:
            ast.parse(fixed_code)
        except SyntaxError as e:
            # Truncate at last valid point
            lines = fixed_code.splitlines(keepends=True)
            for i in range(len(lines), 0, -1):
                try:
                    ast.parse("".join(lines[:i]))
                    fixed_code = "".join(lines[:i])
                    self._log(f"  Syntax: {len(lines)-i} satır kesildi ({file_name})", "warn")
                    break
                except SyntaxError:
                    continue
            else:
                self._log(f"  Syntax düzeltilemedi: {file_name}", "warn")
                return False

        # Dosyaya yaz
        try:
            open(test_path, "w", encoding="utf-8").write(fixed_code)
        except Exception as e:
            self._log(f"  Dosya yazılamadı: {e}", "warn")
            return False

        # Regresyon koruması: yeni kod daha az test geçiriyorsa geri al
        new_pass = self._count_file_passed(backend_dir, test_path)
        if new_pass < baseline_pass:
            self._log(
                f"  ⚠ Regresyon! {baseline_pass}→{new_pass} geçti. Geri alınıyor: {file_name}",
                "warn"
            )
            try:
                open(test_path, "w", encoding="utf-8").write(backup_code)
            except Exception:
                pass
            # Bug #1: Bu denemeyi kaydet ve dosyayı bu döngüde atla
            attempt_summary = f"Hata: {errors[0][:100] if errors else '?'} — Sonuç: {baseline_pass}→{new_pass} test (bozdu)"
            self._failed_attempts.setdefault(test_rel, []).append(attempt_summary)
            self._skip_test_files.add(test_rel)
            # FAZ 4: Kalıcı hafızaya kaydet
            if memory:
                memory.record_failure(
                    file_path=test_path,
                    error_msg=error_combined,
                    attempted_snippet=fixed_code[:200],
                    reasoning_used=f"regression: {baseline_pass}->{new_pass}",
                )
            return False

        # FAZ 4: Başarılı fix — hafızada unsolvable bayrağını temizle
        if memory:
            memory.record_success(test_path, error_combined)
        self._log(
            f"  ✓ Test düzeltildi: {file_name} "
            f"({baseline_pass}→{new_pass} geçti)",
            "ok"
        )
        return True

    def _count_file_passed(self, backend_dir: str, test_path: str) -> int:
        """Tek bir test dosyasını çalıştırır, geçen test sayısını döner (regresyon kontrolü)."""
        try:
            cmd = (
                f"python -X utf8 -m pytest \"{test_path}\" "
                f"--tb=no --no-header -q -p no:warnings"
            )
            result = run_command(cmd, cwd=backend_dir, timeout=60)
            raw = result.get("stdout", "") + result.get("stderr", "")
            m = re.search(r'(\d+) passed', raw)
            return int(m.group(1)) if m else 0
        except Exception:
            return 0

    def _read_source_file(self, base_dir: str, filename: str) -> str:
        """Kaynak dosyayı güvenli okur."""
        path = os.path.join(base_dir, filename)
        if os.path.exists(path):
            try:
                return open(path, encoding="utf-8", errors="replace").read()
            except Exception:
                return ""
        return ""

    def _read_routers_summary(self, backend_dir: str) -> str:
        """Tüm router dosyalarından endpoint + hata mesajı özetini toplar."""
        routers_dir = os.path.join(backend_dir, "routers")
        if not os.path.isdir(routers_dir):
            return ""
        lines = []
        for fname in os.listdir(routers_dir):
            if not fname.endswith(".py"):
                continue
            fpath = os.path.join(routers_dir, fname)
            try:
                content = open(fpath, encoding="utf-8", errors="replace").read()
                # @router.xxx ve HTTP exception detaylarını çıkar
                route_lines = [
                    l.strip() for l in content.splitlines()
                    if "@router." in l or "HTTPException" in l or "detail=" in l
                ]
                if route_lines:
                    lines.append(f"# {fname}")
                    lines.extend(route_lines[:15])
            except Exception:
                pass
        return "\n".join(lines)

    # ═══════════════════════════════════════════════════════════════════════════
    # PYTEST ÇIKTISI PARSE
    # ═══════════════════════════════════════════════════════════════════════════

    def _parse_pytest_output(self, run_result: dict) -> dict:
        """pytest çıktısını parse et."""
        raw = run_result.get("stdout", "") + run_result.get("stderr", "")
        results = []
        passed = 0
        failed = 0
        errors = []

        stat_match = re.search(r'(\d+) passed', raw)
        fail_match = re.search(r'(\d+) failed', raw)
        if stat_match:
            passed = int(stat_match.group(1))
        if fail_match:
            failed = int(fail_match.group(1))

        fail_blocks = re.findall(r'FAILED (.+?) -(.+?)(?=FAILED|\Z)', raw, re.DOTALL)
        for block in fail_blocks:
            test_id = block[0].strip()
            error   = block[1].strip()[:300]
            results.append({"test": test_id, "status": "FAILED", "error": error})
            errors.append(f"{test_id}: {error[:150]}")

        error_lines = re.findall(r'^E\s+(.+)$', raw, re.MULTILINE)
        if error_lines and not errors:
            errors = error_lines[:5]

        return {
            "results":    results,
            "passed":     passed,
            "failed":     failed,
            "errors":     errors,
            "raw_output": raw[:5000],
            "success":    run_result.get("success", False),
        }

    def _parse_jest_output(self, run_result: dict) -> dict:
        raw = run_result.get("stdout", "") + run_result.get("stderr", "")
        passed = len(re.findall(r'✓|✔|PASS', raw))
        failed = len(re.findall(r'✗|✘|FAIL|×', raw))
        errors = re.findall(r'● (.+)', raw)[:5]
        return {
            "results":    [],
            "passed":     passed,
            "failed":     failed,
            "errors":     errors,
            "raw_output": raw[:3000],
            "success":    run_result.get("success", False),
        }

    # ═══════════════════════════════════════════════════════════════════════════
    # RAPOR
    # ═══════════════════════════════════════════════════════════════════════════

    def _build_report(self, project_name, final_status,
                      results, fix_history, total_passed, total_failed) -> str:
        status_icon = {
            "all_pass": "✅", "partial": "⚠️", "failed": "❌", "no_tests": "❓"
        }.get(final_status, "?")

        lines = [
            md_header(f"Test Sonuç Raporu: {project_name}"),
            f"> {timestamp()}\n",
            f"\n## Genel Durum: {status_icon} {final_status.upper()}\n\n",
            f"| Metrik | Değer |\n|--------|-------|\n",
            f"| Geçen test | {total_passed} |\n",
            f"| Başarısız test | {total_failed} |\n",
            f"| Düzeltme döngüsü | {len(fix_history)} |\n",
            f"| Başarı oranı | "
            f"{'%' + str(round(total_passed/(total_passed+total_failed)*100)) if (total_passed+total_failed) > 0 else 'N/A'} |\n",
        ]

        if results:
            lines.append("\n## Başarısız Testler\n\n")
            failed_tests = [r for r in results if r.get("status") == "FAILED"]
            if failed_tests:
                rows = [[r.get("test","")[:50], r.get("error","")[:60]] for r in failed_tests]
                lines.append(md_table(["Test", "Hata"], rows))
            else:
                lines.append("*Tüm testler geçti.*\n")

        if fix_history:
            lines.append("\n## Düzeltme Geçmişi\n\n")
            rows = [[
                str(f.get("cycle","")),
                f.get("type", "fix"),
                f.get("source_path",""),
                "✅" if f.get("fixed") else "❌",
                f.get("error","")[:50],
            ] for f in fix_history]
            lines.append(md_table(["Döngü", "Tür", "Dosya", "Düzeltildi", "Hata"], rows))

        lines.append("\n## Sonraki Adım\n\n")
        if final_status == "all_pass":
            lines.append("✅ Tüm testler geçti. Deploy aşamasına geçebilirsiniz.\n")
        elif final_status == "partial":
            lines.append("⚠️ Bazı testler başarısız. Manuel inceleme önerilir.\n")
        else:
            lines.append("❌ Testler başarısız. Kod incelemesi gerekli.\n")

        lines += ["\n---\n", "*CodeTester Agent — otomatik üretilmiştir*\n"]
        return "".join(lines)
