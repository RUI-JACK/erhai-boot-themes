/* SPDX-License-Identifier: BSD-2-Clause-Patent */
/* Segue-inspired minimal monochrome layout, hit-test, and touch/key parity helpers for UniXNU picker. */
#ifndef PICKER_LOGIC_H
#define PICKER_LOGIC_H

#ifdef __UINT32_TYPE__
typedef __UINT8_TYPE__   pkr_u8;
typedef __UINT32_TYPE__  pkr_u32;
#else
typedef unsigned char    pkr_u8;
typedef unsigned int     pkr_u32;
#endif

#define PICKER_MAX_SLOTS  12U
#define PICKER_MAX_OS     4U
#define PICKER_MIN_W      1600U
#define PICKER_MIN_H      900U
#define PICKER_BAND_H     76U

enum picker_slot_kind { PICKER_SLOT_OS = 0, PICKER_SLOT_UTIL = 1, PICKER_SLOT_LANG = 2 };
enum picker_tap_act   { PICKER_TAP_NONE = 0, PICKER_TAP_SELECT = 1, PICKER_TAP_ACTIVATE = 2, PICKER_TAP_LANG = 3 };
enum picker_cfm_act   { PICKER_CFM_CANCEL = 0, PICKER_CFM_PREV = 1, PICKER_CFM_NEXT = 2, PICKER_CFM_OK = 3 };

struct picker_slot {
    pkr_u32 x, y, w, h;
    pkr_u8  kind, entry_idx;
};

struct picker_layout {
    pkr_u32            w, h, top_h, notice_y, status_y, hint_y;
    pkr_u32            count, os_count, lang_slot;
    struct picker_slot slots[PICKER_MAX_SLOTS];
};

static inline int picker_compute_layout(pkr_u32 w, pkr_u32 h, pkr_u32 entry_count,
    pkr_u32 util_mask, struct picker_layout *out)
{
    if (!out || w < PICKER_MIN_W || h < PICKER_MIN_H || w < h ||
        entry_count == 0U || entry_count >= PICKER_MAX_SLOTS)
        return 0;

    pkr_u32 os_n = 0U, ut_n = 0U;
    for (pkr_u32 i = 0U; i < entry_count; ++i)
        if ((util_mask & (1U << i)) != 0U)
            ++ut_n;
        else
            ++os_n;
    if (os_n == 0U || os_n > PICKER_MAX_OS)
        return 0;

    pkr_u32 hi_h     = (h >= 1600U);
    pkr_u32 hi_w     = (w >= 2400U);

    /* Generous invisible touch hitboxes centered on the minimalist Segue icons */
    pkr_u32 os_box_w = hi_w ? 480U : 320U;
    pkr_u32 os_box_h = hi_h ? 460U : 320U;
    pkr_u32 os_gap   = hi_w ? 200U : 100U; /* center-to-center = 680 px on 3392x2400! */
    pkr_u32 max_ow   = (w - 160U - (os_n - 1U) * os_gap) / os_n;
    if (os_box_w > max_ow)
        os_box_w = max_ow;

    pkr_u32 ut_box_w = hi_w ? 164U : 120U;
    pkr_u32 ut_box_h = hi_h ? 164U : 120U;
    pkr_u32 ut_gap   = hi_w ? 36U  : 24U;  /* center-to-center = 200 px on 3392x2400! */
    if (ut_n > 0U) {
        pkr_u32 max_uw = (w - 160U - (ut_n - 1U) * ut_gap) / ut_n;
        if (ut_box_w > max_uw)
            ut_box_w = max_uw;
    }

    pkr_u32 os_cy    = (h * 45U) / 100U;
    pkr_u32 os_y     = (os_cy > os_box_h / 2U) ? (os_cy - os_box_h / 2U) : 0U;
    pkr_u32 ut_cy    = os_cy + (hi_h ? 404U : 260U);
    pkr_u32 ut_y     = (ut_cy > ut_box_h / 2U) ? (ut_cy - ut_box_h / 2U) : 0U;

    pkr_u32 notice_y = h - (hi_h ? 110U : 60U);
    pkr_u32 hint_y   = h - (hi_h ? 190U : 112U);
    pkr_u32 status_y = h - (hi_h ? 270U : 164U);

    /* Pure icon-only layout: no visible lang slot; lang_slot sentinel = PICKER_MAX_SLOTS */
    *out = (struct picker_layout){
        .w = w, .h = h, .top_h = 0U, .notice_y = notice_y, .status_y = status_y,
        .hint_y = hint_y, .count = entry_count, .os_count = os_n, .lang_slot = PICKER_MAX_SLOTS
    };

    pkr_u32 os_total = os_n * os_box_w + (os_n - 1U) * os_gap;
    pkr_u32 os_x0    = (w - os_total) / 2U;
    pkr_u32 ut_total = (ut_n > 0U) ? (ut_n * ut_box_w + (ut_n - 1U) * ut_gap) : 0U;
    pkr_u32 ut_x0    = (w - ut_total) / 2U;
    pkr_u32 oi = 0U, ui = 0U;

    for (pkr_u32 i = 0U; i < entry_count; ++i) {
        if ((util_mask & (1U << i)) != 0U)
            out->slots[i] = (struct picker_slot){
                ut_x0 + ui++ * (ut_box_w + ut_gap), ut_y, ut_box_w, ut_box_h, PICKER_SLOT_UTIL, (pkr_u8)i
            };
        else
            out->slots[i] = (struct picker_slot){
                os_x0 + oi++ * (os_box_w + os_gap), os_y, os_box_w, os_box_h, PICKER_SLOT_OS, (pkr_u8)i
            };
    }
    return 1;
}

static inline int picker_hit_test(const struct picker_layout *l, pkr_u32 x, pkr_u32 y)
{
    if (!l)
        return -1;
    for (pkr_u32 i = 0U; i < l->count; ++i) {
        const struct picker_slot *s = &l->slots[i];
        if (x >= s->x && x < s->x + s->w && y >= s->y && y < s->y + s->h)
            return (int)i;
    }
    return -1;
}

static inline enum picker_tap_act picker_resolve_tap(pkr_u32 cur_slot, int hit_slot, pkr_u32 lang_slot)
{
    if (hit_slot < 0)
        return PICKER_TAP_NONE;
    if ((pkr_u32)hit_slot == lang_slot)
        return PICKER_TAP_LANG;
    return ((pkr_u32)hit_slot == cur_slot) ? PICKER_TAP_ACTIVATE : PICKER_TAP_SELECT;
}

static inline pkr_u32 picker_scale_coord(unsigned long long cur, unsigned long long lo,
    unsigned long long hi, pkr_u32 dim)
{
    if (dim == 0U || hi <= lo || cur <= lo)
        return 0U;
    if (cur >= hi)
        return dim - 1U;
    return (pkr_u32)(((cur - lo) * (unsigned long long)(dim - 1U)) / (hi - lo));
}

static inline enum picker_cfm_act picker_confirm_zone(pkr_u32 x, pkr_u32 width, int has_choices)
{
    if (width < 3U)
        return PICKER_CFM_CANCEL;
    pkr_u32 left = width / 3U;
    pkr_u32 right = (width * 2U) / 3U;
    if (x >= left && x < right)
        return PICKER_CFM_OK;
    if (!has_choices)
        return PICKER_CFM_CANCEL;
    return (x < left) ? PICKER_CFM_PREV : PICKER_CFM_NEXT;
}

#endif /* PICKER_LOGIC_H */
