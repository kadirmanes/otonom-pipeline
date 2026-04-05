"""
Otonom Pipeline — Streamlit Arayüzü
=====================================
Çalıştırma:
    python -X utf8 -m streamlit run ui.py
"""
import sys
import os
import queue
import threading
import time
import json
from pathlib import Path

sys.path.insert(0, os.path.dirname(__file__))

import streamlit as st

# ── Sayfa Ayarları ────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="Otonom Pipeline",
    page_icon="🤖",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── Adım Tanımları ────────────────────────────────────────────────────────────
STEPS = {
    "1":  "🔍 Keşif & Analiz",
    "2":  "📋 Gereksinim & PRD",
    "3":  "🏗️ Mimari Tasarım",
    "4":  "📅 Sprint Planlaması",
    "35": "📄 Dosya Sözleşmesi",
    "CW": "💻 Kod Yazımı",
    "TW": "🧪 Test Yazımı",
    "CT": "✅ Test & Düzeltme",
    "FW": "🎨 Frontend Yazımı",
    "7":  "🚀 Yayınlama",
}

DEFAULT_STEPS = ["1", "2", "3", "4", "35", "CW", "TW", "CT", "FW", "7"]

# ── Session State Başlatma ────────────────────────────────────────────────────
def _init_state():
    defaults = {
        "running":             False,
        "done":                False,
        "logs":                [],
        "log_queue":           queue.Queue(),
        "decision_queue":      queue.Queue(),
        "note_input_queue":    queue.Queue(),
        "waiting_approval":    False,
        "approval_step_id":    None,
        "approval_step_name":  "",
        "approval_result":     {},
        "show_note_box":       False,
        "completed_steps":     [],
        "current_step":        None,
        "results":             {},
        "error":               None,
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v

_init_state()


# ── Pipeline Thread'i ────────────────────────────────────────────────────────
def _run_pipeline_thread(
    project_name, customer_idea, steps, auto_approve,
    log_q, decision_q, note_q,          # doğrudan Queue referansları
):
    """Arka planda pipeline çalıştır. Queue'lar closure yerine arg olarak geliyor."""
    import re as _re

    def log_cb(line: str):
        log_q.put(line)

    def approval_cb(step_id, step_name, result):
        log_q.put({
            "type": "approval_needed",
            "step_id": step_id,
            "step_name": step_name,
            "result": result,
        })
        return decision_q.get()

    def note_cb():
        return note_q.get()

    try:
        # .env yükle
        env_path = os.path.join(os.path.dirname(__file__), ".env")
        if os.path.exists(env_path):
            with open(env_path, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    k, _, v = line.partition("=")
                    os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))

        from pipeline import run_pipeline

        # Adım ID'lerini doğru tipe çevir
        converted = []
        for s in steps:
            try:
                converted.append(int(s))
            except (ValueError, TypeError):
                converted.append(s)

        results = run_pipeline(
            project_name=project_name,
            customer_idea=customer_idea,
            steps=converted,
            auto_approve=auto_approve,
            log_fn=log_cb,
            approval_fn=approval_cb if not auto_approve else None,
            note_fn=note_cb if not auto_approve else None,
        )
        log_q.put({"type": "results", "data": results})
        log_q.put("__DONE__")
    except Exception as e:
        import traceback
        log_q.put(f"[HATA] {e}\n{traceback.format_exc()}")
        log_q.put("__DONE__")


# ── Log Polling ───────────────────────────────────────────────────────────────
def _poll_logs():
    """Kuyruktan yeni logları ve approval isteklerini işle."""
    import re as _re
    changed = False
    q = st.session_state.get("log_queue")
    if q is None:
        return changed
    while not q.empty():
        try:
            item = q.get_nowait()
        except queue.Empty:
            break

        if item == "__DONE__":
            st.session_state.running = False
            st.session_state.done = True
            changed = True
        elif isinstance(item, dict) and item.get("type") == "results":
            st.session_state.results = item.get("data", {})
            changed = True
        elif isinstance(item, dict) and item.get("type") == "approval_needed":
            st.session_state.waiting_approval = True
            st.session_state.approval_step_id = item["step_id"]
            st.session_state.approval_step_name = item["step_name"]
            st.session_state.approval_result = item.get("result", {})
            changed = True
        else:
            # ANSI renk kodlarını temizle
            import re as _re
            clean = _re.sub(r'\033\[[0-9;]*m', '', item)
            st.session_state.logs.append(clean)
            changed = True
    return changed


# ── Output Dosya Tarayıcı ────────────────────────────────────────────────────
def _list_projects():
    output_dir = os.path.join(os.path.dirname(__file__), "output")
    if not os.path.exists(output_dir):
        return []
    return sorted([
        d for d in os.listdir(output_dir)
        if os.path.isdir(os.path.join(output_dir, d)) and not d.startswith(".")
    ])


def _list_output_files(project_slug: str):
    project_dir = os.path.join(os.path.dirname(__file__), "output", project_slug)
    files = []
    for root, dirs, fnames in os.walk(project_dir):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for fname in sorted(fnames):
            full = os.path.join(root, fname)
            rel = os.path.relpath(full, project_dir)
            files.append(rel)
    return files


