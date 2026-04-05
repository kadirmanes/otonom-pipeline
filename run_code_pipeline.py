"""
Mevcut bir proje çıktısı için CodeWriter → TestWriter → CodeTester çalıştırır.

Kullanım:
  python -X utf8 run_code_pipeline.py <proje-slug>

Örnek:
  python -X utf8 run_code_pipeline.py universite-tercih-botu-yapay-zeka-destek
"""
import sys
import os
import json
import datetime

sys.path.insert(0, os.path.dirname(__file__))

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

C_RESET  = "\033[0m"
C_GREEN  = "\033[92m"
C_YELLOW = "\033[93m"
C_RED    = "\033[91m"
C_CYAN   = "\033[96m"
C_BOLD   = "\033[1m"
C_DIM    = "\033[2m"


def load_project_data(project_dir: str) -> dict:
    """Proje klasöründeki tüm adım verilerini birleştirerek yükle."""
    data = {}

    # En zengin veri genellikle 03 (arch) ve 02 (requirements)
    for fname in ["04_sprint_data.json", "03_architecture_data.json",
                  "02_requirements_data.json", "01_discovery_data.json"]:
        fpath = os.path.join(project_dir, fname)
        if os.path.exists(fpath):
            with open(fpath, "r", encoding="utf-8") as f:
                loaded = json.load(f)
            # Daha az öncelikli dosya, yüksek önceliklinin üzerine yazmasın
            for k, v in loaded.items():
                if k not in data or not data[k]:
                    data[k] = v
            print(f"  {C_DIM}Yuklendi: {fname}{C_RESET}")

    return data


