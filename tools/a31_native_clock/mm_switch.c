// SPDX-License-Identifier: GPL-2.0
/* Native MT6768 MM switch compile fixture, derived from MediaTek clock data.
 * No platform registration, clock registration, module init or default guard.
 * An actual A31 display guard and atomic regmap must be supplied before use.
 */
#include <linux/bitops.h>
#include <linux/clk-provider.h>
#include <linux/err.h>
#include <linux/module.h>
#include <linux/regmap.h>
#include <linux/spinlock.h>
#include "mm_switch.h"
#include "mm_rdma_guard.h"
#include "mm_rdma_mmio.h"

#define A31_MM_CFG 0x40
#define A31_MM_SET 0x44
#define A31_MM_CLR 0x48
#define A31_MM_UPDATE 0x004
#define A31_MM_SHIFT 16
#define A31_MM_MASK GENMASK(18, 16)
#define A31_MM_UPDATE_BIT BIT(2)

struct a31_mm_context {
    struct regmap *map;
    int (*display_guard)(void *);
    void *guard_data;
};

static int a31_mm_read(void *data, unsigned int *parent)
{
    struct a31_mm_context *ctx = data;
    unsigned int val;
    int ret = regmap_read(ctx->map, A31_MM_CFG, &val);

    if (!ret)
        *parent = (val & A31_MM_MASK) >> A31_MM_SHIFT;
    return ret;
}

static int a31_mm_clear(void *data)
{
    struct a31_mm_context *ctx = data;

    return regmap_write(ctx->map, A31_MM_CLR, A31_MM_MASK);
}

static int a31_mm_set(void *data, unsigned int parent)
{
    struct a31_mm_context *ctx = data;

    return regmap_write(ctx->map, A31_MM_SET, parent << A31_MM_SHIFT);
}

static int a31_mm_check(void *data)
{
    struct a31_mm_context *ctx = data;

    return ctx->display_guard(ctx->guard_data);
}

static int a31_mm_latch(void *data)
{
    struct a31_mm_context *ctx = data;

    return regmap_write(ctx->map, A31_MM_UPDATE, A31_MM_UPDATE_BIT);
}

static const struct a31_mm_ops mm_ops = {
    .read_parent = a31_mm_read,
    .clear_parent = a31_mm_clear,
    .set_parent = a31_mm_set,
    .check_display = a31_mm_check,
    .latch_update = a31_mm_latch,
};

/* Compile-only entry point. The eventual caller must establish that both
 * regmap and display_guard are atomic-safe, and share the TOPCKGEN lock.
 */
static int __used a31_mm_fixture_set_parent(struct a31_mm_state *state,
                                            struct regmap *map,
                                            spinlock_t *lock,
                                            int (*display_guard)(void *),
                                            void *guard_data,
                                            unsigned int parent)
{
    struct a31_mm_context ctx = { map, display_guard, guard_data };
    unsigned long flags;
    int ret;

    if (!state || IS_ERR_OR_NULL(map) || !lock || !display_guard)
        return -EINVAL;
    spin_lock_irqsave(lock, flags);
    ret = a31_mm_switch(state, &mm_ops, &ctx, parent);
    spin_unlock_irqrestore(lock, flags);
    return ret;
}
/* Compile the real guard policy with the switch, still without a device
 * binding. The caller must supply validated live display callbacks.
 */
static int __used a31_mm_fixture_guarded_set_parent(struct a31_mm_state *state,
                                                    struct regmap *map,
                                                    spinlock_t *lock,
                                                    struct a31_rdma_guard *guard,
                                                    unsigned int parent)
{
    if (!guard || !guard->ops)
        return -EINVAL;
    return a31_mm_fixture_set_parent(state, map, lock, a31_rdma_check,
                                     guard, parent);
}
/* Compile-only connection to a caller-owned RDMA0 mapping. */
static int __used a31_mm_fixture_mmio_set_parent(struct a31_mm_state *state,
                                                 struct regmap *map,
                                                 spinlock_t *lock,
                                                 struct a31_rdma_mmio *rdma,
                                                 unsigned int parent)
{
    struct a31_rdma_guard guard = { &a31_rdma_mmio_ops, rdma };

    if (!rdma)
        return -EINVAL;
    return a31_mm_fixture_guarded_set_parent(state, map, lock, &guard, parent);
}

/*
 * CCF adapter fixture. No live provider is published by this translation unit.
 * The owner must pin the display's power/mode lifetime and provide an atomic
 * snapshot under the shared top-clock lock. Never cache the mode across calls.
 */
struct a31_mm_ccf {
    struct clk_hw hw;
    struct regmap *map;
    spinlock_t *lock;
    struct a31_mm_state state;
    int (*snapshot)(void *ctx, struct a31_rdma_mmio *rdma);
    void *snapshot_data;
};

static const char * const a31_mm_parents[] = {
    "clk26m", "mmpll_ck", "syspll1_d2", "syspll_d5",
    "syspll1_d4", "univpll_d5", "univpll1_d2", "mmpll_d2",
};
static_assert(ARRAY_SIZE(a31_mm_parents) == A31_MM_PARENT_COUNT);

