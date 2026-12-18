import importlib.util
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "a31_66_fix_mml_aee_guard.py"
SPEC = importlib.util.spec_from_file_location("a31_66_fix_mml_aee_guard", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class MmlAeeGuardTest(unittest.TestCase):
    def test_adds_loud_non_aee_fallback_and_preserves_vendor_path(self):
        source = "#define mml_pq_util_aee(module, fmt, args...) old\n" + MODULE.ANCHOR
        result = MODULE.transform(source)
        self.assertIn("_aee_api(DB_OPT_MML_PQ", result)
        self.assertIn("#else", result)
        self.assertIn('pr_err("[mml_pq][%s] " fmt, module, ##args)', result)
        self.assertEqual(result.count("#define mml_pq_util_aee"), 2)

    def test_rejects_changed_or_missing_anchor(self):
        with self.assertRaisesRegex(ValueError, "unexpected"):
            MODULE.transform("#if 0\n#endif\n")

    def test_rejects_double_application(self):
        once = MODULE.transform(
            "#define mml_pq_util_aee(module, fmt, args...) old\n" + MODULE.ANCHOR
        )
        with self.assertRaisesRegex(ValueError, "unexpected|already"):
            MODULE.transform(once)


if __name__ == "__main__":
    unittest.main()
