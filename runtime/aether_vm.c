/*
 * Zero-dependency ISO C99 AETH-v11 verifier and virtual machine.
 * Implements AETH v11 primitive + record profile (opcodes 1..44),
 * full typed dataflow verification before execution, and CLI subcommands:
 *   verify <artifact.aeth>
 *   run    <artifact.aeth>
 *   call   <artifact.aeth> <weave_name> <input_file>
 *   forge  <compiler.aeth> <source_file> <output.aeth> [--modules|--bundle]
 */
#if defined(_WIN32) && !defined(_CRT_SECURE_NO_WARNINGS)
#define _CRT_SECURE_NO_WARNINGS 1
#endif

#include <errno.h>
#include <limits.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif

enum {
    TY_TEXT = 1,
    TY_WHOLE = 2,
    TY_TRUTH = 3,
    TY_BYTES = 4,
    TY_RECORD_MARKER = 5,
    RECORD_BASE = 256,
    MOD_OWN = 1,
    MOD_BORROW = 2
};

enum {
    OP_PUSH_TEXT = 1,
    OP_PUSH_WHOLE = 2,
    OP_PUSH_TRUTH = 3,
    OP_STORE = 4,
    OP_LOAD = 5,
    OP_MOVE = 6,
    OP_REVISE = 7,
    OP_SPEAK = 8,
    OP_YIELD = 9,
    OP_SUM = 10,
    OP_DIFFERENCE = 11,
    OP_PRODUCT = 12,
    OP_LESS = 13,
    OP_SAME = 14,
    OP_NOT = 15,
    OP_JOIN = 16,
    OP_MEASURE = 17,
    OP_GLYPH = 18,
    OP_CUT = 19,
    OP_RENDER = 20,
    OP_CALL = 21,
    OP_JUMP_IF_DIM = 22,
    OP_JUMP = 23,
    OP_PUSH_BYTES = 24,
    OP_QUOTIENT = 25,
    OP_REMAINDER = 26,
    OP_FUSE = 27,
    OP_APPEND = 28,
    OP_EXTENT = 29,
    OP_OCTET = 30,
    OP_SLICE = 31,
    OP_ENCODE = 32,
    OP_DECODE = 33,
    OP_SEEK = 34,
    OP_NUMBER = 35,
    OP_PACK16 = 36,
    OP_PACK32 = 37,
    OP_UNPACK16 = 38,
    OP_UNPACK32 = 39,
    OP_POKE = 40,
    OP_POKE32 = 41,
    OP_PACK64 = 42,
    OP_MAKE_RECORD = 43,
    OP_READ_FIELD = 44
};

#define MAX_ARTIFACT 1000000u
#define MAX_FUNCTIONS 256u
#define MAX_INSTRUCTIONS 100000u
#define MAX_RECORDS 256u
#define MAX_RECORD_FIELDS 64u
#define MAX_STACK 256u
#define MAX_SLOTS 1024u
#define SLOT_WORDS (MAX_SLOTS / 64u)
#define MAX_RETAINED_CELLS 1000000u
#define MAX_FRAMES 64u
#define MAX_DIAGNOSTICS 65536u
#define MAX_FUEL 250000000ULL
#define MAX_WORK (256ULL * 1024ULL * 1024ULL * 1024ULL)
#define MAX_LIVE (32ULL * 1024ULL * 1024ULL)

typedef struct {
    char *name;
    uint8_t field_count;
    uint8_t fields[MAX_RECORD_FIELDS];
} RecordSchema;

typedef struct {
    uint8_t op;
    uint32_t pc;
    uint32_t target_ins;
    uint32_t raw_target_pc;
    uint32_t data_off;
    uint32_t data_len;
    int64_t imm_i64;
    uint16_t slot;
    uint16_t schema;
    uint8_t arg8;
} Instr;

typedef struct {
    char *name;
    uint8_t param_count;
    uint16_t *param_types;
    uint8_t *param_modes;
    uint16_t result_type;
    uint16_t slots;
    uint16_t *local_types;
    uint8_t *local_mut;
    uint32_t code_off;
    uint32_t code_len;
    uint32_t ins_count;
    Instr *ins;
} Weave;

typedef struct {
    uint8_t *raw;
    uint32_t raw_len;
    uint32_t record_count;
    RecordSchema *records;
    uint32_t weave_count;
    Weave *weaves;
    uint32_t main_idx;
} Program;

static void fail_msg(const char *msg) {
    fprintf(stderr, "AETH C99 VM error: %s\n", msg);
}

static uint16_t read_u16(const uint8_t *p) {
    return (uint16_t)p[0] | ((uint16_t)p[1] << 8);
}

