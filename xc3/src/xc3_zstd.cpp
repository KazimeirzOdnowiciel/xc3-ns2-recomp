// SPDX-License-Identifier: GPL-3.0-or-later
// The game's zstd stream decoder on the host's libzstd (XC3 Switch 2 Edition 3.0.0 main).
//
// The game reads every xbc1 container whose payload is zstd through one routine (main+0x144cea0): it creates a
// stream, reads the compressed bytes in 512 KiB chunks and feeds them to ZSTD_decompressStream until the output (the
// whole file, sized from the xbc1 header) is full, then frees the stream. Those three are the only calls into the
// zstd library linked into main (every caller of main+0x145a000..0x1466000 was listed from the lift):
//
//   main+0x145c6b0  ZSTD_createDStream_advanced(const ZSTD_customMem*)   allocates a 0x271f8-byte DCtx (zstd 1.5)
//   main+0x145c790  ZSTD_freeDStream(ZSTD_DStream*)                       -64 (memory_allocation) for a static one
//   main+0x145c840  ZSTD_decompressStream(zds, ZSTD_outBuffer*, ZSTD_inBuffer*)   -72 / -70 for pos > size
//
// Lifted, the decoder runs as plain C over guest registers. Here the same frames decode in the runtime's libzstd 1.5.7.
// The three are entry hooks (xc3/sites/sites-main.txt), so this needs a lift that has those sites; without one it
// silently does nothing. A stream the host made is a host object: its handle only travels through the three calls.
// A handle the host did not make (create declined, a stream made before arming) goes to the guest code unchanged.
//
// [xc3] host_zstd (NXRT_XC3_HOST_ZSTD):
//   0      (default) the guest decoder, no hooks
//   1      host libzstd
//   guest  the guest decoder, timed (the hooks call it and count the same numbers as host mode: a baseline)
//   check  both: the guest decodes into the game's buffer, the host into a shadow copy; every call is compared
// Off by default: measured 2026-12-09 (7800X3D), host mode cut the decode time of a boot plus one save load from 1.31 s
// to 0.43 s (summed over the loader threads) with no mismatch in check mode, but boot-to-title (19.5 s) and
// Continue-to-control (6.6 s) did not move beyond run-to-run noise: the decoder is not what those loads wait on.
#define ZSTD_STATIC_LINKING_ONLY
#include <zstd.h>
#include <zstd_errors.h>

#include <atomic>
#include <cctype>
#include <initializer_list>
#include <new>
#include <cstdint>
#include <cstring>
#include <mutex>
#include <string>
#include <unordered_set>
#include <vector>

#include "nxrt/config.h"
#include "nxrt/dispatch.h"
#include "nxrt/ftrace.h"
#include "nxrt/hooks.h"
#include "nxrt/log.h"
#include "nxrt/memory.h"