# ── Sidebar ───────────────────────────────────────────────────────────────────
with st.sidebar:
    st.title("🤖 Otonom Pipeline")
    st.divider()

    st.subheader("Proje Ayarları")
    project_name = st.text_input("Proje Adı", placeholder="Örn: Üniversite Tercih Botu")
    customer_idea = st.text_area(
        "Proje Fikri",
        placeholder="Örn: YKS puanına göre üniversite ve bölüm öneren AI destekli web uygulaması...",
        height=120,
    )

    st.subheader("Çalıştırılacak Adımlar")
    selected_steps = []
    cols = st.columns(2)
    for idx, (step_id, step_label) in enumerate(STEPS.items()):
        with cols[idx % 2]:
            checked = st.checkbox(step_label, value=(step_id in DEFAULT_STEPS), key=f"step_{step_id}")
            if checked:
                selected_steps.append(step_id)

    st.divider()
    auto_approve = st.toggle("Otomatik Onayla", value=False,
                             help="Açıksa her adımdan sonra onay sormadan devam eder")

    st.divider()
    start_disabled = st.session_state.running or not project_name.strip()

    if st.button("▶ Pipeline'ı Başlat", type="primary", disabled=start_disabled, use_container_width=True):
        if not selected_steps:
            st.error("En az bir adım seçin.")
        else:
            # Temiz başlangıç
            st.session_state.logs = []
            st.session_state.running = True
            st.session_state.done = False
            st.session_state.waiting_approval = False
            st.session_state.completed_steps = []
            st.session_state.current_step = None
            st.session_state.results = {}
            st.session_state.error = None
            st.session_state.show_note_box = False
            # Kuyrukları sıfırla — Queue nesneleri doğrudan thread'e geçilir
            lq = queue.Queue()
            dq = queue.Queue()
            nq = queue.Queue()
            st.session_state.log_queue      = lq
            st.session_state.decision_queue = dq
            st.session_state.note_input_queue = nq

            t = threading.Thread(
                target=_run_pipeline_thread,
                args=(project_name.strip(), customer_idea.strip(),
                      selected_steps, auto_approve, lq, dq, nq),
                daemon=True,
            )
            t.start()
            st.rerun()

    if st.session_state.running:
        if st.button("⏹ Durdur", type="secondary", use_container_width=True):
            dq = st.session_state.get("decision_queue")
            if dq:
                dq.put("stop")
            st.session_state.waiting_approval = False

# ── Ana Alan ──────────────────────────────────────────────────────────────────
tab_pipeline, tab_outputs = st.tabs(["🚀 Pipeline", "📁 Çıktılar"])

