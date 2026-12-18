/* SPDX-License-Identifier: GPL-2.0 */
#ifndef A31_MM_RDMA_MMIO_H
#define A31_MM_RDMA_MMIO_H
#include <linux/delay.h>
#include <linux/err.h>
#include <linux/io.h>
#include "mm_rdma_guard.h"

/* Relative RDMA0 offsets from pinned A315F ddp_reg_dma.h. */
#define A31_RDMA_OUT_LINE 0x0fc
#define A31_RDMA_DBG_OUT1 0x10c

/* Caller owns the mapping and must guarantee an authoritative, stable
 * power/mode snapshot and RDMA lifetime throughout the atomic switch.
 * No default state, physical mapping, or power transition is provided.
 */
struct a31_rdma_mmio {
    void __iomem *rdma0;
    size_t size;
    unsigned int powered, enabled, video;
};

static int a31_rdma_mmio_powered(void *arg, unsigned int *value)
{
    *value = ((struct a31_rdma_mmio *)arg)->powered;
    return 0;
}

static int a31_rdma_mmio_enabled(void *arg, unsigned int *value)
{
    *value = ((struct a31_rdma_mmio *)arg)->enabled;
    return 0;
}

static int a31_rdma_mmio_video(void *arg, unsigned int *value)
{
    *value = ((struct a31_rdma_mmio *)arg)->video;
    return 0;
}

static int a31_rdma_mmio_read(struct a31_rdma_mmio *ctx, size_t offset,
                              unsigned int *value)
{
    if (IS_ERR_OR_NULL(ctx->rdma0) || ctx->size < offset + sizeof(u32))
        return -EINVAL;
    *value = readl(ctx->rdma0 + offset);
    return 0;
}

static int a31_rdma_mmio_line(void *arg, unsigned int *value)
{
    return a31_rdma_mmio_read(arg, A31_RDMA_OUT_LINE, value);
}

static int a31_rdma_mmio_running(void *arg, unsigned int *value)
{
    int ret = a31_rdma_mmio_read(arg, A31_RDMA_DBG_OUT1, value);

    if (!ret)
        *value &= 1U;
    return ret;
}

static void a31_rdma_mmio_delay(void *arg)
{
    udelay(1);
}

static const struct a31_rdma_ops a31_rdma_mmio_ops = {
    .display_powered = a31_rdma_mmio_powered,
    .poll_enabled = a31_rdma_mmio_enabled,
    .video_mode = a31_rdma_mmio_video,
    .output_line = a31_rdma_mmio_line,
    .running = a31_rdma_mmio_running,
    .delay_us = a31_rdma_mmio_delay,
};
#endif
