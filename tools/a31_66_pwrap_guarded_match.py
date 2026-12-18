#!/usr/bin/env python3
"""Stage a compile-only MT6768 OF match, with fail-closed handoff guards.

The existing board has neither review marker. This tool does not modify DT,
authorize hardware access, or produce a flashable image.
"""
import argparse
import difflib
import hashlib
import json
import re
from pathlib import Path


def transform(old: str) -> str:
    assert "PWRAP_MT6768," in old
    assert "pwrap_mt6768_candidate __used" in old
    assert not re.search(r'\.compatible\s*=\s*"mediatek,mt6768-pwrap"', old)
    match = re.search(r'(?m)^(\s*\{\s*\.compatible\s*=\s*"mediatek,mt8183-pwrap"[^\n]*\},)$', old)
    assert match, "Missing unique donor match anchor"
    line = '\n\t{ .compatible = "mediatek,mt6768-pwrap", .data = &pwrap_mt6768_candidate },'
    new = old[:match.end()] + line + old[match.end():]
    anchor = "wrp->dev = &pdev->dev;"
    assert new.count(anchor) == 1
    # Keep all resource acquisition and device IO behind both review gates.
    guard = """
	/*
	 * The A31 DT currently carries neither review marker. A matched
	 * descriptor alone must never authorize unreviewed hardware access.
	 */
	if (wrp->master->type == PWRAP_MT6768) {
		struct device_node *root;
		bool reviewed;

		if (!of_machine_is_compatible("samsung,a31"))
			return -ENODEV;

		root = of_find_node_by_path("/");
		if (!root)
			return -ENODEV;
		reviewed = of_property_read_bool(root,
						"samsung,a31-clock-ownership-reviewed");
		of_node_put(root);
		if (!reviewed ||
		    !of_property_read_bool(np, "samsung,a31-pwrap-handoff-reviewed"))
			return -EOPNOTSUPP;
	}
"""
    new = new.replace(anchor, anchor + "\n" + guard, 1)
    # No attempt to cold-initialize the candidate with donor routines.
    cold = "if (!pwrap_readl(wrp, PWRAP_INIT_DONE2)) {"
    assert new.count(cold) == 1
    new = new.replace(cold, cold + """
		if (wrp->master->type == PWRAP_MT6768) {
			ret = -EOPNOTSUPP;
			goto err_out4;
		}
""", 1)
    probe = new[new.index("static int pwrap_probe("):]
    assert probe.index("samsung,a31-pwrap-handoff-reviewed") < probe.index("devm_platform_ioremap_resource_byname")
    assert probe.index("goto err_out4;", probe.index(cold)) < probe.index("pwrap_init(wrp)", probe.index(cold))
    return new


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    old = args.source.read_text()
    new = transform(old)
    args.output.mkdir(parents=True, exist_ok=True)
    path = "drivers/soc/mediatek/mtk-pmic-wrap.c"
    (args.output / "mt6768-pwrap-guarded-match.patch").write_text(
        "".join(difflib.unified_diff(old.splitlines(True), new.splitlines(True),
                                      fromfile="a/" + path, tofile="b/" + path)))
    args.source.write_text(new)
    result = {"source_sha256": hashlib.sha256(new.encode()).hexdigest(),
              "of_match_compilation_candidate": True,
              "required_clock_review_marker": "samsung,a31-clock-ownership-reviewed",
              "required_handoff_review_marker": "samsung,a31-pwrap-handoff-reviewed",
              "cold_initialization_allowed": False,
              "hardware_access_verified": False, "flashable": False}
    (args.output / "guarded-match.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