def ask_approval(step_name: str, result: dict) -> str:
    """Onay mekanizması — e/y/r/h"""
    print(f"\n{C_YELLOW}{'─'*60}{C_RESET}")
    print(f"{C_BOLD}  {step_name} tamamlandi. Ne yapmak istiyorsunuz?{C_RESET}")
    print(f"  {C_GREEN}[e]{C_RESET} Onayla, devam et")
    print(f"  {C_YELLOW}[y]{C_RESET} Bu adimi yeniden calistir")
    print(f"  {C_CYAN}[r]{C_RESET} Raporu goruntule")
    print(f"  {C_RED}[h]{C_RESET} Durdur")
    print(f"{'─'*60}")

    while True:
        try:
            ch = input("  Secim: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            return "stop"

        if ch in ("e", "evet", ""):
            return "continue"
        elif ch == "y":
            return "retry"
        elif ch == "r":
            _show_report(result)
        elif ch in ("h", "dur"):
            return "stop"
        else:
            print(f"  Gecersiz. e/y/r/h yazin.")


def _show_report(result: dict):
    rpath = result.get("report_path", "")
    if rpath and os.path.exists(rpath):
        with open(rpath, "r", encoding="utf-8") as f:
            lines = f.readlines()
        print(f"\n{C_DIM}{'─'*60}")
        for l in lines[:50]:
            print(f"  {l}", end="")
        if len(lines) > 50:
            print(f"\n  ... ({len(lines)-50} satir daha)")
        print(f"{'─'*60}{C_RESET}\n")
    else:
        print(f"  {C_RED}Rapor bulunamadi.{C_RESET}")


def run(project_slug: str, auto: bool = False):
    project_dir = os.path.join("output", project_slug)

    if not os.path.isdir(project_dir):
        print(f"{C_RED}Klasor bulunamadi: {project_dir}{C_RESET}")
        sys.exit(1)

    print(f"\n{C_BOLD}{'='*60}{C_RESET}")
    print(f"{C_BOLD}  KOD YAZMA + TEST PIPELINE'I{C_RESET}")
    print(f"  Proje  : {project_slug}")
    print(f"  Mod    : {'Otomatik' if auto else 'Onayli'}")
    print(f"  Adimlar: CodeWriter -> TestWriter -> CodeTester")
    print(f"{'='*60}\n")

    # Veriyi yükle
    print(f"  Proje verisi yukleniyor...")
    data = load_project_data(project_dir)
    if not data:
        print(f"{C_RED}Hata: Proje verisi bulunamadi!{C_RESET}")
        sys.exit(1)
    print(f"  {C_GREEN}Veri yuklendi: {data.get('project_name','?')}{C_RESET}\n")

    from modules.code_writer.agent import CodeWriterAgent
    from modules.test_writer.agent import TestWriterAgent
    from modules.code_tester.agent import CodeTesterAgent

    steps = [
        ("CW", "Kod Yazimi",     CodeWriterAgent),
        ("TW", "Test Yazimi",    TestWriterAgent),
        ("CT", "Test & Duzeltme", CodeTesterAgent),
    ]

    idx = 0
    while idx < len(steps):
        step_id, step_name, AgentClass = steps[idx]

        print(f"\n{C_CYAN}{'─'*60}")
        print(f"  [{step_id}] {step_name} basliyor...")
        print(f"{'─'*60}{C_RESET}")

        start = datetime.datetime.now()
        try:
            agent = AgentClass(project_dir=project_dir)
            result = agent.run(data)
            elapsed = (datetime.datetime.now() - start).total_seconds()
        except Exception as e:
            import traceback
            print(f"\n{C_RED}HATA [{step_id}]: {e}{C_RESET}")
            traceback.print_exc()
            print(f"\n  {C_YELLOW}[y]{C_RESET} Yeniden dene  {C_RED}[h]{C_RESET} Durdur")
            ch = input("  Secim: ").strip().lower()
            if ch == "y":
                continue
            break

        # Özet
        elapsed_str = f"{elapsed:.1f}s"
        print(f"\n  {C_GREEN}✓ {step_name} tamamlandi ({elapsed_str}){C_RESET}")

        if step_id == "CW":
            print(f"    Yazilan : {len(result.get('written_files',[]))} dosya")
            print(f"    Basarisiz: {len(result.get('failed_files',[]))} dosya")
            print(f"    Dizin   : {result.get('app_dir','')}")
        elif step_id == "TW":
            print(f"    Test dosyasi: {len(result.get('test_files',[]))} adet")
            print(f"    Senaryo     : {len(result.get('test_scenarios',[]))} adet")
        elif step_id == "CT":
            status = result.get("final_status", "?")
            icon = {"all_pass": "✅", "partial": "⚠️", "failed": "❌"}.get(status, "?")
            print(f"    Durum     : {icon} {status.upper()}")
            print(f"    Gecen     : {result.get('total_passed', 0)}")
            print(f"    Basarisiz : {result.get('total_failed', 0)}")
            print(f"    Duzeltme  : {len(result.get('fix_history',[]))} dongu")

        rpath = result.get("report_path", "")
        if rpath:
            print(f"    Rapor     : {rpath}")

        # Onay
        if auto:
            data = result
            idx += 1
        else:
            action = ask_approval(step_name, result)
            if action == "continue":
                data = result
                idx += 1
            elif action == "retry":
                print(f"\n  {C_YELLOW}Yeniden calistiriliyor: {step_name}{C_RESET}\n")
                # data değişmez, aynı adım tekrar
            elif action == "stop":
                print(f"\n{C_RED}  Durduruldu ({step_name} sonrasi).{C_RESET}\n")
                break

    # Final
    app_dir = data.get("app_dir", os.path.join(project_dir, "app"))
    print(f"\n{C_BOLD}{'='*60}{C_RESET}")
    print(f"{C_BOLD}  TAMAMLANDI{C_RESET}")
    print(f"  Uygulama: {app_dir}")
    print(f"{'='*60}\n")


if __name__ == "__main__":
    slug = sys.argv[1] if len(sys.argv) > 1 else ""
    auto = "--auto" in sys.argv

    if not slug:
        # output/ altındaki klasörleri listele
        output_dir = "output"
        if os.path.isdir(output_dir):
            projects = [d for d in os.listdir(output_dir)
                        if os.path.isdir(os.path.join(output_dir, d))]
            print(f"\n{C_BOLD}Mevcut projeler:{C_RESET}")
            for i, p in enumerate(projects, 1):
                print(f"  [{i}] {p}")
            print()
            choice = input("  Proje numarasi veya slug girin: ").strip()
            if choice.isdigit() and 1 <= int(choice) <= len(projects):
                slug = projects[int(choice) - 1]
            else:
                slug = choice

    run(slug, auto=auto)
