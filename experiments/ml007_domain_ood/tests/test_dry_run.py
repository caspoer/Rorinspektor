import json
import pathlib
import subprocess
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ml007.dry_run import run_synthetic


class DryRunTests(unittest.TestCase):
    def test_synthetic_fold(self):
        result = run_synthetic()
        self.assertTrue(result['synthetic'])
        self.assertTrue(result['pipe_roles_disjoint'])
        self.assertTrue(result['event_roles_disjoint'])
        self.assertFalse(result['model_training'])
        self.assertFalse(result['model_weights_loaded'])
        self.assertFalse(result['images_read'])
        self.assertEqual(result['preflight']['events'], 112)
        self.assertEqual(result['role_counts']['adapt']['events'], 32)
        self.assertEqual(result['adaptation_budgets'], {'25': 25, '50': None, '100': None, '200': None, '500': None})
        ood = result['evaluation']['ood']
        self.assertEqual(set(ood['dinov2']), {'cosine', 'knn', 'mahalanobis', 'entropy'})
        self.assertIn('disagreement', ood)
        self.assertIn('auroc', ood['disagreement'])
        json.dumps(result, allow_nan=False)

    def test_cli_does_not_write_files_and_rejects_flags(self):
        def snapshot():
            return {str(p.relative_to(ROOT)): (p.stat().st_size, p.stat().st_mtime_ns)
                    for p in ROOT.rglob('*') if p.is_file()}
        before = snapshot()
        run = subprocess.run([sys.executable, '-B', '-m', 'ml007.dry_run'], cwd=ROOT,
                             capture_output=True, text=True, check=True)
        self.assertTrue(json.loads(run.stdout)['synthetic'])
        reject = subprocess.run([sys.executable, '-B', '-m', 'ml007.dry_run', '--train'], cwd=ROOT,
                                capture_output=True, text=True)
        self.assertNotEqual(reject.returncode, 0)
        self.assertEqual(before, snapshot())


if __name__ == '__main__':
    unittest.main()
