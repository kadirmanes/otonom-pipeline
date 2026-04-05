import logging
from state.orchestrator import Orchestrator

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("pipeline")

changed_file = "app/models/user_model.py"
artifacts = ["contract_data", "openapi.json", "schemas", "tests"]

logger.info("Pipeline starting | changed_file=%s | artifacts=%s", changed_file, artifacts)

orchestrator = Orchestrator()
result = orchestrator.execute_pipeline(changed_file, artifacts)

logger.info(
    "Pipeline complete | mode=%s | patches=%d",
    result.get("mode"),
    len(result.get("patches", [])),
)

print(result)
