import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class ReleaseLayoutTests(unittest.TestCase):
    def test_release_root_keeps_expected_support_assets(self) -> None:
        expected = [
            "docs/README.md",
            "docs/contract.md",
            "docs/operator-quickstart.md",
            "docs/package-layout.md",
            "docs/quickstart.md",
            "docs/usage.md",
            "config/omm.env.example",
            "scripts/bootstrap.sh",
            "scripts/bootstrap_portable.sh",
            "scripts/installed_smoke.sh",
            "scripts/portable-debug.sh",
            "scripts/portable-omm.sh",
            "scripts/portable-smoke.sh",
            "scripts/verify_release_artifacts.sh",
            "runtime_data/README.md",
            "runtime_data/SOUL.md",
            "runtime_data/USER.md",
            "runtime_data/STATE.json",
            "runtime_data/MEMORY.md",
            "runtime_data/TOOLS.md",
            "runtime_data/HEARTBEAT.md",
            "runtime_data/skills/INDEX.md",
            "runtime_data/mcp/registry.json",
            "runtime_data/knowledge/INDEX.md",
            "runtime_data/store/turns.jsonl",
            "runtime_data/store/facts.jsonl",
            "runtime_data/store/rules.jsonl",
            "runtime_data/store/artifacts.jsonl",
        ]
        missing = [item for item in expected if not (ROOT / item).exists()]
        self.assertEqual(missing, [])

    def test_readme_is_generic_and_points_at_present_paths(self) -> None:
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertNotIn("/public/home/leung315/", readme)
        self.assertIn("compatibility-only shim", readme)
        for rel in [
            "docs/package-layout.md",
            "docs/2.1-engineering-implementation-plan.md",
            "config/omm.env.example",
            "scripts/bootstrap.sh",
            "runtime_data/store/",
        ]:
            self.assertIn(rel, readme)

    def test_bootstrap_scripts_seed_store_not_legacy_v2_layout(self) -> None:
        for rel in ("scripts/bootstrap.sh", "scripts/bootstrap_portable.sh"):
            text = (ROOT / rel).read_text(encoding="utf-8")
            self.assertIn('STORE_ROOT="${RUNTIME_ROOT}/store"', text)
            self.assertNotIn('/v2/canonical', text)

    def test_docs_default_to_omm_and_compatibility_only_language(self) -> None:
        usage = (ROOT / "docs/usage.md").read_text(encoding="utf-8")
        operator = (ROOT / "docs/operator-quickstart.md").read_text(encoding="utf-8")
        package_layout = (ROOT / "docs/package-layout.md").read_text(encoding="utf-8")
        contract = (ROOT / "docs/contract.md").read_text(encoding="utf-8")
        self.assertNotIn("omm compat debug", usage)
        self.assertIn("compatibility-only CLI", usage)
        self.assertIn("portable-omm.sh", operator)
        self.assertIn("compatibility-only CLI", package_layout)
        self.assertIn("compatibility-only", contract)

    def test_smoke_and_release_scripts_verify_primary_omm_cli(self) -> None:
        smoke = (ROOT / "scripts/installed_smoke.sh").read_text(encoding="utf-8")
        release = (ROOT / "scripts/verify_release_artifacts.sh").read_text(encoding="utf-8")
        self.assertIn('OMM_BIN', smoke)
        self.assertIn('memory doctor', smoke)
        self.assertIn('agent skills doctor', smoke)
        self.assertIn('verify_wheel_metadata', release)
        self.assertIn('verify_sdist_metadata', release)


if __name__ == "__main__":
    unittest.main()
