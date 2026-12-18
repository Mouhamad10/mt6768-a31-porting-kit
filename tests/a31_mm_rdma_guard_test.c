/* SPDX-License-Identifier: GPL-2.0 */
#include <assert.h>
#include <stdio.h>
#include "mm_rdma_guard.h"
#include "mm_switch.h"

struct mock {
    unsigned int on, enabled, video, line, run, ready_after;
    unsigned int reads, running_reads, delays, latches;
    char fail;
};
static int power(void *p, unsigned int *v) { struct mock *m = p; *v = m->on; return m->fail == 'P' ? -EIO : 0; }
static int enabled(void *p, unsigned int *v) { struct mock *m = p; *v = m->enabled; return m->fail == 'E' ? -EIO : 0; }
static int video(void *p, unsigned int *v) { struct mock *m = p; *v = m->video; return m->fail == 'V' ? -EIO : 0; }
static int line(void *p, unsigned int *v) { struct mock *m = p; m->reads++; *v = m->line || (m->ready_after && m->delays >= m->ready_after); return m->fail == 'L' ? -EIO : 0; }
static int running(void *p, unsigned int *v) { struct mock *m = p; m->running_reads++; *v = m->run; return m->fail == 'R' ? -EIO : 0; }
static void delay(void *p) { ((struct mock *)p)->delays++; }
static const struct a31_rdma_ops rdma_ops = {power, enabled, video, line, running, delay};
static int parent(void *p, unsigned int *v) { (void)p; *v = 0; return 0; }
static int clear(void *p) { (void)p; return 0; }
static int set(void *p, unsigned int v) { (void)p; (void)v; return 0; }
static int latch(void *p) { struct a31_rdma_guard *g = p; ((struct mock *)g->ctx)->latches++; return 0; }
static const struct a31_mm_ops switch_ops = {parent, clear, set, a31_rdma_check, latch};

int main(void)
{
    struct mock m = {0};
    struct a31_rdma_guard guard = {&rdma_ops, &m};
    struct a31_mm_state state = {0};
    const char errors[] = "PEVLR";
    unsigned int i;
    assert(a31_rdma_check(NULL) == -EINVAL);
    assert(a31_rdma_check(&guard) == 0 && m.reads == 0);
    m.on = 2;
    assert(a31_rdma_check(&guard) == -EAGAIN && m.reads == 0);
    m.on = 1; m.enabled = 2;
    assert(a31_rdma_check(&guard) == -EAGAIN && m.reads == 0);
    m.enabled = 1; m.video = 2;
    assert(a31_rdma_check(&guard) == -EAGAIN && m.reads == 0);
    m.video = 0; m.run = 2;
    assert(a31_rdma_check(&guard) == -EAGAIN && m.delays == 0);
    m = (struct mock){.on=1};
    assert(a31_rdma_check(&guard) == 0 && m.reads == 0);
    m.enabled = m.video = 1;
    assert(a31_rdma_check(&guard) == 0 && m.reads == 0);
    m.video = 0; m.line = 1;
    assert(a31_rdma_check(&guard) == 0 && m.reads == 1 && m.running_reads == 0);
    m.line = 0;
    assert(a31_rdma_check(&guard) == 0 && m.running_reads == 1 && m.delays == 0);
    m.run = 1; m.ready_after = 3;
    assert(a31_rdma_check(&guard) == 0 && m.delays == 3);
    for (i = 0; i < sizeof(errors) - 1; i++) {
        m = (struct mock){.on=1,.enabled=1,.run=1,.fail=errors[i]};
        assert(a31_rdma_check(&guard) == -EIO && m.delays == 0);
    }
    m = (struct mock){.on=1,.enabled=1,.run=1};
    assert(a31_mm_switch(&state, &switch_ops, &guard, 1) == -ETIMEDOUT);
    assert(m.reads == 1000 && m.running_reads == 1000 && m.delays == 1000);
    assert(state.faulted && m.latches == 0);
    assert(a31_mm_switch(&state, &switch_ops, &guard, 1) == -EIO && m.reads == 1000);
    state.faulted = 0; m = (struct mock){.on=1,.enabled=1,.run=1,.ready_after=1};
    assert(a31_mm_switch(&state, &switch_ops, &guard, 1) == 0 && m.latches == 1);
    puts("PASS: skip paths, short-circuit, readiness, 5 read errors, bounded timeout, no latch after failure, successful latch");
    return 0;
}
