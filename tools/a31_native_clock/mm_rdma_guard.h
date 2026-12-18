/* SPDX-License-Identifier: GPL-2.0 */
#ifndef A31_MM_RDMA_GUARD_H
#define A31_MM_RDMA_GUARD_H
#ifdef __KERNEL__
#include <linux/errno.h>
#else
#include <errno.h>
#endif

#define A31_RDMA_POLL_LIMIT 1000U

/* The caller owns the display power/mode lifetime and atomic serialization. */
struct a31_rdma_ops {
    int (*display_powered)(void *ctx, unsigned int *on);
    int (*poll_enabled)(void *ctx, unsigned int *enabled);
    int (*video_mode)(void *ctx, unsigned int *video);
    int (*output_line)(void *ctx, unsigned int *line);
    int (*running)(void *ctx, unsigned int *running);
    void (*delay_us)(void *ctx);
};
struct a31_rdma_guard {
    const struct a31_rdma_ops *ops;
    void *ctx;
};

/* Preserve A315F's conditional poll and short-circuit order. Unlike the
 * legacy void callback, timeout propagates to the clock switch and blocks
 * the latch. No MMIO is performed here; all reads come from the caller.
 */
static inline int a31_rdma_check(void *arg)
{
    struct a31_rdma_guard *guard = arg;
    const struct a31_rdma_ops *ops;
    unsigned int v, i;
    int ret;

    if (!guard || !(ops = guard->ops) || !ops->display_powered ||
        !ops->poll_enabled || !ops->video_mode || !ops->output_line ||
        !ops->running || !ops->delay_us)
        return -EINVAL;
    v = ~0U;
    ret = ops->display_powered(guard->ctx, &v);
    if (ret)
        return ret;
    if (v > 1U)
        return -EAGAIN;
    if (!v)
        return 0;
    v = ~0U;
    ret = ops->poll_enabled(guard->ctx, &v);
    if (ret)
        return ret;
    if (v > 1U)
        return -EAGAIN;
    if (!v)
        return 0;
    v = ~0U;
    ret = ops->video_mode(guard->ctx, &v);
    if (ret)
        return ret;
    if (v > 1U)
        return -EAGAIN;
    if (v)
        return 0;
    for (i = 0; i < A31_RDMA_POLL_LIMIT; i++) {
        ret = ops->output_line(guard->ctx, &v);
        if (ret || v)
            return ret;
        v = ~0U;
        ret = ops->running(guard->ctx, &v);
        if (ret)
            return ret;
        if (v > 1U)
            return -EAGAIN;
        if (!v)
            return 0;
        ops->delay_us(guard->ctx);
    }
    return -ETIMEDOUT;
}
#endif
