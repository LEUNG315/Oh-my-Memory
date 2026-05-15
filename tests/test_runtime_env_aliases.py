import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from omm.runtime.env import settings_from_sources


class RuntimeEnvAliasTests(unittest.TestCase):
    def test_new_agent_env_aliases_map_to_existing_settings(self) -> None:
        with TemporaryDirectory() as tmpdir:
            env_file = Path(tmpdir, "omm.env")
            env_file.write_text(
                "\n".join(
                    [
                        f"OMM_MEMORY_ROOT={tmpdir}",
                        "OMM_PROFILE=single_agent",
                        "OMM_AGENT_WORKDIR=/tmp/workspace",
                        "OMM_AGENT_ALLOWED_TOOLS=skill",
                        "OMM_AGENT_ALLOWED_PATHS=/tmp/workspace",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )

            settings = settings_from_sources(env_file=str(env_file))

        self.assertEqual(settings.runtime_root, Path(tmpdir))
        self.assertEqual(settings.operator_profile.value, "bounded_coder")
        self.assertEqual(settings.host_backend_workdir, Path("/tmp/workspace"))
        self.assertEqual(settings.host_backend_allowed_tools, ["skill"])
        self.assertEqual(settings.host_backend_allowed_paths, ["/tmp/workspace"])


if __name__ == "__main__":
    unittest.main()