# ── Pipeline Tab ─────────────────────────────────────────────────────────────
with tab_pipeline:

    # Log polling
    _poll_logs()

    # Durum başlığı
    if st.session_state.running and not st.session_state.waiting_approval:
        st.info("⏳ Pipeline çalışıyor...")
    elif st.session_state.waiting_approval:
        step_name = st.session_state.approval_step_name
        st.success(f"✅ **{step_name}** tamamlandı — Ne yapmak istersiniz?")
    elif st.session_state.done:
        if st.session_state.error:
            st.error(f"❌ Pipeline hata ile sonlandı: {st.session_state.error}")
        else:
            st.success("🎉 Pipeline başarıyla tamamlandı!")
    elif not st.session_state.running and not st.session_state.done:
        st.info("Pipeline başlatılmadı. Sol panelden ayarları yapıp başlatın.")

    # Onay Paneli
    if st.session_state.waiting_approval:
        st.divider()
        result = st.session_state.approval_result
        step_id = st.session_state.approval_step_id

        # Adıma özel özet
        summaries = {
            1:    [f"Sorun tanımı: {result.get('problem_statement','')[:100]}",
                   f"Hedef kitle segmentleri: {len(result.get('target_audience',[]))}",
                   f"Fizibilite: {result.get('feasibility',{}).get('verdict','')}"],
            2:    [f"Kullanıcı hikayeleri: {len(result.get('user_stories',[]))}",
                   f"Fonksiyonel gereksinimler: {len(result.get('functional_requirements',[]))}",
                   f"MVP süresi: {result.get('mvp_scope',{}).get('mvp_duration','')}"],
            3:    [f"Backend: {result.get('tech_stack',{}).get('backend',{}).get('technology','')}",
                   f"Frontend: {result.get('tech_stack',{}).get('frontend',{}).get('technology','')}",
                   f"Veritabanı: {result.get('tech_stack',{}).get('database',{}).get('technology','')}",
                   f"DB Tabloları: {len(result.get('database_schema',{}).get('tables',[]))}",
                   f"API Endpoint: {len(result.get('api_endpoints',[]))}"],
            4:    [f"Sprint sayısı: {len(result.get('sprints',[]))}",
                   f"Toplam story points: {result.get('total_story_points',0)}"],
            "CW": [f"Yazılan dosyalar: {len(result.get('written_files',[]))}",
                   f"Başarısız: {len(result.get('failed_files',[]))}"],
            "TW": [f"Test dosyaları: {len(result.get('test_files',[]))}",
                   f"Senaryolar: {len(result.get('test_scenarios',[]))}"],
            "CT": [f"Durum: {result.get('final_status','?').upper()}",
                   f"Geçen testler: {result.get('total_passed',0)}",
                   f"Başarısız testler: {result.get('total_failed',0)}",
                   f"Düzeltme döngüsü: {len(result.get('fix_history',[]))} kez"],
            "FW": [f"Durum: {result.get('final_status','?').upper()}",
                   f"Yazılan dosyalar: {len(result.get('written_files',[]))}",
                   f"Başarısız: {len(result.get('failed_files',[]))}",
                   f"Frontend dizini: {result.get('frontend_dir','')}"],
        }
        summary_lines = summaries.get(step_id, [])
        if summary_lines:
            with st.expander("📊 Adım Özeti", expanded=True):
                for line in summary_lines:
                    if line.strip():
                        st.markdown(f"- {line}")

        # Rapor göster
        report_path = result.get("report_path", "")
        if report_path and os.path.exists(report_path):
            with st.expander("📄 Raporu Görüntüle"):
                try:
                    content = Path(report_path).read_text(encoding="utf-8")
                    st.markdown(content)
                except Exception as e:
                    st.error(f"Rapor okunamadı: {e}")

        # Not kutusu
        if st.session_state.show_note_box:
            note_val = st.text_area("📝 Notunuzu yazın (agent bu notla yeniden çalışacak):", key="note_text")
            c1, c2 = st.columns(2)
            with c1:
                if st.button("📨 Notu Gönder", type="primary"):
                    st.session_state.note_input_queue.put(note_val)
                    st.session_state.decision_queue.put("note")
                    st.session_state.waiting_approval = False
                    st.session_state.show_note_box = False
                    st.rerun()
            with c2:
                if st.button("İptal"):
                    st.session_state.show_note_box = False
                    st.rerun()
        else:
            cols = st.columns(4)
            with cols[0]:
                if st.button("✅ Onayla ve Devam Et", type="primary", use_container_width=True):
                    st.session_state.decision_queue.put("continue")
                    st.session_state.waiting_approval = False
                    st.rerun()
            with cols[1]:
                if st.button("🔄 Bu Adımı Tekrarla", use_container_width=True):
                    st.session_state.decision_queue.put("retry")
                    st.session_state.waiting_approval = False
                    st.rerun()
            with cols[2]:
                if st.button("📝 Not Ekleyerek Tekrarla", use_container_width=True):
                    st.session_state.show_note_box = True
                    st.rerun()
            with cols[3]:
                if st.button("⏹ Durdur", type="secondary", use_container_width=True):
                    st.session_state.decision_queue.put("stop")
                    st.session_state.waiting_approval = False
                    st.rerun()

        st.divider()

    # Log Alanı
    st.subheader("📋 Çalışma Logları")
    log_text = "\n".join(st.session_state.logs[-300:]) if st.session_state.logs else "Henüz log yok."
    st.code(log_text, language=None)

    # Otomatik yenile (pipeline çalışırken)
    if st.session_state.running and not st.session_state.waiting_approval:
        time.sleep(0.8)
        st.rerun()


# ── Çıktılar Tab ─────────────────────────────────────────────────────────────
with tab_outputs:
    projects = _list_projects()
    if not projects:
        st.info("Henüz çıktı yok. Pipeline çalıştırıldığında burada görünür.")
    else:
        selected_project = st.selectbox("Proje seç", projects)
        if selected_project:
            project_dir = os.path.join(os.path.dirname(__file__), "output", selected_project)
            files = _list_output_files(selected_project)

            if not files:
                st.info("Bu projede dosya yok.")
            else:
                col_left, col_right = st.columns([1, 2])

                with col_left:
                    st.subheader("📂 Dosyalar")
                    # Sadece md ve json dosyaları için seçici
                    viewable = [f for f in files if f.endswith((".md", ".json", ".py", ".txt", ".yaml", ".yml", ".env.example"))]
                    selected_file = st.radio("Dosya", viewable, label_visibility="collapsed") if viewable else None

                with col_right:
                    if selected_file:
                        full_path = os.path.join(project_dir, selected_file)
                        st.subheader(f"📄 {selected_file}")
                        try:
                            content = Path(full_path).read_text(encoding="utf-8", errors="replace")
                            if selected_file.endswith(".md"):
                                st.markdown(content)
                            elif selected_file.endswith(".json"):
                                try:
                                    parsed = json.loads(content)
                                    st.json(parsed)
                                except Exception:
                                    st.code(content, language="json")
                            elif selected_file.endswith(".py"):
                                st.code(content, language="python")
                            else:
                                st.code(content)
                        except Exception as e:
                            st.error(f"Dosya okunamadı: {e}")
