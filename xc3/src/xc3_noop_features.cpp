// SPDX-License-Identifier: GPL-3.0-or-later
// No-op implementations of the Xenoblade Chronicles: Definitive Edition only features (nav overlay, party leader switching, button
// prompts, voice subtitles). They keep the exact API of the original modules so xc3_boot.cpp still compiles
// unchanged. Every function does nothing; the originals are archived in xc3/reference-xc3-only/ (not built).
// Replace each stub with a real XC1 DE implementation only once the game boots.
#include <cstdint>

#include "xc3_nav_overlay.h"
#include "xc3_party_overlay.h"
#include "xc3_party_switch.h"
#include "xc3_prompts.h"
#include "voice/xc3_voice_overlay.h"

namespace xc3::nav {
void init(uint64_t) {}
void shutdown() {}
void toggle() {}
void cycle_color() {}
bool enabled() { return false; }
void draw(const nxrt::gfx::HudCanvas&) {}
nxrt::gfx::PickerCallbacks make_picker_callbacks() { return {}; }
}  // namespace xc3::nav

namespace xc3::party {
void draw_overlay(const nxrt::gfx::HudCanvas&) {}
void arm_301(uint64_t) {}  // XC3's GameApplet/HUD hooks: wrong addresses for XC1 DE, never arm them
bool enabled() { return false; }
bool main_menu_open() { return false; }
void sync_enabled() {}
void request_cycle(CycleMode) {}
bool is_chord_ready() { return false; }
void set_pad_modifiers(bool, bool) {}
SwitchHudPreview switch_hud_preview() { return {}; }
}  // namespace xc3::party

namespace xc3::prompts {
void set_main_base(uint64_t) {}
void note_pad_kind(int) {}
bool is_active() { return false; }
bool swap_confirm_active() { return false; }
bool keyboard_style_active() { return false; }
void note_last_device(int) {}
void tick() {}
void shutdown() {}
}  // namespace xc3::prompts

namespace xc3::voice {
void init(uint64_t) {}
void shutdown() {}
void toggle() {}
void toggle_log() {}
void cycle_density() {}
bool enabled() { return false; }
bool debug_enabled() { return false; }
void trigger_mock(int) {}
void toggle_mock_combat_mode() {}
void draw(const nxrt::gfx::HudCanvas&) {}
}  // namespace xc3::voice
