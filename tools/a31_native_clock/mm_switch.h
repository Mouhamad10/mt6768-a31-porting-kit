/* SPDX-License-Identifier: GPL-2.0 */
#ifndef A31_MM_SWITCH_H
#define A31_MM_SWITCH_H

#ifdef __KERNEL__
#include <linux/errno.h>
#else
#include <errno.h>
#endif

#define A31_MM_PARENT_COUNT 8U

struct a31_mm_state {
    int faulted;
};

/* All operations must be atomic and serialized by the caller. */
struct a31_mm_ops {
    int (*read_parent)(void *ctx, unsigned int *parent);
    int (*clear_parent)(void *ctx);
    int (*set_parent)(void *ctx, unsigned int parent);
    int (*check_display)(void *ctx);
    int (*latch_update)(void *ctx);
};

/* A315F stock ordering: clear, set, RDMA check, update; unchanged is a no-op.
 * A failed staging operation can leave unknown shadow bits. Do not issue
 * another update after such a failure; recovery needs a verified board path.
 * The caller must retain state for the lifetime of the provider.
 */
static inline int a31_mm_switch(struct a31_mm_state *state,
                               const struct a31_mm_ops *ops, void *ctx,
                               unsigned int parent)
{
    unsigned int old_parent;
    int ret;

    if (!state || !ops || !ops->read_parent || !ops->clear_parent ||
        !ops->set_parent || !ops->check_display || !ops->latch_update ||
        parent >= A31_MM_PARENT_COUNT)
        return -EINVAL;
    if (state->faulted)
        return -EIO;
    ret = ops->read_parent(ctx, &old_parent);
    if (ret)
        return ret;
    if (old_parent >= A31_MM_PARENT_COUNT)
        return -EIO;
    if (old_parent == parent)
        return 0;
    ret = ops->clear_parent(ctx);
    if (ret)
        goto fault;
    ret = ops->set_parent(ctx, parent);
    if (ret)
        goto fault;
    ret = ops->check_display(ctx);
    if (ret)
        goto fault;
    ret = ops->latch_update(ctx);
    if (ret)
        goto fault;
    return 0;
fault:
    state->faulted = 1;
    return ret;
}
#endif
