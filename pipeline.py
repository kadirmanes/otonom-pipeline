"""
ANA PIPELINE — ONAY MEKANİZMALI
==================================
Her adım tamamlandığında kullanıcıya özet gösterir ve onay ister.
Onaylanmadan bir sonraki adıma geçilmez.

Adımlar:
  1.  Discovery     — Keşif & Analiz
  2.  Requirements  — Gereksinim & PRD
  3.  Architecture  — Mimari Tasarım
  4.  Sprint        — Sprint Planlaması
  CW. CodeWriter    — Dosya dosya kod yazımı
  TW. TestWriter    — Test senaryosu + test kodu
  CT. CodeTester    — Testleri çalıştır, hata varsa düzelt (döngü)
  5B. Build         — Gerçek Uygulama İnşası (opsiyonel)
  6.  Testing       — Test Planı (dokümantasyon)
  7.  Deploy        — Yayınlama

Kullanım:
  python -X utf8 pipeline.py
  python -X utf8 pipeline.py "Proje Adı" "Müşteri fikri"
"""
import sys
import os
import json
import datetime

sys.path.insert(0, os.path.dirname(__file__))

# ── .env dosyasını yükle (agent importlarından ÖNCE olmalı) ──────────────────
def _load_dotenv():
    """Proje kökündeki .env dosyasını os.environ'a yükle."""
    env_path = os.path.join(os.path.dirname(__file__), ".env")
    if not os.path.exists(env_path):
        return
    try:
        with open(env_path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, val = line.partition("=")
                key = key.strip()
                val = val.strip().strip('"').strip("'")
                if key and val:
                    os.environ.setdefault(key, val)
        print(f"  [.env] Yüklendi: {env_path}")
    except Exception as e:
        print(f"  [.env] Uyarı: {e}")

_load_dotenv()

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from core.tools import slug, ensure_dir, read_file

# Agent importları
from modules.discovery.agent import DiscoveryAgent
from modules.requirements.agent import RequirementsAgent
from modules.architecture.agent import ArchitectureAgent
from modules.sprint.agent import SprintAgent
from modules.deploy.agent import DeployAgent

# Dosya sözleşmesi (3.5)
from modules.contract.agent import ContractAgent

# Kod yazma / test üçlüsü
from modules.code_writer.agent import CodeWriterAgent
from modules.test_writer.agent import TestWriterAgent
from modules.code_tester.agent import CodeTesterAgent

# Frontend writer
from modules.frontend_writer.agent import FrontendWriterAgent

# PM Agent (opsiyonel — üst düzey orkestrator)
try:
    from orchestration.project_manager import ProjectManagerAgent
    PM_AVAILABLE = True
except ImportError:
    PM_AVAILABLE = False

# Build agent (opsiyonel — modül varsa yükle)
try:
    from modules.build.agent import BuildAgent
    BUILD_AVAILABLE = True
except ImportError:
    BUILD_AVAILABLE = False


# ── Renk kodları (Windows terminal desteği) ──────────────────────────────────
C_RESET  = "\033[0m"
C_GREEN  = "\033[92m"
C_YELLOW = "\033[93m"
C_RED    = "\033[91m"
C_CYAN   = "\033[96m"
C_BOLD   = "\033[1m"
C_DIM    = "\033[2m"


# ── Adım meta verileri ────────────────────────────────────────────────────────
STEP_META = {
    1:    {"name": "Keşif & Analiz",    "agent": DiscoveryAgent,    "data_file": "01_discovery_data.json",    "report_file": "01_discovery_report.md"},
    2:    {"name": "Gereksinim & PRD",  "agent": RequirementsAgent, "data_file": "02_requirements_data.json", "report_file": "02_requirements_prd.md"},
    3:    {"name": "Mimari Tasarım",    "agent": ArchitectureAgent, "data_file": "03_architecture_data.json", "report_file": "03_architecture.md"},
    4:    {"name": "Sprint Planlaması", "agent": SprintAgent,       "data_file": "04_sprint_data.json",       "report_file": "04_sprint_plan.md"},
    "35": {"name": "Dosya Sözleşmesi", "agent": ContractAgent,     "data_file": "035_contract_data.json",    "report_file": "035_contract.md"},
    "CW": {"name": "Kod Yazımı",       "agent": CodeWriterAgent,   "data_file": "cw_data.json",              "report_file": "cw_report.md"},
    "TW": {"name": "Test Yazımı",      "agent": TestWriterAgent,   "data_file": "tw_data.json",              "report_file": "tw_report.md"},
    "CT": {"name": "Test & Düzeltme",  "agent": CodeTesterAgent,      "data_file": "ct_data.json",              "report_file": "ct_report.md"},
    "FW": {"name": "Frontend Yazımı", "agent": FrontendWriterAgent,  "data_file": "fw_data.json",              "report_file": "fw_report.md"},
    7:    {"name": "Yayınlama",        "agent": DeployAgent,          "data_file": "07_deploy_data.json",       "report_file": "07_deploy_guide.md"},
}

if BUILD_AVAILABLE:
    STEP_META["5B"] = {
        "name": "Uygulama İnşası",
        "agent": BuildAgent,
        "data_file": "05b_build_data.json",
        "report_file": "05b_build_report.md",
    }


# ── Onay Mekanizması ─────────────────────────────────────────────────────────

def _print_step_summary(step_id, result: dict, project_dir: str, elapsed: float):
    """Adım tamamlandıktan sonra kullanıcıya özet göster."""
    meta = STEP_META.get(step_id, {})
    step_name = meta.get("name", str(step_id))

    print(f"\n{C_CYAN}{'─'*70}{C_RESET}")
    print(f"{C_BOLD}{C_GREEN}  ✅ ADIM {step_id} TAMAMLANDI: {step_name}{C_RESET}")
    print(f"{C_DIM}  Süre: {elapsed:.1f}s{C_RESET}")
    print(f"{'─'*70}\n")

    # Adıma özel özet
    summaries = {
        1: lambda r: [
            f"  Sorun tanımı: {r.get('problem_statement','')[:80]}...",
            f"  Hedef kitle: {len(r.get('target_audience',[]))} segment",
            f"  Rakipler: {len(r.get('competitors',[]))} adet",
            f"  Fizibilite: {r.get('feasibility',{}).get('verdict','?')} — {r.get('feasibility',{}).get('estimated_duration','')}",
        ],
        2: lambda r: [
            f"  Kullanıcı hikayeleri: {len(r.get('user_stories',[]))} adet",
            f"  Fonksiyonel gereksinimler: {len(r.get('functional_requirements',[]))} adet",
            f"  Fonksiyonel olmayan: {len(r.get('non_functional_requirements',[]))} adet",
            f"  MVP süresi: {r.get('mvp_scope',{}).get('mvp_duration','')}",
            f"  MVP özellikleri: {len(r.get('mvp_scope',{}).get('mvp_features',[]))} adet",
        ],
        3: lambda r: [
            f"  Backend: {r.get('tech_stack',{}).get('backend',{}).get('technology','')}",
            f"  Frontend: {r.get('tech_stack',{}).get('frontend',{}).get('technology','')}",
            f"  Veritabanı: {r.get('tech_stack',{}).get('database',{}).get('technology','')}",
            f"  DB tabloları: {len(r.get('database_schema',{}).get('tables',[]))} adet",
            f"  API endpoint: {len(r.get('api_endpoints',[]))} adet",
        ],
        4: lambda r: [
            f"  Sprint sayısı: {len(r.get('sprints',[]))}",
            f"  Toplam story points: {r.get('total_story_points',0)}",
            f"  Ekip rolleri: {len(r.get('team_roles',[]))} adet",
        ],
        "CW": lambda r: [
            f"  Yazilan dosyalar : {len(r.get('written_files',[]))} adet",
            f"  Basarisiz        : {len(r.get('failed_files',[]))} adet",
            f"  Uygulama dizini  : {r.get('app_dir','')}",
        ],
        "TW": lambda r: [
            f"  Test dosyalari   : {len(r.get('test_files',[]))} adet",
            f"  Senaryolar       : {len(r.get('test_scenarios',[]))} adet",
            f"  Pozitif / Negatif: "
              f"{sum(1 for s in r.get('test_scenarios',[]) if s.get('positive'))} / "
              f"{sum(1 for s in r.get('test_scenarios',[]) if not s.get('positive'))}",
        ],
        "CT": lambda r: [
            f"  Durum            : {r.get('final_status','?').upper()}",
            f"  Gecen testler    : {r.get('total_passed',0)}",
            f"  Basarisiz testler: {r.get('total_failed',0)}",
            f"  Duzeltme dongusu : {len(r.get('fix_history',[]))} kez",
        ],
        "FW": lambda r: [
            f"  Durum            : {r.get('final_status','?').upper()}",
            f"  Yazilan dosyalar : {len(r.get('written_files',[]))} adet",
            f"  Basarisiz        : {len(r.get('failed_files',[]))} adet",
            f"  Frontend dizini  : {r.get('frontend_dir','')}",
        ],
        "5B": lambda r: [
            f"  Build durumu: {r.get('build_status','?')}",
            f"  Komutlar: {len(r.get('commands_run',[]))} çalıştırıldı",
            f"  Dosyalar: {len(r.get('files_created',[]))} oluşturuldu",
            f"  Sunucu: {r.get('server_url','çalışmıyor')}",
        ],
        7: lambda r: [
            f"  Deploy dosyaları: {len(r.get('deploy_files',[]))} adet",
            f"  Checklist maddeleri: {len(r.get('checklist',{}).get('pre_deploy',[]))} adet",
        ],
    }

    summary_fn = summaries.get(step_id)
    if summary_fn:
        for line in summary_fn(result):
            print(f"{C_CYAN}{line}{C_RESET}")

    # Rapor dosyası
    report_path = result.get("report_path", "")
    if report_path and os.path.exists(report_path):
        print(f"\n  {C_DIM}Rapor: {report_path}{C_RESET}")

    print()


def ask_approval(step_id, step_name: str, result: dict, project_dir: str) -> str:
    """
    Kullanıcıdan onay ister.
    Dönen değer: 'continue' | 'retry' | 'skip' | 'stop' | 'note'
    """
    print(f"{C_YELLOW}{'─'*70}{C_RESET}")
    print(f"{C_BOLD}  Adım {step_id}: {step_name} — Ne yapmak istersiniz?{C_RESET}")
    print(f"{'─'*70}")
    print(f"  {C_GREEN}[e]{C_RESET} Onayla ve devam et")
    print(f"  {C_YELLOW}[y]{C_RESET} Bu adımı yeniden çalıştır")
    print(f"  {C_CYAN}[n]{C_RESET} Not ekleyerek yeniden çalıştır (geri bildirim ver)")
    print(f"  {C_DIM}[r]{C_RESET} Raporu görüntüle")
    print(f"  {C_RED}[h]{C_RESET} Pipeline'ı durdur")
    print(f"{'─'*70}")

    while True:
        try:
            choice = input(f"  Seçim: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print(f"\n{C_RED}  Pipeline durduruldu.{C_RESET}")
            return "stop"

        if choice in ("e", "evet", ""):
            return "continue"
        elif choice == "y":
            return "retry"
        elif choice == "n":
            return "note"
        elif choice == "r":
            _show_report(result, project_dir)
        elif choice in ("h", "hayır", "dur"):
            return "stop"
        else:
            print(f"  {C_RED}Geçersiz seçim. e/y/n/r/h yazın.{C_RESET}")


def _show_report(result: dict, project_dir: str):
    """Rapor dosyasının ilk N satırını terminale yazdır."""
    report_path = result.get("report_path", "")
    if not report_path or not os.path.exists(report_path):
        print(f"  {C_RED}Rapor bulunamadı.{C_RESET}")
        return

    try:
        content = read_file(report_path)
        lines = content.split("\n")
        preview_lines = 60
        print(f"\n{C_DIM}{'─'*70}")
        print(f"  RAPOR: {report_path}")
        print(f"{'─'*70}{C_RESET}")
        for line in lines[:preview_lines]:
            print(f"  {line}")
        if len(lines) > preview_lines:
            print(f"\n  {C_DIM}... ({len(lines) - preview_lines} satır daha) — Dosyayı doğrudan açın{C_RESET}")
        print(f"{C_DIM}{'─'*70}{C_RESET}\n")
    except Exception as e:
        print(f"  {C_RED}Rapor okunamadı: {e}{C_RESET}")


def ask_feedback_note() -> str:
    """Kullanıcıdan geri bildirim notu al."""
    print(f"\n  {C_YELLOW}Geri bildiriminizi yazın (agent bu notla yeniden çalışacak):{C_RESET}")
    print(f"  {C_DIM}(Boş bırakmak için Enter){C_RESET}")
    try:
        note = input("  > ").strip()
    except (EOFError, KeyboardInterrupt):
        note = ""
    return note


# ── Ana Pipeline ──────────────────────────────────────────────────────────────

def run_pipeline(
    project_name: str,
    customer_idea: str,
    steps: list = None,
    auto_approve: bool = False,
    log_fn=None,       # callable(str) — None = print (UI modu için log yönlendirme)
    approval_fn=None,  # callable(step_id, step_name, result) → str — None = terminal
    note_fn=None,      # callable() → str — None = terminal input
) -> dict:
    """
    Pipeline'ı onay mekanizmasıyla çalıştır.

    auto_approve=True → onay sormadan otomatik devam et
    log_fn/approval_fn/note_fn → UI entegrasyonu için callback'ler
    """
    if steps is None:
        steps = [1, 2, 3, 4, 5, 6, 7]

    # Stdout yönlendirme (UI modu)
    _old_stdout = None
    if log_fn:
        import io as _io
        class _Redirect:
            def __init__(self, cb):
                self._cb = cb
                self._buf = ""
            def write(self, text):
                self._buf += text
                while "\n" in self._buf:
                    line, self._buf = self._buf.split("\n", 1)
                    self._cb(line)
            def flush(self):
                pass
            def isatty(self):
                return False
        _old_stdout = sys.stdout
        sys.stdout = _Redirect(log_fn)

    project_slug = slug(project_name)
    project_dir = os.path.join("output", project_slug)
    ensure_dir(project_dir)

    print(f"\n{C_BOLD}{'='*70}{C_RESET}")
    print(f"{C_BOLD}  OTONOM YAZILIM GELİŞTİRME PİPELINE'I{C_RESET}")
    print(f"  Proje    : {project_name}")
    print(f"  Adımlar  : {steps}")
    print(f"  Çıktı    : {project_dir}/")
    print(f"  Mod      : {'Otomatik' if auto_approve else 'Onay Bekleniyor'}")
    print(f"{'='*70}\n")

    data = {
        "project_name": project_name,
        "customer_idea": customer_idea,
    }

    results = {}
    pipeline_start = datetime.datetime.now()

    i = 0
    while i < len(steps):
        step_id = steps[i]
        meta = STEP_META.get(step_id)
        if not meta:
            print(f"  {C_YELLOW}⚠️  Adım {step_id} tanımsız, atlanıyor...{C_RESET}")
            i += 1
            continue

        step_name = meta["name"]
        agent_class = meta["agent"]

        # Önceki adım verisini yükle (bu adım başka bir yerden çalışıyorsa)
        # Tam pipeline sırası — hangi adımın önceki adımı olduğunu bilmek için
        FULL_PIPELINE_ORDER = [1, 2, 3, 4, "35", "CW", "TW", "CT", "FW"]
        prev_step_id = steps[i - 1] if i > 0 else None
        # i==0 ise (ilk adım olarak başlatıldıysa) tam pipeline'daki önceki adıma bak
        if prev_step_id is None and step_id in FULL_PIPELINE_ORDER:
            idx_in_full = FULL_PIPELINE_ORDER.index(step_id)
            if idx_in_full > 0:
                prev_step_id = FULL_PIPELINE_ORDER[idx_in_full - 1]
        if prev_step_id and prev_step_id not in results:
            prev_meta = STEP_META.get(prev_step_id, {})
            prev_file = os.path.join(project_dir, prev_meta.get("data_file", ""))
            if os.path.exists(prev_file):
                with open(prev_file, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                    loaded.setdefault("project_name", project_name)
                    loaded.setdefault("customer_idea", customer_idea)
                    data = loaded
                print(f"  {C_DIM}📂 Önceki veri yüklendi: {prev_file}{C_RESET}\n")

        # Kullanıcı notu varsa data'ya ekle
        user_note = data.pop("_user_note", "")
        if user_note:
            data["user_feedback"] = user_note
            print(f"  {C_YELLOW}📝 Not eklendi: {user_note[:80]}{C_RESET}\n")

        # Agent çalıştır
        step_start = datetime.datetime.now()
        try:
            agent = agent_class(project_dir=project_dir)
            result = agent.run(data)
            elapsed = (datetime.datetime.now() - step_start).total_seconds()
        except Exception as e:
            elapsed = (datetime.datetime.now() - step_start).total_seconds()
            print(f"\n{C_RED}❌ HATA — Adım {step_id} ({step_name}): {e}{C_RESET}")
            import traceback
            traceback.print_exc()

            # Hata durumunda kullanıcıya sor
            if not auto_approve:
                print(f"\n  {C_RED}[y]{C_RESET} Yeniden dene  {C_RED}[h]{C_RESET} Durdur")
                try:
                    ch = input("  Seçim: ").strip().lower()
                except (EOFError, KeyboardInterrupt):
                    ch = "h"
                if ch == "y":
                    continue  # aynı adımı yeniden çalıştır
            break

        # Sonucu kaydet
        data = result
        results[step_id] = result

        # Özet göster
        _print_step_summary(step_id, result, project_dir, elapsed)

        # Onay mekanizması
        if not auto_approve:
            if approval_fn:
                action = approval_fn(step_id, step_name, result)
            else:
                action = ask_approval(step_id, step_name, result, project_dir)

            if action == "continue":
                i += 1  # Sonraki adıma geç

            elif action == "retry":
                print(f"\n  {C_YELLOW}↩️  Adım {step_id} yeniden çalıştırılıyor...{C_RESET}\n")
                if i > 0:
                    prev_result = results.get(steps[i - 1])
                    if prev_result:
                        data = prev_result
                results.pop(step_id, None)

            elif action == "note":
                note = note_fn() if note_fn else ask_feedback_note()
                if note:
                    if i > 0:
                        prev_result = results.get(steps[i - 1])
                        if prev_result:
                            data = prev_result
                    data["_user_note"] = note
                    results.pop(step_id, None)
                    print(f"\n  {C_YELLOW}↩️  Notunuzla Adım {step_id} yeniden çalıştırılıyor...{C_RESET}\n")
                else:
                    i += 1

            elif action == "skip":
                print(f"  {C_DIM}→ Adım {step_id} atlandı.{C_RESET}")
                i += 1

            elif action == "stop":
                print(f"\n{C_RED}  Pipeline durduruldu. (Adım {step_id} sonrası){C_RESET}\n")
                break
        else:
            i += 1  # Otomatik mod: direkt ilerle

    # ── Final özet ──────────────────────────────────────────────────────────
    total_elapsed = (datetime.datetime.now() - pipeline_start).total_seconds()
    completed = list(results.keys())

    print(f"\n{C_BOLD}{'='*70}{C_RESET}")
    print(f"{C_BOLD}  PIPELINE SONUCU{C_RESET}")
    print(f"  Toplam süre : {total_elapsed:.1f}s")
    print(f"  Tamamlananlar: {completed} / {steps}")
    print(f"  Çıktı klasörü: {project_dir}/")
    print(f"{'='*70}\n")

    print(f"  {C_BOLD}Oluşturulan çıktılar:{C_RESET}")
    for step_num, res in results.items():
        step_n = STEP_META.get(step_num, {}).get("name", str(step_num))
        report = res.get("report_path", "")
        status = f"{C_GREEN}✅{C_RESET}"
        print(f"  {status} Adım {step_num} — {step_n}")
        if report:
            print(f"       {C_DIM}{report}{C_RESET}")

    if _old_stdout is not None:
        sys.stdout = _old_stdout

    return results


# ── İnteraktif Başlatma ───────────────────────────────────────────────────────

def interactive_mode():
    print(f"\n{C_BOLD}{'='*70}{C_RESET}")
    print(f"{C_BOLD}  OTONOM YAZILIM GELİŞTİRME PİPELINE'I{C_RESET}")
    print(f"  Patron modunda çalışıyorsunuz.")
    print(f"{'='*70}\n")

    project_name = input("  Proje adı: ").strip() or "Yeni Proje"

    print(f"\n  Müşteri fikrini yazın {C_DIM}(boş satırla bitirin):{C_RESET}")
    lines = []
    while True:
        try:
            line = input("  > ")
        except EOFError:
            break
        if not line:
            break
        lines.append(line)
    customer_idea = "\n".join(lines).strip()

    if not customer_idea:
        print(f"  {C_RED}❌ Fikir boş olamaz!{C_RESET}")
        sys.exit(1)

    print(f"\n  {C_BOLD}Hangi adimlari calistirmak istiyorsunuz?{C_RESET}")
    print(f"  [1] Tam pipeline — Planlama + Kod + Frontend + Test (1-4, CW, TW, CT, FW, 7)")
    print(f"  [2] Sadece planlama (1-4)")
    print(f"  [3] Planlama + Backend (1-4, CW, TW, CT)")
    print(f"  [4] Sadece backend kod + test (CW, TW, CT)  — onceki cikti gerekli")
    print(f"  [5] Planlama + Build" + (" (1-4, 5B)" if BUILD_AVAILABLE else " (Build hazir degil)"))
    print(f"  [6] Sadece frontend (FW)  — CT ciktisi gerekli")
    print(f"  [7] Secarak gir")
    choice = input("\n  Secim (Enter = tam pipeline): ").strip()

    if choice == "2":
        steps = [1, 2, 3, 4]
    elif choice == "3":
        steps = [1, 2, 3, 4, "35", "CW", "TW", "CT"]
    elif choice == "4":
        steps = ["35", "CW", "TW", "CT"]
    elif choice == "5" and BUILD_AVAILABLE:
        steps = [1, 2, 3, 4, "5B"]
    elif choice == "6":
        steps = ["FW"]
    elif choice == "7":
        print(f"  Adimlari virgülle girin.")
        print(f"  Sayisal: 1 2 3 4 6 7  |  Kod adimlari: CW TW CT FW  |  Diger: 5B")
        raw = input("  > ")
        steps = _parse_steps(raw)
    else:
        steps = [1, 2, 3, 4, "35", "CW", "TW", "CT", "FW", 7]

    print(f"\n  {C_DIM}Otomatik onay modu (e=evet, n=hayır, Enter=hayır):{C_RESET}")
    auto = input("  Onaysız otomatik çalıştır? ").strip().lower()
    auto_approve = auto in ("e", "evet")

    # PM Agent modu
    use_pm = False
    if PM_AVAILABLE:
        pm_q = input(f"\n  {C_CYAN}PM Agent kalite kapıları aktif edilsin mi? (e/hayır):{C_RESET} ").strip().lower()
        use_pm = pm_q in ("e", "evet")

    if use_pm and PM_AVAILABLE:
        project_dir = os.path.join("output", slug(project_name))
        ensure_dir(project_dir)
        pm = ProjectManagerAgent(project_dir=project_dir)
        pm.run({
            "user_prompt"   : customer_idea,
            "project_name"  : project_name,
            "project_dir"   : project_dir,
            "steps"         : steps,
            "auto_approve"  : auto_approve,
            "request_type"  : "greenfield",
        })
    else:
        run_pipeline(project_name, customer_idea, steps, auto_approve=auto_approve)


def _parse_steps(raw: str) -> list:
    """Adım string'ini ayrıştır: '1,2,3,CW,TW,CT' → [1, 2, 3, 'CW', 'TW', 'CT']"""
    steps = []
    for s in raw.split(","):
        s = s.strip().upper()
        if not s:
            continue
        if s in ("CW", "TW", "CT", "5B", "35", "FW"):
            steps.append(s if s != "35" else "35")
        elif s.isdigit():
            steps.append(int(s))
    return steps


def _looks_like_steps(s: str) -> bool:
    """Bir string'in adım tanımı mı yoksa fikir metni mi olduğunu tahmin et."""
    if not s:
        return False
    tokens = [t.strip().upper() for t in s.split(",")]
    valid_step_tokens = {"CW", "TW", "CT", "5B", "35", "FW", "1", "2", "3", "4",
                         "5", "6", "7", "8", "9"}
    return all(t in valid_step_tokens or t.isdigit() for t in tokens if t)


if __name__ == "__main__":
    auto = "--auto" in sys.argv
    use_pm_cli = "--pm" in sys.argv
    clean_argv = [a for a in sys.argv[1:] if a not in ("--auto", "--pm")]

    if len(clean_argv) >= 1:
        proj_name = clean_argv[0]

        # Pozisyonel argümanları akıllıca ayrıştır:
        # clean_argv[1] ve clean_argv[2] — hangisi fikir, hangisi adımlar?
        idea = ""
        steps_arg = None

        if len(clean_argv) >= 3:
            # 3 arg: proje, fikir, adımlar
            idea = clean_argv[1]
            steps_arg = _parse_steps(clean_argv[2]) or None
        elif len(clean_argv) == 2:
            # 2 arg: proje + (fikir mi adım mı?)
            if _looks_like_steps(clean_argv[1]):
                # "tercih" "CT" → adım
                idea = ""
                steps_arg = _parse_steps(clean_argv[1]) or None
            else:
                # "tercih" "Benim fikrim" → fikir
                idea = clean_argv[1]
                steps_arg = None

        # Eğer steps_arg hâlâ boşsa ve herhangi bir arg adım gibi görünüyorsa
        if not steps_arg:
            for a in clean_argv[1:]:
                if _looks_like_steps(a):
                    steps_arg = _parse_steps(a) or None
                    break

        if use_pm_cli and PM_AVAILABLE:
            project_dir = os.path.join("output", slug(proj_name))
            ensure_dir(project_dir)
            pm = ProjectManagerAgent(project_dir=project_dir)
            pm.run({
                "user_prompt"   : idea,
                "project_name"  : proj_name,
                "project_dir"   : project_dir,
                "steps"         : steps_arg,
                "auto_approve"  : auto,
                "request_type"  : "greenfield",
            })
        else:
            run_pipeline(proj_name, idea, steps_arg, auto_approve=auto)
    else:
        interactive_mode()
