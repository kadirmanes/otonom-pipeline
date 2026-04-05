"""
ADIM 7: YAYINLAMA (DEPLOY) AGENT'I
=====================================
Tüm adımların çıktısını alır ve şunları üretir:
- Docker / Docker Compose konfigürasyonu
- CI/CD pipeline (GitHub Actions)
- Çevre değişkenleri (.env.example)
- Yayınlama rehberi
- Monitoring ve alerting planı
- Final proje özet raporu (markdown)
"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

from core.base_agent import BaseAgent
from core.tools import md_header, md_section, md_list, md_table, timestamp, write_file, ensure_dir


SYSTEM_PROMPT = """Sen kıdemli bir DevOps/Platform mühendisisin.
Projeleri production'a hazırlamak, CI/CD kurmak ve güvenli deployment konfigürasyonları oluşturmak konusunda uzmansın.
Her zaman Türkçe açıklama yaz. Güvenli, ölçeklenebilir ve izlenebilir deployment mimarileri kur."""


class DeployAgent(BaseAgent):
    name = "Yayınlama"
    step = 7
    output_file = "07_deploy_guide.md"

    def run(self, input_data: dict) -> dict:
        """
        input_data: Testing Agent'ın çıktısı (tüm pipeline verisi)
        return: {
            "deploy_files": [...],
            "checklist": [...],
            "report_path": "..."
        }
        """
        self._section("Yayınlama (Deploy)")

        project_name = input_data.get("project_name", "Proje")
        tech_stack = input_data.get("tech_stack", {})
        quality_metrics = input_data.get("quality_metrics", {})
        mvp = input_data.get("mvp_scope", {})

        backend = tech_stack.get("backend", {}).get("technology", "Node.js")
        frontend = tech_stack.get("frontend", {}).get("technology", "React")
        db = tech_stack.get("database", {}).get("technology", "PostgreSQL")
        hosting = tech_stack.get("hosting", {}).get("technology", "AWS")

        # 1. Docker konfigürasyonu
        self._log("Docker konfigürasyonu oluşturuluyor...")
        docker_config = self._generate_docker_config(backend, frontend, db)

        # 2. CI/CD pipeline
        self._log("CI/CD pipeline oluşturuluyor...")
        cicd_config = self._generate_cicd_pipeline(backend, frontend, quality_metrics)

        # 3. Çevre değişkenleri
        self._log("Çevre değişkenleri oluşturuluyor...")
        env_config = self._generate_env_config(tech_stack)

        # 4. Monitoring planı
        self._log("Monitoring planı oluşturuluyor...")
        monitoring = self._generate_monitoring_plan(hosting)

        # 5. Deployment checklist
        self._log("Deployment checklist oluşturuluyor...")
        checklist = self._generate_deployment_checklist(tech_stack, quality_metrics)

        # 6. Dosyaları kaydet
        self._log("Deploy dosyaları kaydediliyor...", "ok")
        deploy_files = self._save_deploy_files(
            project_name, docker_config, cicd_config, env_config
        )

        # 7. Final rapor
        self._log("Final proje raporu üretiliyor...", "ok")
        report = self._build_report(
            project_name, tech_stack, docker_config, cicd_config,
            monitoring, checklist, deploy_files, input_data
        )
        report_path = self.save_output(report)

        result = {
            "project_name": project_name,
            "tech_stack": tech_stack,
            "deploy_files": deploy_files,
            "monitoring": monitoring,
            "checklist": checklist,
            "report_path": report_path,
        }

        self.save_json(result, "07_deploy_data.json")
        self._log("Yayınlama rehberi tamamlandı!", "ok")
        return result

    # ── Konfigürasyon Üreticiler ──────────────────────────────────────────────

    def _generate_docker_config(self, backend: str, frontend: str, db: str) -> dict:
        return self.think_json(f"""
Backend: {backend}
Frontend: {frontend}
Veritabanı: {db}

Bu proje için Docker ve Docker Compose konfigürasyonu oluştur.

JSON formatında dön:
{{
  "dockerfile_backend": "# Backend Dockerfile içeriği",
  "dockerfile_frontend": "# Frontend Dockerfile içeriği",
  "docker_compose": "# docker-compose.yml içeriği"
}}""", system=SYSTEM_PROMPT)

    def _generate_cicd_pipeline(self, backend: str, frontend: str, quality_metrics: dict) -> dict:
        ci_checks = quality_metrics.get("ci_cd_checks", ["lint", "test", "build"])
        return self.think_json(f"""
Backend: {backend}
Frontend: {frontend}
CI/CD kontrolleri: {', '.join(ci_checks)}