namespace {

constexpr uint64_t kCreateOff = 0x145c6b0;   // ZSTD_createDStream_advanced
constexpr uint64_t kFreeOff = 0x145c790;     // ZSTD_freeDStream
constexpr uint64_t kStreamOff = 0x145c840;   // ZSTD_decompressStream

enum class Mode { Off, Host, Guest, Check };
Mode g_mode = Mode::Off;
nxrt::GuestFn g_guest_create = nullptr, g_guest_free = nullptr, g_guest_stream = nullptr;

// One host stream. In check mode it also owns the guest stream the game's own decoder runs on, and the shadow output.
struct HostStream {
    ZSTD_DStream* ds = nullptr;
    uint64_t guest = 0;
    std::vector<uint8_t> shadow;
    bool mismatch_logged = false;
};

std::mutex g_live_lock;
std::unordered_set<HostStream*> g_live;
thread_local HostStream* tl_spare = nullptr;   // one freed stream per thread, reset and reused (its window stays allocated)
thread_local int tl_in_guest = 0;              // inside a guest call made by a hook: the hooks step aside

struct Stats {
    std::atomic<uint64_t> streams{0}, calls{0}, in{0}, out{0}, ns{0}, errors{0}, foreign{0}, declined{0}, mismatches{0};
    std::atomic<uint64_t> guest_ns{0}, last_log_ns{0}, logged_calls{0};
} S;

const char* mode_name() {
    switch (g_mode) {
        case Mode::Host: return "host";
        case Mode::Guest: return "guest (timed)";
        case Mode::Check: return "check";
        default: return "off";
    }
}

void call_guest(::Ctx* c, nxrt::GuestFn fn) {
    ++tl_in_guest;
    fn(c);
    --tl_in_guest;
}

HostStream* find_live(uint64_t h) {
    auto* p = reinterpret_cast<HostStream*>(static_cast<uintptr_t>(h));
    std::lock_guard<std::mutex> g(g_live_lock);
    return g_live.count(p) ? p : nullptr;
}

// A cumulative line at most every 2 s, written when a stream ends: the log's timestamps then show each load's share.
void maybe_log(bool force = false) {
    const uint64_t now = nxrt::ft::now_ns();
    uint64_t last = S.last_log_ns.load(std::memory_order_relaxed);
    const uint64_t calls = S.calls.load(std::memory_order_relaxed);
    if (!force && (calls == S.logged_calls.load(std::memory_order_relaxed) || now - last < 2000000000ull)) return;
    if (!S.last_log_ns.compare_exchange_strong(last, now)) return;
    S.logged_calls.store(calls, std::memory_order_relaxed);
    NXLOG_I("zstd", "host_zstd=%s: %llu streams, %llu calls, %.1f MiB in, %.1f MiB out, %.1f ms decoding%s; "
            "errors %llu, foreign handles %llu, creates left to the guest %llu, check mismatches %llu",
            mode_name(), (unsigned long long)S.streams.load(), (unsigned long long)calls, S.in.load() / 1048576.0,
            S.out.load() / 1048576.0, S.ns.load() / 1e6,
            g_mode == Mode::Check ? (" (guest " + std::to_string(S.guest_ns.load() / 1000000) + " ms)").c_str() : "",
            (unsigned long long)S.errors.load(), (unsigned long long)S.foreign.load(),
            (unsigned long long)S.declined.load(), (unsigned long long)S.mismatches.load());
}

void note_error(size_t r, const char* who) {
    const uint64_t n = S.errors.fetch_add(1, std::memory_order_relaxed) + 1;
    if (n <= 8) NXLOG_W("zstd", "%s: ZSTD_decompressStream returned %s (%lld)", who, ZSTD_getErrorName(r), (long long)r);
}

// ---- ZSTD_createDStream_advanced(const ZSTD_customMem* mem) -> x0 ----------------------------------------------------
int hook_create(::Ctx* c, uint64_t, void*) {
    if (tl_in_guest) return 0;
    if (g_mode == Mode::Guest) {
        call_guest(c, g_guest_create);
        if (c->x[0]) S.streams.fetch_add(1, std::memory_order_relaxed);
        return 1;
    }
    // The guest answers NULL when only one of customAlloc / customFree is set; leave that (and anything odd) to it.
    const uint64_t mem = c->x[0];
    if (!mem || !nxrt::mem::is_mapped(mem, 24)) { S.declined.fetch_add(1); return 0; }
    uint64_t cm[2];
    std::memcpy(cm, reinterpret_cast<const void*>(mem), sizeof cm);
    if ((cm[0] == 0) != (cm[1] == 0)) { S.declined.fetch_add(1); return 0; }

    HostStream* hs = tl_spare;
    tl_spare = nullptr;
    if (hs) {
        ZSTD_DCtx_reset(hs->ds, ZSTD_reset_session_and_parameters);
    } else {
        hs = new (std::nothrow) HostStream();
        if (hs) hs->ds = ZSTD_createDStream();
        if (!hs || !hs->ds) { delete hs; S.declined.fetch_add(1); return 0; }
    }
    hs->mismatch_logged = false;
    hs->guest = 0;
    if (g_mode == Mode::Check) {
        call_guest(c, g_guest_create);   // x0 still points at the customMem
        hs->guest = c->x[0];
    }
    {
        std::lock_guard<std::mutex> g(g_live_lock);
        g_live.insert(hs);
    }
    S.streams.fetch_add(1, std::memory_order_relaxed);
    c->x[0] = static_cast<uint64_t>(reinterpret_cast<uintptr_t>(hs));
    return 1;
}

// ---- ZSTD_freeDStream(zds) -> x0 -------------------------------------------------------------------------------------
int hook_free(::Ctx* c, uint64_t, void*) {
    if (tl_in_guest) return 0;
    if (g_mode == Mode::Guest) {
        call_guest(c, g_guest_free);
        maybe_log();
        return 1;
    }
    HostStream* hs = c->x[0] ? find_live(c->x[0]) : nullptr;
    if (!hs) {
        if (c->x[0]) S.foreign.fetch_add(1, std::memory_order_relaxed);
        return 0;
    }
    {
        std::lock_guard<std::mutex> g(g_live_lock);
        g_live.erase(hs);
    }
    if (hs->guest) {
        c->x[0] = hs->guest;
        call_guest(c, g_guest_free);
        hs->guest = 0;
    }
    std::vector<uint8_t>().swap(hs->shadow);
    if (!tl_spare) {
        tl_spare = hs;
    } else {
        ZSTD_freeDStream(hs->ds);
        delete hs;
    }
    c->x[0] = 0;
    maybe_log();
    return 1;
}

struct Buf { uint64_t ptr, size, pos; };   // ZSTD_inBuffer / ZSTD_outBuffer as the guest lays them out

// ---- ZSTD_decompressStream(zds, ZSTD_outBuffer* output, ZSTD_inBuffer* input) -> x0 ----------------------------------
int hook_stream(::Ctx* c, uint64_t, void*) {
    if (tl_in_guest) return 0;
    const uint64_t out_p = c->x[1], in_p = c->x[2];
    if (g_mode == Mode::Guest) {
        Buf o0{}, i0{};
        const bool ok = nxrt::mem::is_mapped(out_p, 24) && nxrt::mem::is_mapped(in_p, 24);
        if (ok) { std::memcpy(&o0, reinterpret_cast<const void*>(out_p), 24); std::memcpy(&i0, reinterpret_cast<const void*>(in_p), 24); }
        const uint64_t t0 = nxrt::ft::now_ns();
        call_guest(c, g_guest_stream);
        S.ns.fetch_add(nxrt::ft::now_ns() - t0, std::memory_order_relaxed);
        S.calls.fetch_add(1, std::memory_order_relaxed);
        if (ok) {
            Buf o1{}, i1{};
            std::memcpy(&o1, reinterpret_cast<const void*>(out_p), 24);
            std::memcpy(&i1, reinterpret_cast<const void*>(in_p), 24);
            S.in.fetch_add(i1.pos - i0.pos, std::memory_order_relaxed);
            S.out.fetch_add(o1.pos - o0.pos, std::memory_order_relaxed);
        }
        if (ZSTD_isError(static_cast<size_t>(c->x[0]))) note_error(static_cast<size_t>(c->x[0]), "guest");
        return 1;
    }
    HostStream* hs = c->x[0] ? find_live(c->x[0]) : nullptr;
    if (!hs) {
        if (c->x[0]) S.foreign.fetch_add(1, std::memory_order_relaxed);
        return 0;
    }
    if (!nxrt::mem::is_mapped(out_p, 24) || !nxrt::mem::is_mapped(in_p, 24)) {
        c->x[0] = static_cast<uint64_t>(static_cast<size_t>(-ZSTD_error_GENERIC));
        note_error(static_cast<size_t>(c->x[0]), "host (buffer descriptors not mapped)");
        return 1;
    }
    Buf o{}, i{};
    std::memcpy(&o, reinterpret_cast<const void*>(out_p), 24);
    std::memcpy(&i, reinterpret_cast<const void*>(in_p), 24);
    // The guest's own checks first, in its order and with its codes.
    if (i.pos > i.size) { c->x[0] = static_cast<uint64_t>(static_cast<size_t>(-ZSTD_error_srcSize_wrong)); return 1; }
    if (o.pos > o.size) { c->x[0] = static_cast<uint64_t>(static_cast<size_t>(-ZSTD_error_dstSize_tooSmall)); return 1; }
    if ((i.size > i.pos && !nxrt::mem::is_mapped(i.ptr + i.pos, i.size - i.pos)) ||
        (o.size > o.pos && !nxrt::mem::is_mapped(o.ptr + o.pos, o.size - o.pos))) {
        c->x[0] = static_cast<uint64_t>(static_cast<size_t>(-ZSTD_error_GENERIC));
        note_error(static_cast<size_t>(c->x[0]), "host (data buffers not mapped)");
        return 1;
    }

    if (g_mode == Mode::Check && hs->guest) {
        // The guest first, on the game's buffers; then the host into the shadow, from the same input state.
        c->x[0] = hs->guest;
        const uint64_t tg = nxrt::ft::now_ns();
        call_guest(c, g_guest_stream);
        S.guest_ns.fetch_add(nxrt::ft::now_ns() - tg, std::memory_order_relaxed);
        const size_t gr = static_cast<size_t>(c->x[0]);
        Buf og{}, ig{};
        std::memcpy(&og, reinterpret_cast<const void*>(out_p), 24);
        std::memcpy(&ig, reinterpret_cast<const void*>(in_p), 24);
        if (hs->shadow.size() != o.size) hs->shadow.assign(o.size, 0);
        ZSTD_outBuffer ho{hs->shadow.data(), static_cast<size_t>(o.size), static_cast<size_t>(o.pos)};
        ZSTD_inBuffer hi{reinterpret_cast<const void*>(i.ptr), static_cast<size_t>(i.size), static_cast<size_t>(i.pos)};
        const uint64_t t0 = nxrt::ft::now_ns();
        const size_t hr = ZSTD_decompressStream(hs->ds, &ho, &hi);
        S.ns.fetch_add(nxrt::ft::now_ns() - t0, std::memory_order_relaxed);
        S.calls.fetch_add(1, std::memory_order_relaxed);
        S.in.fetch_add(hi.pos - i.pos, std::memory_order_relaxed);
        S.out.fetch_add(ho.pos - o.pos, std::memory_order_relaxed);
        const bool same = ZSTD_isError(gr) == ZSTD_isError(hr) && (gr == 0) == (hr == 0) && ho.pos == og.pos &&
                          hi.pos == ig.pos &&
                          (ho.pos <= o.pos || !std::memcmp(hs->shadow.data() + o.pos, reinterpret_cast<const void*>(o.ptr + o.pos), ho.pos - o.pos));
        if (!same) {
            S.mismatches.fetch_add(1, std::memory_order_relaxed);
            if (!hs->mismatch_logged) {
                hs->mismatch_logged = true;
                NXLOG_W("zstd", "check: host and guest differ: guest %s (in %llu/%llu, out %llu/%llu), host %s (in %zu, out %zu)",
                        ZSTD_isError(gr) ? ZSTD_getErrorName(gr) : std::to_string(gr).c_str(), (unsigned long long)ig.pos,
                        (unsigned long long)ig.size, (unsigned long long)og.pos, (unsigned long long)og.size,
                        ZSTD_isError(hr) ? ZSTD_getErrorName(hr) : std::to_string(hr).c_str(), hi.pos, ho.pos);
            }
        }
        if (ZSTD_isError(gr)) note_error(gr, "guest (check)");
        c->x[0] = static_cast<uint64_t>(gr);   // the game keeps the guest's result
        return 1;
    }

    ZSTD_outBuffer ho{reinterpret_cast<void*>(o.ptr), static_cast<size_t>(o.size), static_cast<size_t>(o.pos)};
    ZSTD_inBuffer hi{reinterpret_cast<const void*>(i.ptr), static_cast<size_t>(i.size), static_cast<size_t>(i.pos)};
    const uint64_t t0 = nxrt::ft::now_ns();
    const size_t r = ZSTD_decompressStream(hs->ds, &ho, &hi);
    S.ns.fetch_add(nxrt::ft::now_ns() - t0, std::memory_order_relaxed);
    S.calls.fetch_add(1, std::memory_order_relaxed);
    S.in.fetch_add(hi.pos - i.pos, std::memory_order_relaxed);
    S.out.fetch_add(ho.pos - o.pos, std::memory_order_relaxed);
    // pos is all the guest's ZSTD_decompressStream writes back (the struct's ptr and size stay as the caller set them).
    const uint64_t opos = ho.pos, ipos = hi.pos;
    std::memcpy(reinterpret_cast<void*>(out_p + 16), &opos, 8);
    std::memcpy(reinterpret_cast<void*>(in_p + 16), &ipos, 8);
    if (ZSTD_isError(r)) note_error(r, "host");
    c->x[0] = static_cast<uint64_t>(r);
    return 1;
}

bool words_at(uint64_t addr, std::initializer_list<uint32_t> want) {
    if (!nxrt::mem::is_mapped(addr, want.size() * 4)) return false;
    const auto* p = reinterpret_cast<const uint32_t*>(addr);
    for (uint32_t w : want)
        if (*p++ != w) return false;
    return true;
}

}  // namespace

