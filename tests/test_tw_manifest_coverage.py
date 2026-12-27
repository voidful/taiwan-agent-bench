"""tasks_tw covers the full original manifest."""
import unittest
import sys
from pathlib import Path
import yaml
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from integrate_benchmark_tw_manifest import NEW_IDS, include_integrated
from convert_pinchbench_to_claw_eval_zh import regenerate_zh_manifest

TASKS = ROOT / "tasks"
TW = ROOT / "tasks_tw"


def manifest_ids(p):
    d = yaml.safe_load(p.read_text(encoding="utf-8"))
    ids = set(d.get("run_first", []) or [])
    for arr in (d.get("categories", {}) or {}).values():
        ids.update(arr or [])
    return ids


class TwManifestCoverage(unittest.TestCase):
    def test_full_coverage(self):
        en = manifest_ids(TASKS / "manifest.yaml")
        have = {p.stem for p in TW.glob("*.md")}
        self.assertEqual(en - have, set(), f"missing: {sorted(en-have)}")
        self.assertEqual(have - en, set(NEW_IDS))
        self.assertEqual(have, manifest_ids(TW / "manifest.yaml"))

    def test_manifest_preserves_structure(self):
        en = yaml.safe_load((TASKS / "manifest.yaml").read_text(encoding="utf-8"))
        tw = yaml.safe_load((TW / "manifest.yaml").read_text(encoding="utf-8"))
        self.assertEqual(tw.get("run_first"), en.get("run_first"))
        self.assertEqual(tw["core"], en["core"])
        rebuilt = include_integrated(regenerate_zh_manifest(TASKS / "manifest.yaml", TW), TW)
        self.assertEqual(rebuilt, tw)
        self.assertEqual(include_integrated(rebuilt, TW), tw)


if __name__ == "__main__":
    unittest.main()
