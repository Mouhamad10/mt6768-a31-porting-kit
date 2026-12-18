import importlib.util
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "a31_66_mml_native_dmabuf_name.py"
SPEC = importlib.util.spec_from_file_location("a31_66_mml_native_dmabuf_name", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class MmlNativeDmaBufNameTests(unittest.TestCase):
    def fixture(self):
        return (
            "#include <linux/dma-buf.h>\n"
            + MODULE.VENDOR_INCLUDE
            + "void a(void *b) { mtk_dma_buf_set_name(b, \"a\"); }\n"
            + "void c(void *b) { mtk_dma_buf_set_name(b, \"c\"); }\n"
        )

    def test_uses_native_api_and_removes_vendor_heap_dependency(self):
        result = MODULE.transform(self.fixture())
        self.assertNotIn(MODULE.VENDOR_INCLUDE, result)
        self.assertNotIn(MODULE.VENDOR_CALL, result)
        self.assertEqual(len(MODULE.NATIVE_CALL_RE.findall(result)), 2)
        self.assertIn("#include <linux/dma-buf.h>", result)

    def test_rejects_source_drift(self):
        with self.assertRaisesRegex(ValueError, "unexpected"):
            MODULE.transform(self.fixture().replace("mtk_dma_buf_set_name", "changed", 1))

    def test_rejects_double_application(self):
        once = MODULE.transform(self.fixture())
        with self.assertRaisesRegex(ValueError, "unexpected|already"):
            MODULE.transform(once)


if __name__ == "__main__":
    unittest.main()
