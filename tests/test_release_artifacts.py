import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path

from setuptools import build_meta


ROOT = Path(__file__).resolve().parents[1]


class ReleaseArtifactTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmpdir = tempfile.TemporaryDirectory()
        cls.dist_dir = Path(cls._tmpdir.name)
        cls.wheel_name = build_meta.build_wheel(str(cls.dist_dir))
        cls.sdist_name = build_meta.build_sdist(str(cls.dist_dir))
        cls.wheel_path = cls.dist_dir / cls.wheel_name
        cls.sdist_path = cls.dist_dir / cls.sdist_name

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmpdir.cleanup()

    def test_wheel_metadata_and_entry_points_match_project_contract(self) -> None:
        with zipfile.ZipFile(self.wheel_path) as zf:
            names = set(zf.namelist())
            metadata_name = next(name for name in names if name.endswith('.dist-info/METADATA'))
            entrypoints_name = next(name for name in names if name.endswith('.dist-info/entry_points.txt'))
            metadata = zf.read(metadata_name).decode('utf-8')
            entrypoints = zf.read(entrypoints_name).decode('utf-8')

        self.assertIn('Name: omm', metadata)
        self.assertIn('Version: 2.2.0', metadata)
        self.assertIn('omm = omm.cli:main', entrypoints)
        self.assertIn('omm-debug = omm.compat.cli:main', entrypoints)

    def test_wheel_contains_runtime_services_and_cli_surface(self) -> None:
        with zipfile.ZipFile(self.wheel_path) as zf:
            names = set(zf.namelist())

        required = {
            'omm/cli.py',
            'omm/runtime/agent/skills.py',
            'omm/runtime/agent/mcp.py',
            'omm/runtime/services/__init__.py',
            'omm/runtime/services/agent.py',
            'omm/runtime/services/memory.py',
            'omm/runtime/services/omx_provider.py',
            'omm/runtime/services/provider_packets.py',
            'omm/runtime/services/turn_commit.py',
            'omm/integrations/omx_provider.py',
            'omm/runtime/services/bridge_omx.py',
            'omm/runtime/services/audit.py',
        }
        self.assertEqual(sorted(required - names), [])

    def test_sdist_contains_docs_scripts_and_runtime_templates(self) -> None:
        with tarfile.open(self.sdist_path, 'r:gz') as tf:
            names = tf.getnames()
            root = names[0].split('/', 1)[0]
            normalized = {name[len(root) + 1:] for name in names if name.startswith(root + '/')}
            pkg_info = tf.extractfile(f'{root}/PKG-INFO').read().decode('utf-8')

        required = {
            'docs/quickstart.md',
            'docs/usage.md',
            'docs/2.2-omx-hook-provider.md',
            'docs/operator-quickstart.md',
            'scripts/portable-omm.sh',
            'scripts/verify_release_artifacts.sh',
            'runtime_data/skills/INDEX.md',
            'runtime_data/mcp/registry.json',
            'runtime_data/store/turns.jsonl',
        }
        self.assertEqual(sorted(required - normalized), [])
        self.assertIn('Name: omm', pkg_info)
        self.assertIn('Version: 2.2.0', pkg_info)

    def test_release_artifacts_do_not_embed_workspace_specific_paths(self) -> None:
        with zipfile.ZipFile(self.wheel_path) as zf:
            wheel_text = zf.read(next(name for name in zf.namelist() if name.endswith('.dist-info/METADATA'))).decode('utf-8')
        with tarfile.open(self.sdist_path, 'r:gz') as tf:
            names = tf.getnames()
            root = names[0].split('/', 1)[0]
            readme = tf.extractfile(f'{root}/README.md').read().decode('utf-8')

        self.assertNotIn('/public/home/leung315/', wheel_text)
        self.assertNotIn('/public/home/leung315/', readme)


if __name__ == '__main__':
    unittest.main()
