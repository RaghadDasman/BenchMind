"""
Custom metric plugin system — PRD Section 9 Advanced
======================================================
Plugins live in backend/plugins/*.py and are loaded at startup.
Each plugin file must define:

  def get_plugin() -> type[BaseEvaluator]:
      return MyCustomEvaluator

Or for multiple evaluators:

  def get_plugins() -> list[type[BaseEvaluator]]:
      return [MyEval1, MyEval2]

Example plugin file (backend/plugins/my_metric.py):
---------------------------------------------------
from app.evaluators.registry import BaseEvaluator

class ExactLengthEvaluator(BaseEvaluator):
    metric_name = "exact_length_match"

    async def evaluate(self, prediction, reference, context="", **kw):
        score = 1.0 if len(prediction) == len(reference or "") else 0.0
        return score, f"pred={len(prediction)} ref={len(reference or '')}", {}

def get_plugin():
    return ExactLengthEvaluator
---------------------------------------------------

Register via API:
  POST /api/v1/plugins/register
  {"plugin_file": "my_metric.py"}

Or auto-loads all *.py files in the plugins/ directory at startup.
"""

from __future__ import annotations
import importlib.util
import sys
from pathlib import Path
import structlog

log = structlog.get_logger()
PLUGIN_DIR = Path(__file__).parent.parent.parent / "plugins"  # backend/plugins/


def load_plugins(registry: dict) -> dict:
    """
    Auto-load all *.py plugin files from the plugins directory.
    Returns updated registry dict.
    """
    plugin_files = [f for f in PLUGIN_DIR.glob("*.py") if f.name != "__init__.py"]
    loaded = 0
    for pfile in plugin_files:
        try:
            spec = importlib.util.spec_from_file_location(f"benchmind_plugin_{pfile.stem}", pfile)
            if spec is None or spec.loader is None:
                continue
            module = importlib.util.module_from_spec(spec)
            sys.modules[spec.name] = module
            spec.loader.exec_module(module)

            # Support both single and multiple plugins per file
            if hasattr(module, "get_plugins"):
                for cls in module.get_plugins():
                    registry[cls.metric_name] = cls
                    loaded += 1
                    log.info("plugin_loaded", metric=cls.metric_name, file=pfile.name)
            elif hasattr(module, "get_plugin"):
                cls = module.get_plugin()
                registry[cls.metric_name] = cls
                loaded += 1
                log.info("plugin_loaded", metric=cls.metric_name, file=pfile.name)
        except Exception as e:
            log.warning("plugin_load_failed", file=pfile.name, error=str(e))

    if loaded:
        log.info("plugins_loaded", count=loaded, total_metrics=len(registry))
    return registry