// Called from xc3_boot.cpp once main is mapped and its lifted functions are registered.
void xc3_arm_host_zstd(uint64_t main_base) {
    std::string v = nxrt::config_get_str("xc3", "host_zstd", "0");
    for (auto& ch : v) ch = static_cast<char>(std::tolower(static_cast<unsigned char>(ch)));
    if (v == "guest") g_mode = Mode::Guest;
    else if (v == "check") g_mode = Mode::Check;
    else if (v == "0" || v == "false" || v == "off" || v == "no") g_mode = Mode::Off;
    else if (v == "1" || v == "true" || v == "on" || v == "yes" || v == "host") g_mode = Mode::Host;
    else g_mode = Mode::Off;
    if (g_mode == Mode::Off) {
        NXLOG_I("zstd", "host_zstd = %s: the game's zstd streams decode in the lifted guest code (1 = host libzstd)", v.c_str());
        return;
    }
    // The 3.0.0 code at the three entries (the prologue and the constants that identify each function).
    const bool is_300 =
        words_at(main_base + kCreateOff, {0xd503237f, 0xd10143ff, 0xa9027bfd, 0xf9001bf5}) &&
        words_at(main_base + 0x145c700, {0x528e3f00, 0x910023e1, 0xa900d3f3, 0x72a00040}) &&
        words_at(main_base + kFreeOff, {0xb4000560, 0xf978a408, 0xb4000068, 0x928007e0}) &&
        words_at(main_base + kStreamOff, {0xa940c051, 0xeb100228, 0x54000062, 0x928008e0}) &&
        words_at(main_base + 0x145c888, {0x928008a0});
    g_guest_create = nxrt::fn_lookup(main_base + kCreateOff);
    g_guest_free = nxrt::fn_lookup(main_base + kFreeOff);
    g_guest_stream = nxrt::fn_lookup(main_base + kStreamOff);
    if (!is_300 || !g_guest_create || !g_guest_free || !g_guest_stream) {
        NXLOG_W("zstd", "host_zstd: main+0x%llx/0x%llx/0x%llx are not the 3.0.0 zstd stream functions; the guest decoder stays",
                (unsigned long long)kCreateOff, (unsigned long long)kFreeOff, (unsigned long long)kStreamOff);
        g_mode = Mode::Off;
        return;
    }
    nxrt::hook_add_entry(main_base + kCreateOff, hook_create);
    nxrt::hook_add_entry(main_base + kFreeOff, hook_free);
    nxrt::hook_add_entry(main_base + kStreamOff, hook_stream);
    NXLOG_I("zstd", "host_zstd = %s: ZSTD_createDStream_advanced/freeDStream/decompressStream at main+0x%llx/0x%llx/0x%llx "
            "on libzstd %s (entry hooks: they fire only in a lift with these sites in sites-main.txt)",
            mode_name(), (unsigned long long)kCreateOff, (unsigned long long)kFreeOff, (unsigned long long)kStreamOff,
            ZSTD_versionString());
}