static struct a31_mm_ccf *a31_mm_to_ccf(struct clk_hw *hw)
{
    return container_of(hw, struct a31_mm_ccf, hw);
}

static u8 a31_mm_ccf_get_parent(struct clk_hw *hw)
{
    struct a31_mm_ccf *m = a31_mm_to_ccf(hw);
    unsigned long flags;
    unsigned int value;
    int ret;

    spin_lock_irqsave(m->lock, flags);
    ret = regmap_read(m->map, A31_MM_CFG, &value);
    spin_unlock_irqrestore(m->lock, flags);
    /* Out-of-range index, not an invented parent on read failure. */
    return ret ? A31_MM_PARENT_COUNT : (value & A31_MM_MASK) >> A31_MM_SHIFT;
}

static int a31_mm_ccf_set_parent(struct clk_hw *hw, u8 parent)
{
    struct a31_mm_ccf *m = a31_mm_to_ccf(hw);
    struct a31_rdma_mmio rdma = { .powered = ~0U, .enabled = ~0U, .video = ~0U };
    struct a31_rdma_guard guard = { &a31_rdma_mmio_ops, &rdma };
    struct a31_mm_context ctx = { m->map, a31_rdma_check, &guard };
    unsigned long flags;
    int ret;

    if (parent >= A31_MM_PARENT_COUNT)
        return -EINVAL;
    spin_lock_irqsave(m->lock, flags);
    if (m->state.faulted) {
        ret = -EIO;
        goto out;
    }
    ret = m->snapshot(m->snapshot_data, &rdma);
    if (ret)
        goto out;
    /* Validate snapshot and mapping before any shadow register is changed. */
    if (rdma.powered > 1 || rdma.enabled > 1 || rdma.video > 1) {
        ret = -EAGAIN;
        goto out;
    }
    if (rdma.powered && rdma.enabled && !rdma.video &&
        (IS_ERR_OR_NULL(rdma.rdma0) ||
         rdma.size < A31_RDMA_DBG_OUT1 + sizeof(u32))) {
        ret = -EINVAL;
        goto out;
    }
    ret = a31_mm_switch(&m->state, &mm_ops, &ctx, parent);
out:
    spin_unlock_irqrestore(m->lock, flags);
    return ret;
}

/* Donor mm_sel uses gate bit 23. Keep the active-low gate convention. */
static int a31_mm_ccf_enable(struct clk_hw *hw)
{
    struct a31_mm_ccf *m = a31_mm_to_ccf(hw);
    unsigned long flags;
    int ret;

    spin_lock_irqsave(m->lock, flags);
    ret = m->state.faulted ? -EIO :
          regmap_write(m->map, A31_MM_CLR, BIT(23));
    spin_unlock_irqrestore(m->lock, flags);
    return ret;
}

static void a31_mm_ccf_disable(struct clk_hw *hw)
{
    struct a31_mm_ccf *m = a31_mm_to_ccf(hw);
    unsigned long flags;

    spin_lock_irqsave(m->lock, flags);
    if (regmap_write(m->map, A31_MM_SET, BIT(23)))
        m->state.faulted = 1;
    spin_unlock_irqrestore(m->lock, flags);
}

static int a31_mm_ccf_is_enabled(struct clk_hw *hw)
{
    struct a31_mm_ccf *m = a31_mm_to_ccf(hw);
    unsigned long flags;
    unsigned int value;
    int ret;

    spin_lock_irqsave(m->lock, flags);
    ret = regmap_read(m->map, A31_MM_CFG, &value);
    spin_unlock_irqrestore(m->lock, flags);
    return ret ? ret : !(value & BIT(23));
}

/* Donor does not select a new parent through determine_rate. Explicit
 * parent selection goes through the guarded set_parent callback instead.
 */
static int a31_mm_ccf_determine_rate(struct clk_hw *hw, struct clk_rate_request *req)
{
    return 0;
}

static const struct clk_ops a31_mm_ccf_ops = {
    .get_parent = a31_mm_ccf_get_parent,
    .set_parent = a31_mm_ccf_set_parent,
    .enable = a31_mm_ccf_enable,
    .disable = a31_mm_ccf_disable,
    .is_enabled = a31_mm_ccf_is_enabled,
    .determine_rate = a31_mm_ccf_determine_rate,
};

/* Compile and link validation only. No call site and no OF publication.
 * Lifetime of m, regmap, lock and snapshot is owned by the future provider.
 */
static int __used a31_mm_ccf_register_fixture(struct device *dev,
                                             struct a31_mm_ccf *m)
{
    struct clk_init_data init = {
        .name = "mm_sel",
        .ops = &a31_mm_ccf_ops,
        .parent_names = a31_mm_parents,
        .num_parents = ARRAY_SIZE(a31_mm_parents),
        .flags = 0,
    };

    if (!dev || !m || IS_ERR_OR_NULL(m->map) || !m->lock || !m->snapshot)
        return -EINVAL;
    m->hw.init = &init;
    return clk_hw_register(dev, &m->hw);
}

static void __used a31_mm_ccf_unregister_fixture(struct a31_mm_ccf *m)
{
    clk_hw_unregister(&m->hw);
}

MODULE_LICENSE("GPL");