static uint32_t read_u32(const uint8_t *p) {
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

static int64_t read_i64(const uint8_t *p) {
    uint64_t v = 0;
    for (int i = 0; i < 8; i++) {
        v |= ((uint64_t)p[i]) << (8 * i);
    }
    return (int64_t)v;
}

static int valid_ident(const uint8_t *s, size_t n) {
    if (n == 0) {
        return 0;
    }
    if (!((s[0] >= 'a' && s[0] <= 'z') || s[0] == '_')) {
        return 0;
    }
    for (size_t i = 1; i < n; i++) {
        uint8_t c = s[i];
        if (!((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_')) {
            return 0;
        }
    }
    return 1;
}

static int validate_utf8(const uint8_t *s, size_t n, uint8_t *out_ascii, uint32_t *out_cp_len) {
    uint8_t ascii = 1;
    uint32_t cps = 0;
    size_t i = 0;
    while (i < n) {
        uint8_t b0 = s[i];
        if (b0 < 0x80u) {
            i++;
            cps++;
            continue;
        }
        ascii = 0;
        if ((b0 & 0xE0u) == 0xC0u) {
            if (i + 1 >= n) return 0;
            uint8_t b1 = s[i + 1];
            if ((b1 & 0xC0u) != 0x80u) return 0;
            uint32_t cp = ((uint32_t)(b0 & 0x1Fu) << 6) | (uint32_t)(b1 & 0x3Fu);
            if (cp < 0x80u) return 0;
            i += 2;
        } else if ((b0 & 0xF0u) == 0xE0u) {
            if (i + 2 >= n) return 0;
            uint8_t b1 = s[i + 1], b2 = s[i + 2];
            if ((b1 & 0xC0u) != 0x80u || (b2 & 0xC0u) != 0x80u) return 0;
            uint32_t cp = ((uint32_t)(b0 & 0x0Fu) << 12) | ((uint32_t)(b1 & 0x3Fu) << 6) | (uint32_t)(b2 & 0x3Fu);
            if (cp < 0x800u || (cp >= 0xD800u && cp <= 0xDFFFu)) return 0;
            i += 3;
        } else if ((b0 & 0xF8u) == 0xF0u) {
            if (i + 3 >= n) return 0;
            uint8_t b1 = s[i + 1], b2 = s[i + 2], b3 = s[i + 3];
            if ((b1 & 0xC0u) != 0x80u || (b2 & 0xC0u) != 0x80u || (b3 & 0xC0u) != 0x80u) return 0;
            uint32_t cp = ((uint32_t)(b0 & 0x07u) << 18) | ((uint32_t)(b1 & 0x3Fu) << 12) |
                          ((uint32_t)(b2 & 0x3Fu) << 6) | (uint32_t)(b3 & 0x3Fu);
            if (cp < 0x10000u || cp > 0x10FFFFu) return 0;
            i += 4;
        } else {
            return 0;
        }
        cps++;
    }
    if (out_ascii) *out_ascii = ascii;
    if (out_cp_len) *out_cp_len = cps;
    return 1;
}

static void program_free(Program *p) {
    if (!p) return;
    if (p->records) {
        for (uint32_t i = 0; i < p->record_count; i++) {
            free(p->records[i].name);
        }
        free(p->records);
    }
    if (p->weaves) {
        for (uint32_t i = 0; i < p->weave_count; i++) {
            free(p->weaves[i].name);
            free(p->weaves[i].param_types);
            free(p->weaves[i].param_modes);
            free(p->weaves[i].local_types);
            free(p->weaves[i].local_mut);
            free(p->weaves[i].ins);
        }
        free(p->weaves);
    }
    free(p->raw);
    memset(p, 0, sizeof(*p));
}

typedef struct {
    const uint8_t *buf;
    uint32_t len;
    uint32_t pos;
} Reader;

static int rd_u8(Reader *r, uint8_t *out) {
    if (r->pos + 1 > r->len) return 0;
    *out = r->buf[r->pos++];
    return 1;
}

static int rd_u16(Reader *r, uint16_t *out) {
    if (r->pos + 2 > r->len) return 0;
    *out = read_u16(r->buf + r->pos);
    r->pos += 2;
    return 1;
}

static int rd_u32(Reader *r, uint32_t *out) {
    if (r->pos + 4 > r->len) return 0;
    *out = read_u32(r->buf + r->pos);
    r->pos += 4;
    return 1;
}

static int rd_type(Reader *r, uint32_t record_count, uint16_t *out) {
    uint8_t t = 0;
    if (!rd_u8(r, &t)) return 0;
    if (t >= TY_TEXT && t <= TY_BYTES) {
        *out = t;
        return 1;
    }
    if (t == TY_RECORD_MARKER && record_count > 0) {
        uint16_t idx = 0;
        if (!rd_u16(r, &idx) || idx >= record_count) return 0;
        *out = (uint16_t)(RECORD_BASE + idx);
        return 1;
    }
    return 0;
}

static int decode_weave_code(Program *p, Weave *w, uint32_t *remaining_budget) {
    uint32_t cap = 64u;
    uint32_t cnt = 0u;
    Instr *ins = (Instr *)calloc(cap, sizeof(Instr));
    uint32_t *pc_map = (uint32_t *)malloc((size_t)(w->code_len + 1u) * sizeof(uint32_t));
    if (!ins || !pc_map) {
        free(ins);
        free(pc_map);
        fail_msg("out of memory decoding instructions");
        return 0;
    }
    for (uint32_t i = 0; i <= w->code_len; i++) {
        pc_map[i] = UINT32_MAX;
    }
    Reader cr = {p->raw + w->code_off, w->code_len, 0};
    while (cr.pos < cr.len) {
        if (*remaining_budget == 0) {
            free(ins);
            free(pc_map);
            fail_msg("artifact exceeds instruction limit");
            return 0;
        }
        (*remaining_budget)--;
        if (cnt == cap) {
            if (cap >= MAX_INSTRUCTIONS) {
                free(ins);
                free(pc_map);
                fail_msg("instruction capacity overflow");
                return 0;
            }
            cap *= 2u;
            Instr *nb = (Instr *)realloc(ins, (size_t)cap * sizeof(Instr));
            if (!nb) {
                free(ins);
                free(pc_map);
                fail_msg("out of memory growing instructions");
                return 0;
            }
            ins = nb;
        }
        Instr cur;
        memset(&cur, 0, sizeof(cur));
        cur.pc = cr.pos;
        pc_map[cur.pc] = cnt;
        if (!rd_u8(&cr, &cur.op)) {
            free(ins);
            free(pc_map);
            return 0;
        }
        if (cur.op == OP_MAKE_RECORD || cur.op == OP_READ_FIELD) {
            if (p->record_count == 0) {
                free(ins);
                free(pc_map);
                fail_msg("record opcode outside record profile");
                return 0;
            }
        } else if (cur.op < 1 || cur.op > OP_PACK64) {
            free(ins);
            free(pc_map);
            fail_msg("unsupported primitive opcode");
            return 0;
        }
        switch (cur.op) {
        case OP_PUSH_TEXT:
        case OP_PUSH_BYTES: {
            uint32_t blen = 0;
            if (!rd_u32(&cr, &blen) || cr.pos + blen > cr.len) {
                free(ins);
                free(pc_map);
                fail_msg("truncated literal payload");
                return 0;
            }
            if (cur.op == OP_PUSH_TEXT && !validate_utf8(cr.buf + cr.pos, blen, NULL, NULL)) {
                free(ins);
                free(pc_map);
                fail_msg("invalid UTF-8 Text constant");
                return 0;
            }
            cur.data_off = w->code_off + cr.pos;
            cur.data_len = blen;
            cr.pos += blen;
            break;
        }
        case OP_PUSH_WHOLE:
            if (cr.pos + 8u > cr.len) {
                free(ins);
                free(pc_map);
                fail_msg("truncated Whole constant");
                return 0;
            }
            cur.imm_i64 = read_i64(cr.buf + cr.pos);
            cr.pos += 8u;
            break;
        case OP_PUSH_TRUTH:
            if (!rd_u8(&cr, &cur.arg8) || (cur.arg8 != 0 && cur.arg8 != 1)) {
                free(ins);
                free(pc_map);
                fail_msg("invalid Truth constant");
                return 0;
            }
            break;
        case OP_STORE:
        case OP_LOAD:
        case OP_MOVE:
        case OP_REVISE:
            if (!rd_u16(&cr, &cur.slot) || cur.slot >= w->slots) {
                free(ins);
                free(pc_map);
                fail_msg("local index outside weave");
                return 0;
            }
            break;
        case OP_CALL:
            if (!rd_u16(&cr, &cur.slot) || !rd_u8(&cr, &cur.arg8)) {
                free(ins);
                free(pc_map);
                fail_msg("truncated call instruction");
                return 0;
            }
            break;
        case OP_MAKE_RECORD:
            if (!rd_u16(&cr, &cur.schema) || cur.schema >= p->record_count) {
                free(ins);
                free(pc_map);
                fail_msg("unknown record schema in make_record");
                return 0;
            }
            break;
        case OP_READ_FIELD:
            if (!rd_u16(&cr, &cur.schema) || cur.schema >= p->record_count || !rd_u8(&cr, &cur.arg8) ||
                cur.arg8 >= p->records[cur.schema].field_count) {
                free(ins);
                free(pc_map);
                fail_msg("unknown schema or field in read_field");
                return 0;
            }
            break;
        case OP_JUMP_IF_DIM:
        case OP_JUMP:
            if (!rd_u32(&cr, &cur.raw_target_pc)) {
                free(ins);
                free(pc_map);
                fail_msg("truncated branch target");
                return 0;
            }
            break;
        default:
            break;
        }
        ins[cnt++] = cur;
    }
    if (cnt == 0) {
        free(ins);
        free(pc_map);
        fail_msg("empty guest code");
        return 0;
    }
    for (uint32_t i = 0; i < cnt; i++) {
        if (ins[i].op == OP_JUMP || ins[i].op == OP_JUMP_IF_DIM) {
            uint32_t tpc = ins[i].raw_target_pc;
            if (tpc >= w->code_len || pc_map[tpc] == UINT32_MAX) {
                free(ins);
                free(pc_map);
                fail_msg("branch target is not an instruction boundary");
                return 0;
            }
            ins[i].target_ins = pc_map[tpc];
        }
    }
    free(pc_map);
    w->ins_count = cnt;
    w->ins = ins;
    return 1;
}

typedef struct {
    uint8_t seen;
    uint16_t stack_len;
    uint32_t stack_off;
    uint64_t alloc[SLOT_WORDS];
    uint64_t live[SLOT_WORDS];
} VerState;

static void bitset_set(uint64_t *bs, uint16_t idx) {
    bs[idx >> 6] |= (1ULL << (idx & 63u));
}

static void bitset_clr(uint64_t *bs, uint16_t idx) {
    bs[idx >> 6] &= ~(1ULL << (idx & 63u));
}

static int bitset_get(const uint64_t *bs, uint16_t idx) {
    return (bs[idx >> 6] & (1ULL << (idx & 63u))) != 0;
}

static int ver_transfer(uint16_t *stk, uint16_t *slen, const uint16_t *ins, size_t n_in, const uint16_t *outs,
                        size_t n_out) {
    if (*slen < n_in) return 0;
    size_t base = *slen - n_in;
    for (size_t i = 0; i < n_in; i++) {
        if (stk[base + i] != ins[i]) return 0;
    }
    if (base + n_out > MAX_STACK) return 0;
    for (size_t i = 0; i < n_out; i++) {
        stk[base + i] = outs[i];
    }
    *slen = (uint16_t)(base + n_out);
    return 1;
}

static int verify_weave(const Program *p, const Weave *w) {
    if (w->slots > MAX_SLOTS) {
        fail_msg("local count exceeds verifier limit");
        return 0;
    }
    VerState *states = (VerState *)calloc(w->ins_count, sizeof(VerState));
    uint32_t *queue = (uint32_t *)malloc((size_t)w->ins_count * sizeof(uint32_t));
    uint16_t *pool = (uint16_t *)malloc((size_t)MAX_RETAINED_CELLS * sizeof(uint16_t));
    if (!states || !queue || !pool) {
        free(states);
        free(queue);
        free(pool);
        fail_msg("out of memory in verifier");
        return 0;
    }
    uint32_t pool_used = 0;
    uint32_t qh = 0, qt = 0;
    uint32_t reached_cnt = 1;
    int yielded = 0;

    states[0].seen = 1;
    states[0].stack_len = 0;
    states[0].stack_off = 0;
    for (uint16_t i = 0; i < w->param_count; i++) {
        bitset_set(states[0].alloc, i);
        bitset_set(states[0].live, i);
    }
    queue[qt++] = 0;

    while (qh < qt) {
        uint32_t idx = queue[qh++];
        const Instr *cur = &w->ins[idx];
        uint16_t stk[MAX_STACK];
        uint16_t slen = states[idx].stack_len;
        if (slen > 0) {
            memcpy(stk, pool + states[idx].stack_off, (size_t)slen * sizeof(uint16_t));
        }
        uint64_t alloc[SLOT_WORDS];
        uint64_t live[SLOT_WORDS];
        memcpy(alloc, states[idx].alloc, sizeof(alloc));
        memcpy(live, states[idx].live, sizeof(live));

        uint32_t succ[2];
        uint32_t n_succ = 1;
        succ[0] = idx + 1u;

        int ok = 1;
        switch (cur->op) {
        case OP_PUSH_TEXT: {
            uint16_t o = TY_TEXT;
            ok = ver_transfer(stk, &slen, NULL, 0, &o, 1);
            break;
        }
        case OP_PUSH_WHOLE: {
            uint16_t o = TY_WHOLE;
            ok = ver_transfer(stk, &slen, NULL, 0, &o, 1);
            break;
        }
        case OP_PUSH_TRUTH: {
            uint16_t o = TY_TRUTH;
            ok = ver_transfer(stk, &slen, NULL, 0, &o, 1);
            break;
        }
        case OP_PUSH_BYTES: {
            uint16_t o = TY_BYTES;
            ok = ver_transfer(stk, &slen, NULL, 0, &o, 1);
            break;
        }
        case OP_SPEAK: {
            uint16_t i = TY_TEXT;
            ok = ver_transfer(stk, &slen, &i, 1, NULL, 0);
            break;
        }
        case OP_SUM:
        case OP_DIFFERENCE:
        case OP_PRODUCT:
        case OP_QUOTIENT:
        case OP_REMAINDER: {
            uint16_t i[2] = {TY_WHOLE, TY_WHOLE};
            uint16_t o = TY_WHOLE;
            ok = ver_transfer(stk, &slen, i, 2, &o, 1);
            break;
        }
        case OP_LESS: {
            uint16_t i[2] = {TY_WHOLE, TY_WHOLE};
            uint16_t o = TY_TRUTH;
            ok = ver_transfer(stk, &slen, i, 2, &o, 1);
            break;
        }
        case OP_NOT: {
            uint16_t i = TY_TRUTH, o = TY_TRUTH;
            ok = ver_transfer(stk, &slen, &i, 1, &o, 1);
            break;
        }
        case OP_JOIN: {
            uint16_t i[2] = {TY_TEXT, TY_TEXT};
            uint16_t o = TY_TEXT;
            ok = ver_transfer(stk, &slen, i, 2, &o, 1);
            break;
        }
        case OP_MEASURE:
        case OP_NUMBER: {
            uint16_t i = TY_TEXT, o = TY_WHOLE;
            ok = ver_transfer(stk, &slen, &i, 1, &o, 1);
            break;
        }
        case OP_GLYPH: {
            uint16_t i[2] = {TY_TEXT, TY_WHOLE};
            uint16_t o = TY_WHOLE;
            ok = ver_transfer(stk, &slen, i, 2, &o, 1);
            break;
        }
        case OP_CUT: {
            uint16_t i[3] = {TY_TEXT, TY_WHOLE, TY_WHOLE};
            uint16_t o = TY_TEXT;
            ok = ver_transfer(stk, &slen, i, 3, &o, 1);
            break;
        }
        case OP_SEEK: {
            uint16_t i[3] = {TY_TEXT, TY_TEXT, TY_WHOLE};
            uint16_t o = TY_WHOLE;
            ok = ver_transfer(stk, &slen, i, 3, &o, 1);
            break;
        }
        case OP_FUSE: {
            uint16_t i[2] = {TY_BYTES, TY_BYTES};
            uint16_t o = TY_BYTES;
            ok = ver_transfer(stk, &slen, i, 2, &o, 1);
            break;
        }
        case OP_APPEND: {
            uint16_t i[2] = {TY_BYTES, TY_WHOLE};
            uint16_t o = TY_BYTES;
            ok = ver_transfer(stk, &slen, i, 2, &o, 1);
            break;
        }
        case OP_EXTENT: {
            uint16_t i = TY_BYTES, o = TY_WHOLE;
            ok = ver_transfer(stk, &slen, &i, 1, &o, 1);
            break;
        }
        case OP_OCTET:
        case OP_UNPACK16:
        case OP_UNPACK32: {
            uint16_t i[2] = {TY_BYTES, TY_WHOLE};
            uint16_t o = TY_WHOLE;
            ok = ver_transfer(stk, &slen, i, 2, &o, 1);
            break;
        }
        case OP_SLICE: {
            uint16_t i[3] = {TY_BYTES, TY_WHOLE, TY_WHOLE};
            uint16_t o = TY_BYTES;
            ok = ver_transfer(stk, &slen, i, 3, &o, 1);
            break;
        }
        case OP_ENCODE: {
            uint16_t i = TY_TEXT, o = TY_BYTES;
            ok = ver_transfer(stk, &slen, &i, 1, &o, 1);
            break;
        }
        case OP_DECODE: {
            uint16_t i = TY_BYTES, o = TY_TEXT;
            ok = ver_transfer(stk, &slen, &i, 1, &o, 1);
            break;
        }
        case OP_PACK16:
        case OP_PACK32:
        case OP_PACK64: {
            uint16_t i = TY_WHOLE, o = TY_BYTES;
            ok = ver_transfer(stk, &slen, &i, 1, &o, 1);
            break;
        }
        case OP_POKE:
        case OP_POKE32: {
            uint16_t i[3] = {TY_BYTES, TY_WHOLE, TY_WHOLE};
            uint16_t o = TY_BYTES;
            ok = ver_transfer(stk, &slen, i, 3, &o, 1);
            break;
        }
        case OP_STORE:
            if (bitset_get(alloc, cur->slot)) {
                ok = 0;
            } else {
                uint16_t lt = w->local_types[cur->slot];
                ok = ver_transfer(stk, &slen, &lt, 1, NULL, 0);
                bitset_set(alloc, cur->slot);
                bitset_set(live, cur->slot);
            }
            break;
        case OP_LOAD:
        case OP_MOVE:
            if (!bitset_get(live, cur->slot)) {
                ok = 0;
            } else {
                uint16_t lt = w->local_types[cur->slot];
                ok = ver_transfer(stk, &slen, NULL, 0, &lt, 1);
                if (cur->op == OP_MOVE) bitset_clr(live, cur->slot);
            }
            break;
        case OP_REVISE:
            if (!bitset_get(live, cur->slot) || !w->local_mut[cur->slot]) {
                ok = 0;
            } else {
                uint16_t lt = w->local_types[cur->slot];
                ok = ver_transfer(stk, &slen, &lt, 1, NULL, 0);
            }
            break;
        case OP_YIELD:
            if (slen != 1 || stk[0] != w->result_type) {
                ok = 0;
            } else {
                yielded = 1;
                n_succ = 0;
            }
            break;
        case OP_SAME:
            if (slen < 2 || stk[slen - 1] != stk[slen - 2] || stk[slen - 1] < TY_TEXT || stk[slen - 1] > TY_BYTES) {
                ok = 0;
            } else {
                stk[slen - 2] = TY_TRUTH;
                slen--;
            }
            break;
        case OP_RENDER:
            if (slen < 1 || stk[slen - 1] < TY_TEXT || stk[slen - 1] > TY_TRUTH) {
                ok = 0;
            } else {
                stk[slen - 1] = TY_TEXT;
            }
            break;
        case OP_MAKE_RECORD: {
            const RecordSchema *rs = &p->records[cur->schema];
            uint16_t fin[MAX_RECORD_FIELDS];
            for (uint8_t f = 0; f < rs->field_count; f++) fin[f] = rs->fields[f];
            uint16_t rout = (uint16_t)(RECORD_BASE + cur->schema);
            ok = ver_transfer(stk, &slen, fin, rs->field_count, &rout, 1);
            break;
        }
        case OP_READ_FIELD: {
            const RecordSchema *rs = &p->records[cur->schema];
            uint16_t rin = (uint16_t)(RECORD_BASE + cur->schema);
            uint16_t fout = rs->fields[cur->arg8];
            ok = ver_transfer(stk, &slen, &rin, 1, &fout, 1);
            break;
        }
        case OP_CALL: {
            const Weave *callee = &p->weaves[cur->slot];
            ok = ver_transfer(stk, &slen, callee->param_types, callee->param_count, &callee->result_type, 1);
            break;
        }
        case OP_JUMP_IF_DIM: {
            uint16_t i = TY_TRUTH;
            ok = ver_transfer(stk, &slen, &i, 1, NULL, 0);
            n_succ = 2;
            succ[1] = cur->target_ins;
            break;
        }
        case OP_JUMP:
            succ[0] = cur->target_ins;
            break;
        default:
            ok = 0;
            break;
        }

        if (!ok) {
            free(states);
            free(queue);
            free(pool);
            fail_msg("typed dataflow verification failed");
            return 0;
        }
        for (uint32_t s = 0; s < n_succ; s++) {
            uint32_t t = succ[s];
            if (t >= w->ins_count) {
                free(states);
                free(queue);
                free(pool);
                fail_msg("control flow falls off weave before yield");
                return 0;
            }
            if (!states[t].seen) {
                if (pool_used + slen > MAX_RETAINED_CELLS) {
                    free(states);
                    free(queue);
                    free(pool);
                    fail_msg("retained operand state exceeds verifier limit");
                    return 0;
                }
                states[t].seen = 1;
                states[t].stack_len = slen;
                states[t].stack_off = pool_used;
                if (slen > 0) memcpy(pool + pool_used, stk, (size_t)slen * sizeof(uint16_t));
                pool_used += slen;
                memcpy(states[t].alloc, alloc, sizeof(alloc));
                memcpy(states[t].live, live, sizeof(live));
                queue[qt++] = t;
                reached_cnt++;
            } else {
                int eq = (states[t].stack_len == slen);
                if (eq && slen > 0) {
                    eq = (memcmp(pool + states[t].stack_off, stk, (size_t)slen * sizeof(uint16_t)) == 0);
                }
                if (eq) {
                    eq = (memcmp(states[t].alloc, alloc, sizeof(alloc)) == 0 &&
                          memcmp(states[t].live, live, sizeof(live)) == 0);
                }
                if (!eq) {
                    free(states);
                    free(queue);
                    free(pool);
                    fail_msg("conflicting stack or local state at join");
                    return 0;
                }
            }
        }
    }
    free(states);
    free(queue);
    free(pool);
    if (!yielded || reached_cnt != w->ins_count) {
        fail_msg("no reachable yield or unreachable instructions");
        return 0;
    }
    return 1;
}

static int load_and_verify(const uint8_t *data, size_t data_len, Program *out) {
    memset(out, 0, sizeof(*out));
    if (data_len > MAX_ARTIFACT) {
        fail_msg("artifact exceeds stage-0 limit");
        return 0;
    }
    if (data_len < 15 || memcmp(data, "AETH\x0b", 5) != 0) {
        fail_msg("only AETH v11 is supported");
        return 0;
    }
    out->raw = (uint8_t *)malloc(data_len);
    if (!out->raw) return 0;
    memcpy(out->raw, data, data_len);
    out->raw_len = (uint32_t)data_len;

    Reader r = {out->raw, out->raw_len, 5};
    uint32_t arena_bytes = 0;
    uint16_t rec_cnt = 0, shp_cnt = 0, w_cnt = 0;
    if (!rd_u32(&r, &arena_bytes) || arena_bytes != 0) {
        program_free(out);
        fail_msg("arena table must be empty");
        return 0;
    }
    if (!rd_u16(&r, &rec_cnt) || rec_cnt > MAX_RECORDS) {
        program_free(out);
        fail_msg("record count outside limits");
        return 0;
    }
    out->record_count = rec_cnt;
    if (rec_cnt > 0) {
        out->records = (RecordSchema *)calloc(rec_cnt, sizeof(RecordSchema));
        if (!out->records) {
            program_free(out);
            return 0;
        }
        for (uint16_t i = 0; i < rec_cnt; i++) {
            uint8_t rlen = 0, fcnt = 0;
            if (!rd_u8(&r, &rlen) || r.pos + rlen > r.len || !valid_ident(r.buf + r.pos, rlen)) {
                program_free(out);
                fail_msg("invalid record name");
                return 0;
            }
            out->records[i].name = (char *)malloc((size_t)rlen + 1u);
            if (!out->records[i].name) {
                program_free(out);
                return 0;
            }
            memcpy(out->records[i].name, r.buf + r.pos, rlen);
            out->records[i].name[rlen] = '\0';
            r.pos += rlen;
            for (uint16_t prev = 0; prev < i; prev++) {
                if (strcmp(out->records[prev].name, out->records[i].name) == 0) {
                    program_free(out);
                    fail_msg("duplicate record name");
                    return 0;
                }
            }
            if (!rd_u8(&r, &fcnt) || fcnt < 1 || fcnt > MAX_RECORD_FIELDS) {
                program_free(out);
                fail_msg("record field count outside limits");
                return 0;
            }
            out->records[i].field_count = fcnt;
            char fnames[MAX_RECORD_FIELDS][256];
            for (uint8_t f = 0; f < fcnt; f++) {
                uint8_t flen = 0, ft = 0;
                if (!rd_u8(&r, &flen) || r.pos + flen > r.len || !valid_ident(r.buf + r.pos, flen)) {
                    program_free(out);
                    fail_msg("invalid record field name");
                    return 0;
                }
                memcpy(fnames[f], r.buf + r.pos, flen);
                fnames[f][flen] = '\0';
                r.pos += flen;
                for (uint8_t pf = 0; pf < f; pf++) {
                    if (strcmp(fnames[pf], fnames[f]) == 0) {
                        program_free(out);
                        fail_msg("duplicate record field name");
                        return 0;
                    }
                }
                if (!rd_u8(&r, &ft) || ft < TY_TEXT || ft > TY_BYTES) {
                    program_free(out);
                    fail_msg("invalid record field type");
                    return 0;
                }
                out->records[i].fields[f] = ft;
            }
        }
    }
    if (!rd_u16(&r, &shp_cnt) || shp_cnt != 0) {
        program_free(out);
        fail_msg("shape table must be empty");
        return 0;
    }
    if (!rd_u16(&r, &w_cnt) || w_cnt < 1 || w_cnt > MAX_FUNCTIONS) {
        program_free(out);
        fail_msg("weave count outside limits");
        return 0;
    }
    out->weave_count = w_cnt;
    out->weaves = (Weave *)calloc(w_cnt, sizeof(Weave));
    if (!out->weaves) {
        program_free(out);
        return 0;
    }
    out->main_idx = UINT32_MAX;
    uint32_t budget = MAX_INSTRUCTIONS;
    for (uint16_t wi = 0; wi < w_cnt; wi++) {
        Weave *w = &out->weaves[wi];
        uint8_t wlen = 0, pc = 0, eff = 0, knd = 0;
        if (!rd_u8(&r, &wlen) || r.pos + wlen > r.len || !valid_ident(r.buf + r.pos, wlen)) {
            program_free(out);
            fail_msg("invalid weave name");
            return 0;
        }
        w->name = (char *)malloc((size_t)wlen + 1u);
        if (!w->name) {
            program_free(out);
            return 0;
        }
        memcpy(w->name, r.buf + r.pos, wlen);
        w->name[wlen] = '\0';
        r.pos += wlen;
        for (uint16_t pw = 0; pw < wi; pw++) {
            if (strcmp(out->weaves[pw].name, w->name) == 0) {
                program_free(out);
                fail_msg("duplicate weave name");
                return 0;
            }
        }
        if (strcmp(w->name, "main") == 0) out->main_idx = wi;
        if (!rd_u8(&r, &pc)) {
            program_free(out);
            return 0;
        }
        w->param_count = pc;
        if (pc > 0) {
            w->param_types = (uint16_t *)malloc((size_t)pc * sizeof(uint16_t));
            w->param_modes = (uint8_t *)malloc((size_t)pc * sizeof(uint8_t));
            if (!w->param_types || !w->param_modes) {
                program_free(out);
                return 0;
            }
            for (uint8_t pi = 0; pi < pc; pi++) {
                if (!rd_type(&r, rec_cnt, &w->param_types[pi]) ||
                    !rd_u8(&r, &w->param_modes[pi]) ||
                    (w->param_modes[pi] != MOD_OWN && w->param_modes[pi] != MOD_BORROW)) {
                    program_free(out);
                    fail_msg("invalid parameter signature");
                    return 0;
                }
            }
        }
        if (!rd_type(&r, rec_cnt, &w->result_type) || !rd_u8(&r, &eff) || !rd_u8(&r, &knd) ||
            eff != 0 || knd != 0) {
            program_free(out);
            fail_msg("only total guest weaves are supported");
            return 0;
        }
        if (!rd_u16(&r, &w->slots) || w->slots < pc || w->slots > MAX_SLOTS) {
            program_free(out);
            fail_msg("invalid local slot count");
            return 0;
        }
        if (w->slots > 0) {
            w->local_types = (uint16_t *)malloc((size_t)w->slots * sizeof(uint16_t));
            w->local_mut = (uint8_t *)malloc((size_t)w->slots * sizeof(uint8_t));
            if (!w->local_types || !w->local_mut) {
                program_free(out);
                return 0;
            }
            for (uint16_t li = 0; li < w->slots; li++) {
                if (!rd_type(&r, rec_cnt, &w->local_types[li]) ||
                    !rd_u8(&r, &w->local_mut[li]) ||
                    (w->local_mut[li] != 0 && w->local_mut[li] != 1)) {
                    program_free(out);
                    fail_msg("invalid local declaration");
                    return 0;
                }
                if (li < pc && w->local_types[li] != w->param_types[li]) {
                    program_free(out);
                    fail_msg("parameter types do not match local slots");
                    return 0;
                }
            }
        }
        if (!rd_u32(&r, &w->code_len) || r.pos + w->code_len > r.len) {
            program_free(out);
            fail_msg("truncated weave bytecode");
            return 0;
        }
        w->code_off = r.pos;
        r.pos += w->code_len;
        if (!decode_weave_code(out, w, &budget)) {
            program_free(out);
            return 0;
        }
    }
    if (r.pos != r.len) {
        program_free(out);
        fail_msg("trailing bytes after weave table");
        return 0;
    }
    if (out->main_idx == UINT32_MAX || out->weaves[out->main_idx].param_count != 0 ||
        out->weaves[out->main_idx].result_type != TY_WHOLE) {
        program_free(out);
        fail_msg("missing or invalid main ABI");
        return 0;
    }
    for (uint32_t wi = 0; wi < out->weave_count; wi++) {
        const Weave *w = &out->weaves[wi];
        if (strcmp(w->name, "compile") == 0 || strcmp(w->name, "compile_bundle") == 0 ||
            strcmp(w->name, "compile_modules") == 0) {
            if (w->param_count != 1 || w->param_types[0] != TY_TEXT || w->param_modes[0] != MOD_BORROW ||
                w->result_type != TY_BYTES) {
                program_free(out);
                fail_msg("invalid compiler entry signature");
                return 0;
            }
        }
        for (uint32_t ii = 0; ii < w->ins_count; ii++) {
            if (w->ins[ii].op == OP_CALL) {
                uint16_t tgt = w->ins[ii].slot;
                uint8_t ac = w->ins[ii].arg8;
                if (tgt >= out->weave_count || ac != out->weaves[tgt].param_count) {
                    program_free(out);
                    fail_msg("invalid call target or argument count");
                    return 0;
                }
            }
        }
    }
    for (uint32_t wi = 0; wi < out->weave_count; wi++) {
        if (!verify_weave(out, &out->weaves[wi])) {
            program_free(out);
            return 0;
        }
    }
    return 1;
}

/* ---- Runtime Values & Refcounting ---- */

typedef struct {
    uint32_t refcnt;
    uint32_t len;
    uint32_t cp_len;
    uint8_t is_ascii;
    uint8_t kind; /* TY_TEXT or TY_BYTES */
    uint8_t data[1];
} AetBuf;

struct AetRec;

typedef struct {
    uint16_t type;
    int64_t i64;
    AetBuf *buf;
    struct AetRec *rec;
} AetVal;

typedef struct AetRec {
    uint32_t refcnt;
    uint16_t schema;
    uint8_t field_count;
    uint64_t payload;
    AetVal fields[1];
} AetRec;

static AetBuf *buf_new_raw(const uint8_t *src, uint32_t len, uint8_t kind, uint8_t is_ascii, uint32_t cp_len) {
    AetBuf *b = (AetBuf *)malloc(sizeof(AetBuf) + (size_t)len);
    if (!b) return NULL;
    b->refcnt = 1;
    b->len = len;
    b->cp_len = cp_len;
    b->is_ascii = is_ascii;
    b->kind = kind;
    if (len > 0 && src) memcpy(b->data, src, len);
    b->data[len] = '\0';
    return b;
}

static AetBuf *buf_new_text(const uint8_t *src, uint32_t len, int *err) {
    uint8_t ascii = 1;
    uint32_t cps = 0;
    if (len > MAX_ARTIFACT || !validate_utf8(src, len, &ascii, &cps)) {
        *err = 1;
        return NULL;
    }
    *err = 0;
    return buf_new_raw(src, len, TY_TEXT, ascii, cps);
}

static AetBuf *buf_new_bytes(const uint8_t *src, uint32_t len, int *err) {
    if (len > MAX_ARTIFACT) {
        *err = 1;
        return NULL;
    }
    *err = 0;
    return buf_new_raw(src, len, TY_BYTES, 1, len);
}

static uint64_t val_weight(const AetVal *v) {
    if (v->type == TY_TEXT) {
        return (uint64_t)v->buf->cp_len * (v->buf->is_ascii ? 1ULL : 4ULL);
    }
    if (v->type == TY_BYTES) {
        return (uint64_t)v->buf->len;
    }
    if (v->type >= RECORD_BASE && v->rec) {
        return v->rec->payload;
    }
    return 0;
}

static void val_retain(AetVal *v) {
    if ((v->type == TY_TEXT || v->type == TY_BYTES) && v->buf) {
        v->buf->refcnt++;
    } else if (v->type >= RECORD_BASE && v->rec) {
        v->rec->refcnt++;
    }
}

static void val_release(AetVal *v) {
    if ((v->type == TY_TEXT || v->type == TY_BYTES) && v->buf) {
        if (--v->buf->refcnt == 0) free(v->buf);
        v->buf = NULL;
    } else if (v->type >= RECORD_BASE && v->rec) {
        if (--v->rec->refcnt == 0) {
            for (uint8_t i = 0; i < v->rec->field_count; i++) {
                val_release(&v->rec->fields[i]);
            }
            free(v->rec);
        }
        v->rec = NULL;
    }
    v->type = 0;
}

static uint32_t utf8_cp_byte_offset(const AetBuf *b, uint32_t target_cp) {
    if (b->is_ascii) return target_cp;
    uint32_t cp = 0;
    uint32_t i = 0;
    while (i < b->len && cp < target_cp) {
        uint8_t c = b->data[i];
        if (c < 0x80u) i += 1u;
        else if ((c & 0xE0u) == 0xC0u) i += 2u;
        else if ((c & 0xF0u) == 0xE0u) i += 3u;
        else i += 4u;
        cp++;
    }
    return i;
}

static int64_t utf8_cp_at(const AetBuf *b, int64_t idx) {
    if (idx < 0 || (uint64_t)idx >= b->cp_len) return -1;
    if (b->is_ascii) return (int64_t)b->data[idx];
    uint32_t off = utf8_cp_byte_offset(b, (uint32_t)idx);
    uint8_t b0 = b->data[off];
    if (b0 < 0x80u) return b0;
    if ((b0 & 0xE0u) == 0xC0u) {
        return (int64_t)(((uint32_t)(b0 & 0x1Fu) << 6) | (uint32_t)(b->data[off + 1] & 0x3Fu));
    }
    if ((b0 & 0xF0u) == 0xE0u) {
        return (int64_t)(((uint32_t)(b0 & 0x0Fu) << 12) | ((uint32_t)(b->data[off + 1] & 0x3Fu) << 6) |
                         (uint32_t)(b->data[off + 2] & 0x3Fu));
    }
    return (int64_t)(((uint32_t)(b0 & 0x07u) << 18) | ((uint32_t)(b->data[off + 1] & 0x3Fu) << 12) |
                     ((uint32_t)(b->data[off + 2] & 0x3Fu) << 6) | (uint32_t)(b->data[off + 3] & 0x3Fu));
}

static int checked_add(int64_t a, int64_t b, int64_t *out) {
    if ((b > 0 && a > INT64_MAX - b) || (b < 0 && a < INT64_MIN - b)) return 0;
    *out = a + b;
    return 1;
}

static int checked_sub(int64_t a, int64_t b, int64_t *out) {
    if ((b < 0 && a > INT64_MAX + b) || (b > 0 && a < INT64_MIN + b)) return 0;
    *out = a - b;
    return 1;
}

static int checked_mul(int64_t a, int64_t b, int64_t *out) {
    if (a == 0 || b == 0) {
        *out = 0;
        return 1;
    }
    if ((a == -1 && b == INT64_MIN) || (b == -1 && a == INT64_MIN)) return 0;
    int neg = ((a < 0) != (b < 0));
    uint64_t ua = (a < 0) ? (uint64_t)(-(a + 1)) + 1ULL : (uint64_t)a;
    uint64_t ub = (b < 0) ? (uint64_t)(-(b + 1)) + 1ULL : (uint64_t)b;
    uint64_t lim = neg ? 0x8000000000000000ULL : 0x7FFFFFFFFFFFFFFFULL;
    if (ua > lim / ub) return 0;
    uint64_t p = ua * ub;
    *out = neg ? (p == 0x8000000000000000ULL ? INT64_MIN : -(int64_t)p) : (int64_t)p;
    return 1;
}

static int parse_decimal_strict(const AetBuf *b, int64_t *out) {
    if (b->len == 0 || b->len > 20) return 0;
    const char *s = (const char *)b->data;
    size_t i = 0;
    if (b->len == 1 && s[0] == '0') {
        *out = 0;
        return 1;
    }
    if (s[0] == '-') {
        i = 1;
        if (i >= b->len) return 0;
    }
    if (s[i] < '1' || s[i] > '9') return 0;
    size_t digits = b->len - i;
    if (digits > 19) return 0;
    for (size_t k = i; k < b->len; k++) {
        if (s[k] < '0' || s[k] > '9') return 0;
    }
    errno = 0;
    char *endp = NULL;
    long long parsed = strtoll(s, &endp, 10);
    if (errno == ERANGE || endp != s + b->len) return 0;
    *out = (int64_t)parsed;
    return 1;
}

typedef struct {
    const Weave *weave;
    uint32_t pc;
    uint16_t sp;
    AetVal stack[MAX_STACK];
    AetVal *locals;
} Frame;

static int vm_execute(const Program *p, uint32_t entry_idx, const AetVal *args, uint8_t argc, AetVal *out_val,
                      char **out_spoken, size_t *out_spoken_len) {
    Frame *frames = (Frame *)calloc(MAX_FRAMES, sizeof(Frame));
    uint8_t *spoken = (uint8_t *)malloc(MAX_DIAGNOSTICS + 1u);
    if (!frames || !spoken) {
        free(frames);
        free(spoken);
        fail_msg("out of memory allocating VM state");
        return 0;
    }
    size_t spoken_len = 0;
    uint32_t fp = 0;
    const Weave *ew = &p->weaves[entry_idx];
    if (argc != ew->param_count) {
        free(frames);
        free(spoken);
        fail_msg("argument count mismatch at entry");
        return 0;
    }
    frames[0].weave = ew;
    frames[0].pc = 0;
    frames[0].sp = 0;
    frames[0].locals = ew->slots ? (AetVal *)calloc(ew->slots, sizeof(AetVal)) : NULL;
    if (ew->slots && !frames[0].locals) {
        free(frames);
        free(spoken);
        return 0;
    }
    uint64_t fuel = MAX_FUEL;
    uint64_t work = MAX_WORK;
    uint64_t live = 0;

    for (uint8_t i = 0; i < argc; i++) {
        frames[0].locals[i] = args[i];
        val_retain(&frames[0].locals[i]);
        live += val_weight(&frames[0].locals[i]);
    }
    if (live > MAX_LIVE) {
        goto fail_vm;
    }

#define CHANGE_LIVE(delta_plus, delta_minus) \
    do { \
        live += (uint64_t)(delta_plus); \
        live -= (uint64_t)(delta_minus); \
        if (live > MAX_LIVE) { fail_msg("live payload budget exhausted"); goto fail_vm; } \
    } while (0)
#define CHARGE_WORK(sz) \
    do { \
        uint64_t _c = (uint64_t)(sz); \
        if (_c > work) { fail_msg("byte-work budget exhausted"); goto fail_vm; } \
        work -= _c; \
    } while (0)
#define PUSH_VAL(v) \
    do { \
        AetVal _pv = (v); \
        if (f->sp >= MAX_STACK) { val_release(&_pv); fail_msg("stack overflow"); goto fail_vm; } \
        CHANGE_LIVE(val_weight(&_pv), 0); \
        f->stack[f->sp++] = _pv; \
    } while (0)
#define POP_VAL(dst) \
    do { \
        if (f->sp == 0) { fail_msg("stack underflow"); goto fail_vm; } \
        (dst) = f->stack[--f->sp]; \
        CHANGE_LIVE(0, val_weight(&(dst))); \
    } while (0)

    while (fuel > 0) {
        fuel--;
        Frame *f = &frames[fp];
        const Instr *ins = &f->weave->ins[f->pc];
        uint32_t next_pc = f->pc + 1u;

        switch (ins->op) {
        case OP_PUSH_TEXT: {
            int err = 0;
            AetBuf *b = buf_new_text(p->raw + ins->data_off, ins->data_len, &err);
            if (!b) { fail_msg("push_text allocation/UTF-8 error"); goto fail_vm; }
            AetVal v = {TY_TEXT, 0, b, NULL};
            PUSH_VAL(v);
            break;
        }
        case OP_PUSH_BYTES: {
            int err = 0;
            AetBuf *b = buf_new_bytes(p->raw + ins->data_off, ins->data_len, &err);
            if (!b) { fail_msg("push_bytes allocation error"); goto fail_vm; }
            AetVal v = {TY_BYTES, 0, b, NULL};
            PUSH_VAL(v);
            break;
        }
        case OP_PUSH_WHOLE: {
            AetVal v = {TY_WHOLE, ins->imm_i64, NULL, NULL};
            PUSH_VAL(v);
            break;
        }
        case OP_PUSH_TRUTH: {
            AetVal v = {TY_TRUTH, ins->arg8, NULL, NULL};
            PUSH_VAL(v);
            break;
        }
        case OP_STORE:
        case OP_REVISE: {
            if (f->sp == 0) { fail_msg("stack underflow on store/revise"); goto fail_vm; }
            AetVal nv = f->stack[--f->sp];
            uint64_t ow = val_weight(&f->locals[ins->slot]);
            val_release(&f->locals[ins->slot]);
            f->locals[ins->slot] = nv;
            CHANGE_LIVE(0, ow);
            break;
        }
        case OP_LOAD: {
            AetVal v = f->locals[ins->slot];
            val_retain(&v);
            PUSH_VAL(v);
            break;
        }
        case OP_MOVE: {
            if (f->sp >= MAX_STACK) { fail_msg("stack overflow on move"); goto fail_vm; }
            f->stack[f->sp++] = f->locals[ins->slot];
            memset(&f->locals[ins->slot], 0, sizeof(AetVal));
            break;
        }
        case OP_SPEAK: {
            AetVal v;
            POP_VAL(v);
            CHARGE_WORK(val_weight(&v));
            if (spoken_len + v.buf->len > MAX_DIAGNOSTICS) {
                val_release(&v);
                fail_msg("diagnostic output exceeds stage-0 limit");
                goto fail_vm;
            }
            CHANGE_LIVE(v.buf->len, 0);
            memcpy(spoken + spoken_len, v.buf->data, v.buf->len);
            spoken_len += v.buf->len;
            val_release(&v);
            break;
        }
        case OP_YIELD: {
            AetVal rv = f->stack[--f->sp];
            if (fp == 0) {
                for (uint16_t li = 0; li < f->weave->slots; li++) val_release(&f->locals[li]);
                free(f->locals);
                free(frames);
                spoken[spoken_len] = '\0';
                *out_val = rv;
                *out_spoken = (char *)spoken;
                *out_spoken_len = spoken_len;
                return 1;
            }
            uint64_t lw = 0;
            for (uint16_t li = 0; li < f->weave->slots; li++) {
                lw += val_weight(&f->locals[li]);
                val_release(&f->locals[li]);
            }
            free(f->locals);
            f->locals = NULL;
            CHANGE_LIVE(0, lw);
            fp--;
            Frame *caller = &frames[fp];
            caller->stack[caller->sp++] = rv;
            f = caller;
            next_pc = f->pc;
            break;
        }
        case OP_SUM:
        case OP_DIFFERENCE:
        case OP_PRODUCT:
        case OP_QUOTIENT:
        case OP_REMAINDER: {
            AetVal r, l;
            POP_VAL(r);
            POP_VAL(l);
            int64_t res = 0;
            int aok = 1;
            if (ins->op == OP_SUM) aok = checked_add(l.i64, r.i64, &res);
            else if (ins->op == OP_DIFFERENCE) aok = checked_sub(l.i64, r.i64, &res);
            else if (ins->op == OP_PRODUCT) aok = checked_mul(l.i64, r.i64, &res);
            else {
                if (r.i64 == 0 || (l.i64 == INT64_MIN && r.i64 == -1)) aok = 0;
                else res = (ins->op == OP_QUOTIENT) ? (l.i64 / r.i64) : (l.i64 % r.i64);
            }
            if (!aok) { fail_msg("Whole arithmetic overflow or division by zero"); goto fail_vm; }
            AetVal ov = {TY_WHOLE, res, NULL, NULL};
            PUSH_VAL(ov);
            break;
        }
        case OP_LESS: {
            AetVal r, l;
            POP_VAL(r);
            POP_VAL(l);
            AetVal ov = {TY_TRUTH, (l.i64 < r.i64) ? 1 : 0, NULL, NULL};
            PUSH_VAL(ov);
            break;
        }
        case OP_SAME: {
            AetVal r, l;
            POP_VAL(r);
            POP_VAL(l);
            uint64_t wl = val_weight(&l), wr = val_weight(&r);
            CHARGE_WORK(wl < wr ? wl : wr);
            int eq = 0;
            if (l.type == TY_WHOLE || l.type == TY_TRUTH) eq = (l.i64 == r.i64);
            else eq = (l.buf->len == r.buf->len && (l.buf->len == 0 || memcmp(l.buf->data, r.buf->data, l.buf->len) == 0));
            val_release(&r);
            val_release(&l);
            AetVal ov = {TY_TRUTH, eq ? 1 : 0, NULL, NULL};
            PUSH_VAL(ov);
            break;
        }
        case OP_NOT: {
            AetVal a;
            POP_VAL(a);
            AetVal ov = {TY_TRUTH, a.i64 ? 0 : 1, NULL, NULL};
            PUSH_VAL(ov);
            break;
        }
        case OP_JOIN:
        case OP_FUSE: {
            AetVal r, l;
            POP_VAL(r);
            POP_VAL(l);
            CHARGE_WORK(2ULL * (val_weight(&l) + val_weight(&r)));
            uint64_t tot = (uint64_t)l.buf->len + (uint64_t)r.buf->len;
            if (tot > MAX_ARTIFACT) {
                val_release(&r);
                val_release(&l);
                fail_msg("value exceeds stage-0 limit");
                goto fail_vm;
            }
            uint8_t asc = (uint8_t)(l.buf->is_ascii & r.buf->is_ascii);
            AetBuf *nb = buf_new_raw(NULL, (uint32_t)tot, (uint8_t)l.type, asc, l.buf->cp_len + r.buf->cp_len);
            if (!nb) { val_release(&r); val_release(&l); goto fail_vm; }
            if (l.buf->len > 0) memcpy(nb->data, l.buf->data, l.buf->len);
            if (r.buf->len > 0) memcpy(nb->data + l.buf->len, r.buf->data, r.buf->len);
            nb->data[tot] = '\0';
            uint8_t rty = (uint8_t)l.type;
            val_release(&r);
            val_release(&l);
            AetVal ov = {rty, 0, nb, NULL};
            PUSH_VAL(ov);
            break;
        }
        case OP_MEASURE:
        case OP_EXTENT: {
            AetVal v;
            POP_VAL(v);
            int64_t n = (ins->op == OP_MEASURE) ? (int64_t)v.buf->cp_len : (int64_t)v.buf->len;
            val_release(&v);
            AetVal ov = {TY_WHOLE, n, NULL, NULL};
            PUSH_VAL(ov);
            break;
        }
        case OP_GLYPH: {
            AetVal idx, txt;
            POP_VAL(idx);
            POP_VAL(txt);
            int64_t cp = utf8_cp_at(txt.buf, idx.i64);
            val_release(&txt);
            AetVal ov = {TY_WHOLE, cp, NULL, NULL};
            PUSH_VAL(ov);
            break;
        }
        case OP_OCTET: {
            AetVal idx, raw;
            POP_VAL(idx);
            POP_VAL(raw);
            int64_t byte_v = (idx.i64 >= 0 && (uint64_t)idx.i64 < raw.buf->len) ? (int64_t)raw.buf->data[idx.i64] : -1;
            val_release(&raw);
            AetVal ov = {TY_WHOLE, byte_v, NULL, NULL};
            PUSH_VAL(ov);
            break;
        }
        case OP_CUT: {
            AetVal endv, startv, txt;
            POP_VAL(endv);
            POP_VAL(startv);
            POP_VAL(txt);
            int64_t cp_len = (int64_t)txt.buf->cp_len;
            int64_t st = startv.i64 < 0 ? 0 : (startv.i64 > cp_len ? cp_len : startv.i64);
            int64_t en = endv.i64 < st ? st : (endv.i64 > cp_len ? cp_len : endv.i64);
            CHARGE_WORK((uint64_t)(en - st) * (txt.buf->is_ascii ? 1ULL : 4ULL));
            uint32_t bo = utf8_cp_byte_offset(txt.buf, (uint32_t)st);
            uint32_t be = utf8_cp_byte_offset(txt.buf, (uint32_t)en);
            AetBuf *nb = buf_new_raw(txt.buf->data + bo, be - bo, TY_TEXT, txt.buf->is_ascii, (uint32_t)(en - st));
            if (nb && !nb->is_ascii) validate_utf8(nb->data, nb->len, &nb->is_ascii, &nb->cp_len);
            val_release(&txt);
            if (!nb) goto fail_vm;
            AetVal ov = {TY_TEXT, 0, nb, NULL};
            PUSH_VAL(ov);
            break;
        }
        case OP_SLICE: {
            AetVal endv, startv, raw;
            POP_VAL(endv);
            POP_VAL(startv);
            POP_VAL(raw);
            int64_t blen = (int64_t)raw.buf->len;
            int64_t st = startv.i64 < 0 ? 0 : (startv.i64 > blen ? blen : startv.i64);
            int64_t en = endv.i64 < st ? st : (endv.i64 > blen ? blen : endv.i64);
            CHARGE_WORK((uint64_t)(en - st));
            AetBuf *nb = buf_new_raw(raw.buf->data + st, (uint32_t)(en - st), TY_BYTES, 1, (uint32_t)(en - st));
            val_release(&raw);
            if (!nb) goto fail_vm;
            AetVal ov = {TY_BYTES, 0, nb, NULL};
            PUSH_VAL(ov);
            break;
        }
        case OP_RENDER: {
            AetVal v;
            POP_VAL(v);
            if (v.type == TY_TEXT) {
                PUSH_VAL(v);
            } else if (v.type == TY_TRUTH) {
                const char *s = v.i64 ? "bright" : "dim";
                int err = 0;
                AetBuf *b = buf_new_text((const uint8_t *)s, (uint32_t)strlen(s), &err);
                if (!b) goto fail_vm;
                AetVal ov = {TY_TEXT, 0, b, NULL};
                PUSH_VAL(ov);
            } else {
                char tmp[32];
                snprintf(tmp, sizeof(tmp), "%lld", (long long)v.i64);
                int err = 0;
                AetBuf *b = buf_new_text((const uint8_t *)tmp, (uint32_t)strlen(tmp), &err);
                if (!b) goto fail_vm;
                AetVal ov = {TY_TEXT, 0, b, NULL};
                PUSH_VAL(ov);
            }
            break;
        }
        case OP_CALL: {
            if (fp + 1u >= MAX_FRAMES) { fail_msg("live call-frame limit exhausted"); goto fail_vm; }
            const Weave *cw = &p->weaves[ins->slot];
            uint8_t ac = ins->arg8;
            if (f->sp < ac) { fail_msg("call argument stack underflow"); goto fail_vm; }
            f->pc = next_pc;
            Frame *nf = &frames[fp + 1u];
            nf->weave = cw;
            nf->pc = 0;
            nf->sp = 0;
            nf->locals = cw->slots ? (AetVal *)calloc(cw->slots, sizeof(AetVal)) : NULL;
            if (cw->slots && !nf->locals) goto fail_vm;
            uint16_t start_sp = (uint16_t)(f->sp - ac);
            for (uint8_t i = 0; i < ac; i++) {
                nf->locals[i] = f->stack[start_sp + i];
            }
            f->sp = start_sp;
            fp++;
            next_pc = 0;
            break;
        }
        case OP_MAKE_RECORD: {
            const RecordSchema *rs = &p->records[ins->schema];
            AetRec *rec = (AetRec *)calloc(1, sizeof(AetRec) + (size_t)rs->field_count * sizeof(AetVal));
            if (!rec) goto fail_vm;
            rec->refcnt = 1;
            rec->schema = ins->schema;
            rec->field_count = rs->field_count;
            uint64_t pay = 0;
            for (int i = (int)rs->field_count - 1; i >= 0; i--) {
                POP_VAL(rec->fields[i]);
                pay += val_weight(&rec->fields[i]) + 8ULL;
            }
            rec->payload = pay;
            CHARGE_WORK(pay);
            if (pay > MAX_ARTIFACT) {
                AetVal tmp = {(uint16_t)(RECORD_BASE + ins->schema), 0, NULL, rec};
                val_release(&tmp);
                fail_msg("record exceeds stage-0 aggregate payload limit");
                goto fail_vm;
            }
            AetVal ov = {(uint16_t)(RECORD_BASE + ins->schema), 0, NULL, rec};
            PUSH_VAL(ov);
            break;
        }
        case OP_READ_FIELD: {
            AetVal rv;
            POP_VAL(rv);
            if (!rv.rec || rv.rec->schema != ins->schema) {
                val_release(&rv);
                fail_msg("record schema mismatch");
                goto fail_vm;
            }
            AetVal fv = rv.rec->fields[ins->arg8];
            val_retain(&fv);
            val_release(&rv);
            PUSH_VAL(fv);
            break;
        }
        case OP_JUMP_IF_DIM: {
            AetVal tv;
            POP_VAL(tv);
            if (!tv.i64) next_pc = ins->target_ins;
            break;
        }
        case OP_JUMP:
            next_pc = ins->target_ins;
            break;
        case OP_APPEND: {
            AetVal bv, raw;
            POP_VAL(bv);
            POP_VAL(raw);
            CHARGE_WORK((uint64_t)raw.buf->len + 1ULL);
            if (raw.buf->len >= MAX_ARTIFACT || bv.i64 < 0 || bv.i64 > 255) {
                val_release(&raw);
                fail_msg("append value or length out of bounds");
                goto fail_vm;
            }
            AetBuf *nb = buf_new_raw(raw.buf->data, raw.buf->len + 1u, TY_BYTES, 1, raw.buf->len + 1u);
            val_release(&raw);
            if (!nb) goto fail_vm;
            nb->data[nb->len - 1u] = (uint8_t)bv.i64;
            nb->data[nb->len] = '\0';
            AetVal ov = {TY_BYTES, 0, nb, NULL};
            PUSH_VAL(ov);
            break;
        }
        case OP_ENCODE:
        case OP_DECODE: {
            AetVal v;
            POP_VAL(v);
            CHARGE_WORK(val_weight(&v));
            int err = 0;
            AetBuf *nb = (ins->op == OP_ENCODE) ? buf_new_bytes(v.buf->data, v.buf->len, &err)
                                                : buf_new_text(v.buf->data, v.buf->len, &err);
            val_release(&v);
            if (!nb) { fail_msg("encode/decode UTF-8 or size failure"); goto fail_vm; }
            AetVal ov = {(uint16_t)(ins->op == OP_ENCODE ? TY_BYTES : TY_TEXT), 0, nb, NULL};
            PUSH_VAL(ov);
            break;
        }
        case OP_SEEK: {
            AetVal sv, ndl, hay;
            POP_VAL(sv);
            POP_VAL(ndl);
            POP_VAL(hay);
            int64_t cp_len = (int64_t)hay.buf->cp_len;
            int64_t st_cp = sv.i64 < 0 ? 0 : (sv.i64 > cp_len ? cp_len : sv.i64);
            CHARGE_WORK((uint64_t)(cp_len - st_cp + (int64_t)ndl.buf->cp_len) *
                        ((hay.buf->is_ascii && ndl.buf->is_ascii) ? 1ULL : 4ULL));
            int64_t found_cp = -1;
            if (ndl.buf->len == 0) {
                found_cp = st_cp;
            } else {
                uint32_t st_bo = utf8_cp_byte_offset(hay.buf, (uint32_t)st_cp);
                if (st_bo + ndl.buf->len <= hay.buf->len) {
                    if (hay.buf->is_ascii && ndl.buf->is_ascii) {
                        uint32_t lim = hay.buf->len - ndl.buf->len;
                        for (uint32_t b = st_bo; b <= lim; b++) {
                            if (memcmp(hay.buf->data + b, ndl.buf->data, ndl.buf->len) == 0) {
                                found_cp = (int64_t)b;
                                break;
                            }
                        }
                    } else {
                        uint32_t cur_cp = (uint32_t)st_cp;
                        uint32_t b = st_bo;
                        uint32_t lim = hay.buf->len - ndl.buf->len;
                        while (b <= lim) {
                            if (memcmp(hay.buf->data + b, ndl.buf->data, ndl.buf->len) == 0) {
                                found_cp = (int64_t)cur_cp;
                                break;
                            }
                            uint8_t c = hay.buf->data[b];
                            if (c < 0x80u) b += 1u;
                            else if ((c & 0xE0u) == 0xC0u) b += 2u;
                            else if ((c & 0xF0u) == 0xE0u) b += 3u;
                            else b += 4u;
                            cur_cp++;
                        }
                    }
                }
            }
            val_release(&ndl);
            val_release(&hay);
            AetVal ov = {TY_WHOLE, found_cp, NULL, NULL};
            PUSH_VAL(ov);
            break;
        }
        case OP_NUMBER: {
            AetVal tv;
            POP_VAL(tv);
            int64_t num = 0;
            int nok = parse_decimal_strict(tv.buf, &num);
            val_release(&tv);
            if (!nok) { fail_msg("number requires canonical signed Whole text"); goto fail_vm; }
            AetVal ov = {TY_WHOLE, num, NULL, NULL};
            PUSH_VAL(ov);
            break;
        }
        case OP_PACK16:
        case OP_PACK32:
        case OP_PACK64: {
            AetVal wv;
            POP_VAL(wv);
            uint32_t w = (ins->op == OP_PACK16) ? 2u : (ins->op == OP_PACK32) ? 4u : 8u;
            if ((ins->op == OP_PACK16 && (wv.i64 < 0 || wv.i64 > 0xFFFFLL)) ||
                (ins->op == OP_PACK32 && (wv.i64 < 0 || wv.i64 > 0xFFFFFFFFLL))) {
                fail_msg("pack operand outside unsigned width");
                goto fail_vm;
            }
            uint8_t tmp[8];
            uint64_t uv = (uint64_t)wv.i64;
            for (uint32_t i = 0; i < w; i++) tmp[i] = (uint8_t)((uv >> (8u * i)) & 0xFFu);
            int err = 0;
            AetBuf *nb = buf_new_bytes(tmp, w, &err);
            if (!nb) goto fail_vm;
            AetVal ov = {TY_BYTES, 0, nb, NULL};
            PUSH_VAL(ov);
            break;
        }
        case OP_UNPACK16:
        case OP_UNPACK32: {
            AetVal iv, raw;
            POP_VAL(iv);
            POP_VAL(raw);
            uint32_t w = (ins->op == OP_UNPACK16) ? 2u : 4u;
            if (iv.i64 < 0 || (uint64_t)iv.i64 > (uint64_t)raw.buf->len ||
                (uint64_t)w > (uint64_t)raw.buf->len - (uint64_t)iv.i64) {
                val_release(&raw);
                fail_msg("byte index outside permitted range");
                goto fail_vm;
            }
            const uint8_t *q = raw.buf->data + (uint32_t)iv.i64;
            int64_t uval = (w == 2u) ? (int64_t)read_u16(q) : (int64_t)read_u32(q);
            val_release(&raw);
            AetVal ov = {TY_WHOLE, uval, NULL, NULL};
            PUSH_VAL(ov);
            break;
        }
        case OP_POKE:
        case OP_POKE32: {
            AetVal vv, iv, raw;
            POP_VAL(vv);
            POP_VAL(iv);
            POP_VAL(raw);
            uint32_t w = (ins->op == OP_POKE) ? 1u : 4u;
            int64_t vmax = (w == 1u) ? 255LL : 0xFFFFFFFFLL;
            if (iv.i64 < 0 || (uint64_t)iv.i64 > (uint64_t)raw.buf->len ||
                (uint64_t)w > (uint64_t)raw.buf->len - (uint64_t)iv.i64 || vv.i64 < 0 || vv.i64 > vmax) {
                val_release(&raw);
                fail_msg("poke index or value out of range");
                goto fail_vm;
            }
            CHARGE_WORK(2ULL * raw.buf->len);
            AetBuf *nb = buf_new_raw(raw.buf->data, raw.buf->len, TY_BYTES, 1, raw.buf->len);
            val_release(&raw);
            if (!nb) goto fail_vm;
            uint64_t uv = (uint64_t)vv.i64;
            for (uint32_t i = 0; i < w; i++) nb->data[(uint32_t)iv.i64 + i] = (uint8_t)((uv >> (8u * i)) & 0xFFu);
            AetVal ov = {TY_BYTES, 0, nb, NULL};
            PUSH_VAL(ov);
            break;
        }
        default:
            fail_msg("unsupported instruction");
            goto fail_vm;
        }
        frames[fp].pc = next_pc;
    }
    fail_msg("instruction fuel exhausted");
fail_vm:
    for (uint32_t fi = 0; fi <= fp; fi++) {
        for (uint16_t si = 0; si < frames[fi].sp; si++) val_release(&frames[fi].stack[si]);
        if (frames[fi].locals) {
            for (uint16_t li = 0; li < frames[fi].weave->slots; li++) val_release(&frames[fi].locals[li]);
            free(frames[fi].locals);
        }
    }
    free(frames);
    free(spoken);
    return 0;
}

static uint8_t *read_file_bounded(const char *path, size_t max_bytes, size_t *out_len) {
    FILE *fp = fopen(path, "rb");
    if (!fp) {
        fprintf(stderr, "cannot open file: %s\n", path);
        return NULL;
    }
    uint8_t *buf = (uint8_t *)malloc(max_bytes + 1u);
    if (!buf) {
        fclose(fp);
        return NULL;
    }
    size_t total = 0;
    while (total <= max_bytes) {
        size_t got = fread(buf + total, 1, max_bytes + 1u - total, fp);
        if (got == 0) break;
        total += got;
    }
    fclose(fp);
    if (total > max_bytes) {
        free(buf);
        fail_msg("input file exceeds MAX_ARTIFACT limit");
        return NULL;
    }
    buf[total] = '\0';
    *out_len = total;
    return buf;
}

static uint32_t resolve_export_weave(const Program *p, const char *name) {
    size_t nlen = strlen(name);
    for (uint32_t i = 0; i < p->weave_count; i++) {
        if (strcmp(p->weaves[i].name, name) == 0) return i;
    }
    uint32_t match = UINT32_MAX;
    uint32_t matches = 0;
    for (uint32_t i = 0; i < p->weave_count; i++) {
        size_t wn = strlen(p->weaves[i].name);
        if (wn > nlen && p->weaves[i].name[wn - nlen - 1] == '_' &&
            strcmp(p->weaves[i].name + wn - nlen, name) == 0) {
            match = i;
            matches++;
        }
    }
    return (matches == 1) ? match : UINT32_MAX;
}

int main(int argc, char **argv) {
    if (argc < 3) {
        fprintf(stderr, "Usage: aether_vm <verify|run|call|forge> ...\n");
        return 2;
    }
    const char *cmd = argv[1];
    size_t art_len = 0;
    uint8_t *art = read_file_bounded(argv[2], MAX_ARTIFACT, &art_len);
    if (!art) return 1;

    Program prog;
    if (!load_and_verify(art, art_len, &prog)) {
        free(art);
        return 1;
    }
    free(art);

    if (strcmp(cmd, "verify") == 0) {
        printf("OK weaves=%u\n", (unsigned)prog.weave_count);
        program_free(&prog);
        return 0;
    }
    if (strcmp(cmd, "run") == 0) {
        AetVal res;
        char *spoken = NULL;
        size_t slen = 0;
        if (!vm_execute(&prog, prog.main_idx, NULL, 0, &res, &spoken, &slen)) {
            program_free(&prog);
            return 1;
        }
        if (slen > 0) fwrite(spoken, 1, slen, stderr);
        printf("%lld\n", (long long)res.i64);
        free(spoken);
        val_release(&res);
        program_free(&prog);
        return 0;
    }
    if (strcmp(cmd, "call") == 0) {
        if (argc < 5) {
            fprintf(stderr, "Usage: aether_vm call <artifact.aeth> <weave_name> <input_file>\n");
            program_free(&prog);
            return 2;
        }
        uint32_t wi = resolve_export_weave(&prog, argv[3]);
        if (wi == UINT32_MAX || prog.weaves[wi].param_count != 1) {
            fail_msg("cannot resolve unique 1-arg export weave");
            program_free(&prog);
            return 1;
        }
        size_t in_len = 0;
        uint8_t *in_bytes = read_file_bounded(argv[4], MAX_ARTIFACT, &in_len);
        if (!in_bytes) {
            program_free(&prog);
            return 1;
        }
        int err = 0;
        AetVal arg;
        memset(&arg, 0, sizeof(arg));
        if (prog.weaves[wi].param_types[0] == TY_TEXT) {
            arg.type = TY_TEXT;
            arg.buf = buf_new_text(in_bytes, (uint32_t)in_len, &err);
        } else if (prog.weaves[wi].param_types[0] == TY_BYTES) {
            arg.type = TY_BYTES;
            arg.buf = buf_new_bytes(in_bytes, (uint32_t)in_len, &err);
        } else {
            err = 1;
        }
        free(in_bytes);
        if (err || !arg.buf) {
            fail_msg("invalid call input argument");
            program_free(&prog);
            return 1;
        }
        AetVal res;
        char *spoken = NULL;
        size_t slen = 0;
        int ok = vm_execute(&prog, wi, &arg, 1, &res, &spoken, &slen);
        val_release(&arg);
        if (!ok) {
            program_free(&prog);
            return 1;
        }
#ifdef _WIN32
        _setmode(_fileno(stdout), _O_BINARY);
#endif
        if (res.type == TY_TEXT || res.type == TY_BYTES) {
            if (res.buf->len > 0) fwrite(res.buf->data, 1, res.buf->len, stdout);
        } else if (res.type == TY_WHOLE) {
            printf("%lld\n", (long long)res.i64);
        } else {
            printf("%s\n", res.i64 ? "bright" : "dim");
        }
        free(spoken);
        val_release(&res);
        program_free(&prog);
        return 0;
    }
    if (strcmp(cmd, "forge") == 0) {
        if (argc < 5) {
            fprintf(stderr, "Usage: aether_vm forge <compiler.aeth> <source_file> <output.aeth> [--modules|--bundle]\n");
            program_free(&prog);
            return 2;
        }
        const char *entry_name = "compile";
        if (argc >= 6) {
            if (strcmp(argv[5], "--modules") == 0) entry_name = "compile_modules";
            else if (strcmp(argv[5], "--bundle") == 0) entry_name = "compile_bundle";
        }
        uint32_t ci = resolve_export_weave(&prog, entry_name);
        if (ci == UINT32_MAX) {
            fail_msg("compiler entry weave not found");
            program_free(&prog);
            return 1;
        }
        size_t src_len = 0;
        uint8_t *src = read_file_bounded(argv[3], MAX_ARTIFACT, &src_len);
        if (!src) {
            program_free(&prog);
            return 1;
        }
        int err = 0;
        AetVal arg = {TY_TEXT, 0, buf_new_text(src, (uint32_t)src_len, &err), NULL};
        free(src);
        if (err || !arg.buf) {
            fail_msg("source is not valid UTF-8 or exceeds limit");
            program_free(&prog);
            return 1;
        }
        AetVal out_aeth;
        char *spoken = NULL;
        size_t slen = 0;
        int ok = vm_execute(&prog, ci, &arg, 1, &out_aeth, &spoken, &slen);
        val_release(&arg);
        if (!ok) {
            program_free(&prog);
            return 1;
        }
        if (slen > 0) {
            fprintf(stderr, "compiler returned diagnostics: %.*s\n", (int)(slen > 1024u ? 1024u : slen), spoken);
            free(spoken);
            val_release(&out_aeth);
            program_free(&prog);
            return 1;
        }
        free(spoken);
        if (out_aeth.type != TY_BYTES || !out_aeth.buf) {
            val_release(&out_aeth);
            program_free(&prog);
            fail_msg("compiler did not return Bytes");
            return 1;
        }
        Program verified_out;
        if (!load_and_verify(out_aeth.buf->data, out_aeth.buf->len, &verified_out)) {
            val_release(&out_aeth);
            program_free(&prog);
            return 1;
        }
        program_free(&verified_out);
        FILE *ofp = fopen(argv[4], "wb");
        if (!ofp || (out_aeth.buf->len > 0 && fwrite(out_aeth.buf->data, 1, out_aeth.buf->len, ofp) != out_aeth.buf->len)) {
            if (ofp) fclose(ofp);
            val_release(&out_aeth);
            program_free(&prog);
            fail_msg("failed to write forged output");
            return 1;
        }
        fclose(ofp);
        val_release(&out_aeth);
        program_free(&prog);
        return 0;
    }

    fprintf(stderr, "Unknown command: %s\n", cmd);
    program_free(&prog);
    return 2;
}
