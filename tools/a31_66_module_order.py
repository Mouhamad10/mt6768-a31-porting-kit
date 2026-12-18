"""Validate staged A31 modules without loading anything."""
import graphlib
import subprocess
import sys
from pathlib import Path

NAMES = set("""mod-core-muic mod-muic-notifier mod-s2mu106-core mod-s2mu106-muic
s2mu106_fuelgauge iommu_debug irq-dbg mmprofile mtk-smi mtk-smi-dbg mtk-cmdq-drv-ext""".split())


def ordered(rows):
    graph = {}
    for row in rows:
        module, deps = row.split(":")
        if module in graph:
            raise ValueError(module)
        graph[module] = deps.split()
    expected = {"extra/" + name + ".ko" for name in NAMES}
    if set(graph) != expected or any(set(v) - expected for v in graph.values()):
        raise ValueError("unexpected module inventory")
    order = list(graphlib.TopologicalSorter(graph).static_order())
    for consumer, providers in {
        "mtk-cmdq-drv-ext": ["mtk-smi-dbg", "iommu_debug", "irq-dbg", "mmprofile"],
        "mtk-smi-dbg": ["mtk-smi"],
        "mod-s2mu106-muic": ["mod-core-muic", "mod-s2mu106-core"],
    }.items():
        if any("extra/" + p + ".ko" not in graph["extra/" + consumer + ".ko"] for p in providers):
            raise ValueError(consumer)
    return order


if __name__ == "__main__":
    root, release = sys.argv[1:]
    base = Path(root) / "lib/modules" / release
    rows = (base / "modules.dep").read_text().splitlines()
    order = ordered(rows)
    for item in order:
        result = subprocess.check_output(
            ["modprobe", "-C", "/dev/null", "-d", root, "-S", release,
             "--show-depends", Path(item).stem], text=True)
        paths = [Path(line.split()[1]).relative_to(base).as_posix()
                 for line in result.splitlines() if line.startswith("insmod ")]
        if not paths or paths[-1] != item or any(p not in order[:order.index(item)] for p in paths[:-1]):
            raise ValueError(result)
    print(*(Path(p).name for p in order), sep="\n")
