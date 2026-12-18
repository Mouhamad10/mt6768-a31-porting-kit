/* SPDX-License-Identifier: GPL-2.0 */
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "mm_switch.h"

struct mock {
    char trace[16];
    unsigned int count;
    unsigned int current;
    unsigned int staged;
    char fail;
};

static int event(struct mock *m, char code)
{
    assert(m->count < sizeof(m->trace) - 1);
    m->trace[m->count++] = code;
    m->trace[m->count] = '\0';
    return m->fail == code ? -ETIMEDOUT : 0;
}

static int read_parent(void *data, unsigned int *parent)
{
    struct mock *m = data;
    *parent = m->current;
    return event(m, 'R');
}

static int clear_parent(void *data) { return event(data, 'C'); }
static int set_parent(void *data, unsigned int parent)
{
    struct mock *m = data;
    m->staged = parent;
    return event(m, 'S');
}
static int check_display(void *data) { return event(data, 'G'); }
static int latch_update(void *data)
{
    struct mock *m = data;
    int ret = event(m, 'U');
    if (!ret)
        m->current = m->staged;
    return ret;
}

static const struct a31_mm_ops ops = {
    read_parent, clear_parent, set_parent, check_display, latch_update
};

int main(void)
{
    struct a31_mm_state state = {0};
    struct mock m = {.current = 1};
    struct a31_mm_ops incomplete = ops;
    const char *const traces[] = {"R", "RC", "RCS", "RCSG", "RCSGU"};
    const char failures[] = "RCSGU";
    unsigned int i;

    assert(a31_mm_switch(&state, &ops, &m, 7) == 0);
    assert(strcmp(m.trace, "RCSGU") == 0 && m.current == 7 && !state.faulted);
    memset(&m, 0, sizeof(m));
    m.current = 3;
    assert(a31_mm_switch(&state, &ops, &m, 3) == 0);
    assert(strcmp(m.trace, "R") == 0);
    memset(&m, 0, sizeof(m));
    assert(a31_mm_switch(&state, &ops, &m, 8) == -EINVAL && m.count == 0);
    incomplete.check_display = NULL;
    assert(a31_mm_switch(&state, &incomplete, &m, 1) == -EINVAL && m.count == 0);
    m.current = 8;
    assert(a31_mm_switch(&state, &ops, &m, 1) == -EIO);
    assert(strcmp(m.trace, "R") == 0 && !state.faulted);

    for (i = 0; i < sizeof(failures) - 1; i++) {
        unsigned int count;
        memset(&m, 0, sizeof(m));
        state.faulted = 0;
        m.fail = failures[i];
        assert(a31_mm_switch(&state, &ops, &m, 2) == -ETIMEDOUT);
        assert(strcmp(m.trace, traces[i]) == 0);
        assert(state.faulted == (i != 0));
        assert(m.current == 0);
        if (state.faulted) {
            count = m.count;
            assert(a31_mm_switch(&state, &ops, &m, 4) == -EIO);
            assert(m.count == count);
        }
    }
    puts("PASS: changed, unchanged, invalid index, absent guard, invalid read, five I/O failures, and fault latch");
    return 0;
}
