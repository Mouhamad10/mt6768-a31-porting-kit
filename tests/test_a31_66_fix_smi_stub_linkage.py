import importlib.util
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "a31_66_fix_smi_stub_linkage.py"
SPEC = importlib.util.spec_from_file_location("a31_66_fix_smi_stub_linkage", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class SmiStubLinkageTests(unittest.TestCase):
    def fixture(self):
        return """#if IS_ENABLED(CONFIG_DEVICE_MODULES_MTK_SMI)
s32 mtk_smi_golden_set(bool enable, bool is_larb, u32 id, u32 port);
int smi_ut_dump_get(const char *val, const struct kernel_param *kp);
#else
s32 mtk_smi_golden_set(bool enable, bool is_larb, u32 id, u32 port)
{
    return 0;
}
int smi_ut_dump_get(const char *val, const struct kernel_param *kp)
{
    return 0;
}
#endif
"""

    def test_fallbacks_become_translation_unit_local(self):
        result = MODULE.transform(self.fixture())
        self.assertIn("static inline s32\nmtk_smi_golden_set", result)
        self.assertIn("static inline int\nsmi_ut_dump_get", result)
        self.assertEqual(result.count("mtk_smi_golden_set"), 2)
        self.assertEqual(result.count("smi_ut_dump_get"), 2)

    def test_rejects_source_drift(self):
        old = next(iter(MODULE.REPLACEMENTS))
        with self.assertRaisesRegex(ValueError, "unexpected"):
            MODULE.transform(self.fixture().replace(old, old.replace("s32 ", "long "), 1))

    def test_rejects_double_application(self):
        once = MODULE.transform(self.fixture())
        with self.assertRaisesRegex(ValueError, "unexpected|already"):
            MODULE.transform(once)


if __name__ == "__main__":
    unittest.main()
