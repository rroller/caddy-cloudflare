import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1] / 'scripts'))
import build


class PublishRecovery(unittest.TestCase):
    def test_unchanged_image_exposes_digest_without_rebuilding_or_pushing(self):
        inputs = {'caddy': '2.11.9', 'cloudflare': 'v0.2.4',
                  'builder': 'builder-digest', 'runtime': 'runtime-digest',
                  'revision': 'source-commit'}
        fingerprint = hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()
        digest = 'sha256:' + 'a' * 64
        metadata = {'Config': {'Labels': {build.INPUT_LABEL: fingerprint}},
                    'RepoDigests': ['ghcr.io/example/caddy@' + digest]}
        cwd = Path.cwd()
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'outputs'
            try:
                with patch.object(build, 'ROOT', Path(directory)), \
                     patch.object(sys, 'argv', ['build.py', '--publish', '--image', 'ghcr.io/example/caddy']), \
                     patch.dict(os.environ, {'GITHUB_SHA': inputs['revision'], 'GITHUB_OUTPUT': str(output)}), \
                     patch.object(build, 'fetch_json', side_effect=[[{'tag_name': 'v2.11.9'}], {'Version': 'v0.2.4'}]), \
                     patch.object(build, 'base_digest', side_effect=['builder-digest', 'runtime-digest']), \
                     patch.object(build, 'inspect_image', return_value=metadata), \
                     patch.object(build, 'run', return_value=SimpleNamespace(returncode=0)) as run:
                    build.main()
                run.assert_called_once_with('docker', 'pull', 'ghcr.io/example/caddy:2', check=False)
                self.assertEqual(output.read_text(), 'published=false\nimage=ghcr.io/example/caddy\ndigest=' + digest + '\n')
                info = json.loads((Path(directory) / 'build-info.json').read_text())
                self.assertTrue(info['unchanged'])
                self.assertEqual(info['digest'], digest)
            finally:
                os.chdir(cwd)

    def test_digest_is_for_exact_repository_and_is_immutable(self):
        digest = 'sha256:' + 'b' * 64
        self.assertEqual(build.image_digest('ghcr.io/example/caddy', {
            'RepoDigests': ['other/image@sha256:' + 'a' * 64, 'ghcr.io/example/caddy@' + digest]}), digest)
        for entries in [[], ['other/image@' + digest], ['ghcr.io/example/caddy@sha256:bad']]:
            with self.subTest(entries=entries), self.assertRaises(RuntimeError):
                build.image_digest('ghcr.io/example/caddy', {'RepoDigests': entries})
