// SPDX-License-Identifier: GPL-3.0-or-later
// Xenoblade Chronicles 3 - Switch 2 Edition, the core part of the game module: the data part plus the title facts.
// Needs the runtime library, not the graphics one.
#include "xc3ns2_game.h"

#include "nxrt/services.h"

namespace nxrt::games::xc3ns2 {

namespace {

// Read from the dump's main.npdm (META): process "Application", main thread stack 0x100000 (1 MiB, at 0x1C), main thread
// priority 0x2C = 44 on core 0, SystemResourceSize 0x6000000 (96 MiB, which switches the SDK's virtual address memory
// manager on; the launch environment sets the same value as Xenoblade DE does). control.nacp: user account save
// 0x1400000 with a 0xA00000 journal, no device save, display version 3.0.0.
void title_defaults(services::TitleProfile& p) {
    p.program_id = data_info().program_id;
    p.name = data_info().title;
    p.display_version = data_info().version;
    p.supported_languages = data_info().languages;
    p.account_save_size = 0x1400000;
    p.account_save_journal = 0xA00000;
    p.device_save_size = 0;
    p.device_save_journal = 0;
    p.main_thread_stack = 0x100000;
    p.main_thread_priority = 44;
    p.main_thread_core = 0;
    p.system_resource_size = 0x6000000;
    p.firmware = "20.0.0";                     // TODO: confirm from the SDK tags / boot log
    p.user_nickname = "Player";
    p.user_uid_hi = 0x0000000000000001ull;
    p.user_uid_lo = 0x5843334e53325263ull;     // "XC3NS2Rc"
}

}  // namespace

const game::Info& core_info() {
    static const game::Info info = [] {
        game::Info g = data_info();
        g.title_defaults = &title_defaults;
        // The game's movies are .webm and its movie player takes movie::VideoDecoder from its movie module; the host
        // one (media/movie_vdec.cpp) hands it CPU frames. Same engine and sdk as Xenoblade DE, so the same flag.
        g.movie_video_decoder = true;
        return g;
    }();
    return info;
}

}  // namespace nxrt::games::xc3ns2

void nxrt_register_game_xc3ns2_core() { nxrt::game::set_current(&nxrt::games::xc3ns2::core_info()); }
