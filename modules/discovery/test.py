"""
Adım 1 - Bağımsız Test
Çalıştırma: python modules/01_discovery/test.py
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

from modules.discovery.agent import DiscoveryAgent
from core.tools import ensure_dir, slug

# ── Test Girdisi ──────────────────────────────────────────────────────────────
TEST_IDEA = """
Yerel esnaf ve küçük işletmeler için mobil sipariş uygulaması yapmak istiyorum.
Mahalle kasabı, manav, fırın gibi işletmelerin müşterileri online sipariş verebilsin.
Büyük e-ticaret sitelerine gerek kalmadan, yerel alışveriş dijitalleşsin.
Teslimat mahalleden mahalle olacak, hızlı ve güvenilir.
"""

PROJECT_NAME = "Yerel Esnaf Sipariş Uygulaması"

# ── Test Çalıştır ─────────────────────────────────────────────────────────────
if __name__ == "__main__":
    project_slug = slug(PROJECT_NAME)
    project_dir = os.path.join("output", project_slug)
    ensure_dir(project_dir)

    agent = DiscoveryAgent(project_dir=project_dir)
    result = agent.run({
        "project_name": PROJECT_NAME,
        "customer_idea": TEST_IDEA.strip()
    })

    print("\n" + "="*60)
    print("TEST SONUCU")
    print("="*60)
    print(f"Sorun Tanimi : {result['problem_statement'][:80]}...")
    print(f"Hedef Kitle  : {len(result['target_audience'])} segment")
    print(f"Rakipler     : {len(result['competitors'])} rakip")
    print(f"Fizibilite   : {result['feasibility'].get('verdict')}")
    print(f"Rapor        : {result['report_path']}")
    print("="*60)
