import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from omm.runtime.boundaries import describe_runtime_read_boundaries
from omm.runtime.agent.policy import build_runtime_capability_access
from omm.runtime.agent.skills import load_runtime_skills
from omm.runtime.agent.mcp import load_mcp_registry
from omm.runtime.settings import OmmSettings


class RuntimeCapabilitiesTests(unittest.TestCase):
    def test_runtime_read_boundaries_split_memory_and_audit(self) -> None:
        boundaries = describe_runtime_read_boundaries()

        self.assertIn("fact_view", boundaries["memory_native_reads"])
        self.assertIn("session_recovery_view", boundaries["audit_derived_reads"])
        self.assertIn("legacy_cli_passthrough", boundaries["compat_only_reads"])

    def test_load_runtime_skills_reads_index_and_skill_files(self) -> None:
        with TemporaryDirectory() as tmpdir:
            runtime_root = Path(tmpdir)
            skills_dir = runtime_root / "skills"
            skills_dir.mkdir(parents=True)
            (skills_dir / "INDEX.md").write_text(
                "# Skills Index\n\n## Active Skills\n\n- [Bridge Sync](bridge-sync.md)\n",
                encoding="utf-8",
            )
            (skills_dir / "bridge-sync.md").write_text(
                "---\n"
                "name: Bridge Sync\n"
                "description: Sync OMX bridge turns.\n"
                "category: bridge\n"
                "tags: [omx, sync]\n"
                "version: 2.1\n"
                "entry: bridge-sync.md\n"
                "---\n"
                "# Bridge Sync\n\n同步 OMX bridge turns。\n",
                encoding="utf-8",
            )

            registry = load_runtime_skills(runtime_root)

        self.assertEqual(registry.index_path.name, "INDEX.md")
        self.assertEqual(len(registry.skills), 1)
        self.assertEqual(registry.skills[0].name, "Bridge Sync")
        self.assertEqual(registry.skills[0].category, "bridge")
        self.assertEqual(registry.skills[0].tags, ["omx", "sync"])
        self.assertEqual(registry.skills[0].version, "2.1")
        self.assertEqual(registry.skills[0].entry, "bridge-sync.md")
        self.assertEqual(registry.issues, [])

    def test_load_runtime_skills_reports_duplicate_names_and_broken_links(self) -> None:
        with TemporaryDirectory() as tmpdir:
            runtime_root = Path(tmpdir)
            skills_dir = runtime_root / "skills"
            skills_dir.mkdir(parents=True)
            (skills_dir / "INDEX.md").write_text(
                "# Skills Index\n\n- [One](one.md)\n- [Missing](missing.md)\n",
                encoding="utf-8",
            )
            for rel in ("one.md", "two.md"):
                (skills_dir / rel).write_text(
                    "---\nname: Duplicate Skill\n---\n# Duplicate Skill\n\nsummary\n",
                    encoding="utf-8",
                )

            registry = load_runtime_skills(runtime_root)

        issue_codes = {issue.code for issue in registry.issues}
        self.assertIn("broken_index_link", issue_codes)
        self.assertIn("duplicate_skill_name", issue_codes)
        self.assertIn("missing_from_index", issue_codes)

    def test_load_mcp_registry_reads_runtime_resources(self) -> None:
        with TemporaryDirectory() as tmpdir:
            runtime_root = Path(tmpdir)
            mcp_dir = runtime_root / "mcp"
            mcp_dir.mkdir(parents=True)
            (mcp_dir / "registry.json").write_text(
                json.dumps(
                    {
                        "servers": [
                            {
                                "name": "local-memory",
                                "transport": "stdio",
                                "resources": [
                                    {"resource": "facts", "uri": "memory://facts", "title": "Facts"},
                                ],
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )

            registry = load_mcp_registry(runtime_root, server="local-memory", resource="facts")

        self.assertEqual(len(registry.servers), 1)
        self.assertEqual(registry.servers[0].name, "local-memory")
        self.assertEqual(registry.servers[0].transport, "stdio")
        self.assertEqual(registry.servers[0].resources[0].resource, "facts")
        self.assertEqual(registry.servers[0].resources[0].uri, "memory://facts")

    def test_load_mcp_registry_reports_partial_registry_errors(self) -> None:
        with TemporaryDirectory() as tmpdir:
            runtime_root = Path(tmpdir)
            mcp_dir = runtime_root / "mcp"
            mcp_dir.mkdir(parents=True)
            (mcp_dir / "registry.json").write_text(
                json.dumps(
                    {
                        "servers": [
                            {
                                "name": "dup",
                                "resources": [{"resource": "facts", "uri": "memory://facts"}],
                            },
                            {
                                "name": "dup",
                                "resources": [{"resource": "broken"}],
                            },
                        ]
                    }
                ),
                encoding="utf-8",
            )

            registry = load_mcp_registry(runtime_root)

        issue_codes = {issue.code for issue in registry.issues}
        self.assertIn("duplicate_server_name", issue_codes)
        self.assertIn("invalid_resource", issue_codes)

    def test_runtime_capability_access_follows_tool_policy(self) -> None:
        unrestricted = build_runtime_capability_access(OmmSettings(runtime_root=Path("/tmp/runtime")))
        self.assertTrue(unrestricted.skills_visible)
        self.assertTrue(unrestricted.mcp_visible)

        gated = build_runtime_capability_access(
            OmmSettings(
                runtime_root=Path("/tmp/runtime"),
                host_backend_allowed_tools=["skill"],
            )
        )
        self.assertTrue(gated.skills_visible)
        self.assertFalse(gated.mcp_visible)


if __name__ == "__main__":
    unittest.main()