Bu proje için GitHub Actions CI/CD pipeline oluştur (main branch'e push → test → build → deploy).

JSON formatında dön:
{{
  "github_actions_workflow": "# .github/workflows/ci-cd.yml içeriği"
}}""", system=SYSTEM_PROMPT)

    def _generate_env_config(self, tech_stack: dict) -> dict:
        db = tech_stack.get("database", {}).get("technology", "PostgreSQL")
        auth = tech_stack.get("auth", {}).get("technology", "JWT")
        payment = tech_stack.get("payment", {}).get("technology", "")
        return self.think_json(f"""
Veritabanı: {db}
Auth: {auth}
Ödeme: {payment}

Bu proje için .env.example dosyasını oluştur. Tüm gerekli çevre değişkenlerini listele.

JSON formatında dön:
{{
  "env_example": "# .env.example içeriği"
}}""", system=SYSTEM_PROMPT)

    def _generate_monitoring_plan(self, hosting: str) -> dict:
        return self.think_json(f"""
Hosting: {hosting}

Bu proje için monitoring, logging ve alerting planını oluştur.

JSON formatında dön:
{{
  "tools": [
    {{"name": "Araç adı", "purpose": "Ne için kullanılır", "alert_threshold": "Alarm eşiği"}}
  ],
  "key_metrics": ["Metrik 1", "Metrik 2"],
  "log_levels": ["INFO", "WARN", "ERROR"],
  "dashboard_items": ["İzlenecek 1", "İzlenecek 2"]
}}""", system=SYSTEM_PROMPT)

    def _generate_deployment_checklist(self, tech_stack: dict, quality_metrics: dict) -> list:
        result = self.think_json(f"""
Teknoloji yığını: {list(tech_stack.keys())}
Kalite hedefleri: kod kapsama {quality_metrics.get('code_coverage_target', '80%')}

Production deployment öncesi yapılması gereken kontrol listesini oluştur.

JSON formatında dön:
{{
  "pre_deploy": [
    {{"item": "Kontrol maddesi", "responsible": "Kim yapacak", "critical": true}}
  ],
  "deploy_steps": ["Adım 1", "Adım 2"],
  "post_deploy": ["Test 1", "Test 2"],
  "rollback_plan": "Sorun olursa nasıl geri dönülür"
}}""", system=SYSTEM_PROMPT)
        return result

    def _save_deploy_files(self, project_name, docker_config, cicd_config, env_config) -> list:
        deploy_dir = os.path.join(self.project_dir, "deploy")
        ensure_dir(deploy_dir)
        saved = []

        files_to_save = [
            ("Dockerfile.backend", docker_config.get("dockerfile_backend", "")),
            ("Dockerfile.frontend", docker_config.get("dockerfile_frontend", "")),
            ("docker-compose.yml", docker_config.get("docker_compose", "")),
            ("github-actions-ci-cd.yml", cicd_config.get("github_actions_workflow", "")),
            (".env.example", env_config.get("env_example", "")),
        ]

        for filename, content in files_to_save:
            if content:
                path = os.path.join(deploy_dir, filename)
                write_file(path, content)
                saved.append({"path": f"deploy/{filename}"})

        return saved

    # ── Rapor Üretici ────────────────────────────────────────────────────────

    def _build_report(self, project_name, tech_stack, docker_config,
                      cicd_config, monitoring, checklist, deploy_files, all_data) -> str:
        lines = [
            md_header(f"Yayınlama Rehberi & Final Rapor: {project_name}"),
            f"> Oluşturulma: {timestamp()}\n",

            "\n## Proje Özeti\n\n",
        ]

        # Tech stack özeti
        tech_items = []
        for k, v in tech_stack.items():
            if isinstance(v, dict):
                tech_items.append(f"- **{k.capitalize()}:** {v.get('technology', '')}")
        lines.append("\n".join(tech_items) + "\n")

        # Yayınlama dosyaları
        lines.append("\n## Oluşturulan Deploy Dosyaları\n\n")
        for f in deploy_files:
            lines.append(f"- `{f.get('path', '')}`\n")

        # Monitoring
        lines.append("\n## Monitoring & Alerting\n\n")
        tools = monitoring.get("tools", [])
        if tools:
            rows = [[t.get("name",""), t.get("purpose",""), t.get("alert_threshold","")] for t in tools]
            lines.append(md_table(["Araç", "Amaç", "Alarm Eşiği"], rows))

        key_metrics = monitoring.get("key_metrics", [])
        if key_metrics:
            lines.append("\n**İzlenen Metrikler:**\n")
            lines.append(md_list(key_metrics))

        # Deployment checklist
        lines.append("\n## Deployment Checklist\n\n")

        pre_deploy = checklist.get("pre_deploy", [])
        if pre_deploy:
            lines.append("### Deployment Öncesi\n\n")
            for item in pre_deploy:
                critical = "🔴 " if item.get("critical") else "⚪ "
                lines.append(f"- {critical}**{item.get('item', '')}** — {item.get('responsible', '')}\n")

        deploy_steps = checklist.get("deploy_steps", [])
        if deploy_steps:
            lines.append("\n### Deployment Adımları\n\n")
            lines.append(md_list(deploy_steps, ordered=True))

        post_deploy = checklist.get("post_deploy", [])
        if post_deploy:
            lines.append("\n### Deployment Sonrası Kontroller\n\n")
            lines.append(md_list(post_deploy))

        rollback = checklist.get("rollback_plan", "")
        if rollback:
            lines.append(f"\n### Rollback Planı\n\n{rollback}\n")

        # Pipeline özeti
        lines.append("\n## Pipeline Özeti\n\n")
        steps_completed = [
            ("1", "Keşif & Analiz", all_data.get("problem_statement", "")[:80] + "..."),
            ("2", "Gereksinimler (PRD)", f"{len(all_data.get('functional_requirements', []))} gereksinim"),
            ("3", "Mimari Tasarım", f"{len(all_data.get('tech_stack', {}))} teknoloji katmanı"),
            ("4", "Sprint Planlaması", f"{len(all_data.get('sprints', []))} sprint"),
            ("5", "Geliştirme", f"{len(all_data.get('code_files', []))} dosya"),
            ("6", "Test Planı", f"{len(all_data.get('test_scenarios', []))} senaryo"),
            ("7", "Yayınlama", f"{len(deploy_files)} deploy dosyası"),
        ]
        rows = [[s[0], s[1], s[2]] for s in steps_completed]
        lines.append(md_table(["Adım", "Modül", "Çıktı"], rows))

        lines += [
            "\n---\n",
            f"*Bu rapor AI tarafından otomatik üretilmiştir. Pipeline tamamlandı! (7/7)*\n"
        ]

        return "".join(lines)
