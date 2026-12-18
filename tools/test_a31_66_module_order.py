import unittest
from a31_66_module_order import NAMES, ordered


class OrderTest(unittest.TestCase):
    def test_graph(self):
        rows = ["extra/" + m + ".ko:" for m in sorted(NAMES)]
        def edge(m, deps):
            rows[sorted(NAMES).index(m)] = "extra/" + m + ".ko:" + "".join(" extra/" + d + ".ko" for d in deps)
        edge("mod-s2mu106-muic", ["mod-core-muic", "mod-s2mu106-core"])
        edge("mtk-smi-dbg", ["mtk-smi"])
        edge("mtk-cmdq-drv-ext", ["mtk-smi-dbg", "iommu_debug", "irq-dbg", "mmprofile"])
        self.assertEqual(len(ordered(rows)), 11)
        for invalid in (rows[:-1], rows + rows[:1]):
            self.assertRaises(ValueError, ordered, invalid)
        for deps in ([], ["unknown"], ["mtk-smi", "mtk-cmdq-drv-ext"]):
            edge("mtk-smi-dbg", deps)
            self.assertRaises(ValueError, ordered, rows)


if __name__ == "__main__":
    unittest.main()
