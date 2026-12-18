#!/usr/bin/env python3
"""Repair an incorrect array index in native composite registration unwind.

The A31 TOP provider allocates a fresh onecell array and checks unique IDs
before registering its eight audio composites. Test the actual C unwind
loop at every possible failure point, using sparse IDs and a fixed-clock
sentinel. The test performs no MMIO and does not run a kernel.
"""
import argparse
import hashlib
import re
import subprocess
from pathlib import Path

PIN = "847afad3aa8d48582089bfaac8a6cc37ecf6acea5fe39f4b80d02304ffe395df"
OLD = "if (IS_ERR_OR_NULL(clk_data->hws[mcs->id]))"
NEW = "if (IS_ERR_OR_NULL(clk_data->hws[mc->id]))"


def extract(source):
    start = source.index("int mtk_clk_register_composites(")
    end = source.index("EXPORT_SYMBOL_GPL(mtk_clk_register_composites);", start)
    body = source[start:end]
    loop = re.search(r"err:\s*(while \(--i >= 0\) \{.*?\n\t\})", body, re.S)
    if not loop:
        raise ValueError("unrecognized composite unwind")
    return loop[1]


def adapt(source):
    if hashlib.sha256(source).hexdigest() != PIN:
        raise ValueError("unexpected native clk-mtk.c")
    text = source.decode()
    loop = extract(text)
    if text.count(OLD) != 1 or loop.count(OLD) != 1:
        raise ValueError("unexpected wrong-index occurrence")
    result = text.replace(OLD, NEW)
    if extract(result) != loop.replace(OLD, NEW):
        raise ValueError("unexpected unwind change")
    return result


def test_source(loop):
    return r'''
#include <assert.h>
#include <errno.h>
#include <stdio.h>
#include <stdint.h>
#include <stddef.h>
struct clk_hw { int id; };
struct mtk_composite { int id; };
struct clk_hw_onecell_data { struct clk_hw *hws[128]; };
#define ERR_PTR(e) ((struct clk_hw *)(intptr_t)(e))
#define IS_ERR_OR_NULL(p) (!(p) || (uintptr_t)(p) >= (uintptr_t)-4095)
static int freed[8], count;
static void mtk_clk_unregister_composite(struct clk_hw *hw)
{
    assert(!IS_ERR_OR_NULL(hw));
    assert(count < 8);
    freed[count++] = hw->id;
}
static void run_unwind(const struct mtk_composite *mcs,
                       struct clk_hw_onecell_data *clk_data, int i)
{
''' + loop + r'''
}
int main(void)
{
    const struct mtk_composite rows[8] = {{101},{73},{99},{75},{100},{74},{98},{76}};
    struct clk_hw clocks[8], sentinel = {0};
    for (int failed = 0; failed <= 8; failed++) {
        struct clk_hw_onecell_data data;
        count = 0;
        for (int i = 0; i < 128; i++) data.hws[i] = ERR_PTR(-ENOENT);
        data.hws[0] = &sentinel;
        for (int i = 0; i < failed; i++) {
            clocks[i].id = rows[i].id;
            data.hws[rows[i].id] = &clocks[i];
        }
        run_unwind(rows, &data, failed);
        assert(count == failed);
        for (int i = 0; i < failed; i++)
            assert(freed[i] == rows[failed - 1 - i].id);
        for (int i = 0; i < 8; i++)
            assert(data.hws[rows[i].id] == ERR_PTR(-ENOENT));
        assert(data.hws[0] == &sentinel);
    }
    /* An absent first slot must not suppress cleanup of later slots. */
    struct clk_hw_onecell_data data;
    for (int i = 0; i < 128; i++) data.hws[i] = ERR_PTR(-ENOENT);
    count = 0;
    clocks[1].id = rows[1].id;
    data.hws[rows[1].id] = &clocks[1];
    run_unwind(rows, &data, 2);
    assert(count == 1 && freed[0] == rows[1].id);
    assert(data.hws[rows[1].id] == ERR_PTR(-ENOENT));
    puts("PASS: 9 failure prefixes and sparse absent-first-slot case");
    return 0;
}
'''


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("report_dir", type=Path)
    a = p.parse_args()
    raw = a.source.read_bytes()
    fixed = adapt(raw)
    a.report_dir.mkdir(parents=True, exist_ok=True)
    for name, text in (("before", raw.decode()), ("after", fixed)):
        c = a.report_dir / (name + ".c")
        exe = a.report_dir / (name + ".test")
        c.write_text(test_source(extract(text)))
        subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", str(c), "-o", str(exe)], check=True)
        proc = subprocess.run([str(exe.resolve())], cwd=a.report_dir, capture_output=True, text=True)
        (a.report_dir / (name + ".log")).write_text(proc.stdout + proc.stderr + "\nreturncode=" + str(proc.returncode) + "\n")
        if name == "before" and proc.returncode == 0:
            raise RuntimeError("negative control unexpectedly passed")
        if name == "after" and proc.returncode != 0:
            raise RuntimeError("corrected unwind regression")
        exe.unlink()
    a.output.write_text(fixed)


if __name__ == "__main__":
    main()
