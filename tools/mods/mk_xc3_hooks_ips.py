"""Write an IPS32 for XC3 NS2 3.0.0 Engine Hooks + Dynamic Ultrawide:
  1. Canvas fix (main+0x1174540..0x1174550) -> keeps layout manager canvas at 1920x1080.
  2. Dynamic uifit world-to-screen projection (main+0x649274, +0x7be244, +0x8c2544 via
     cave_uifit, and main+0x1467970..0x146798c in-place) -> reads dynamic inv_k from
     [kPatchPage+0x68], working at any aspect ratio (16:9, 21:9, 32:9) via nxrt.ini.
     (Resolution table at main+0x14eab3c is patched dynamically in RAM by xc3_boot.cpp
      from [xc3] uw_frame with mod-4 TSSAO-safe rounding.)
  3. Scene repeated-shrink bug fix (main+0xfed180: ldp [x8,#0x18] -> ldp [x8,#0x28]).
  4. Loose romfs/ mod archive bypass (ml::DevFileArchiver::getFileInfo at main+0x144ca7c
     & +0x144ca84 -> bl kPatchPage+0xf20) so loose files under mods/*/romfs/ override
     bf3.arh / bf3_dlc*.arh without Skyline plugins or archive repacking.
  5. Real-time frame step (>60 fps), menu animation speed scaling, limiter bypass, and
     event-player cutscene guard:
       - Frame step update: main+0x10cc0, +0x10cd0, +0x10ce0
       - Main-loop limiter: main+0x1443334
       - Layout manager rate (all 13 menu/HUD sites): main+0x1149630, +0x1149668, +0x114966c
       - EventPlayer fiber loops: main+0x397688, +0x395f1c, +0x399d30
  6. Ether Channel 9th-orb crash fix (main+0x521d90 -> bl kPatchPage+0xf10,
     main+0x521da8 -> bl 0x3920a0 move-assign, main+0x521ddc -> capped increment).

Usage: mk_uw_ips.py <out.ips> [--verify <ns2_main.bin>]
"""
import struct, sys

PATCH_PAGE    = 0x07f00000
ORBS_HOOK     = PATCH_PAGE + 0xf10
MOD_ARCH_HOOK = PATCH_PAGE + 0xf20

def enc_b(pc: int, tgt: int) -> int:
    imm = (tgt - pc) // 4
    assert -(1 << 25) <= imm < (1 << 25), f"b out of range: {hex(pc)} -> {hex(tgt)}"
    return 0x14000000 | (imm & 0x03ffffff)

def enc_bl(pc: int, tgt: int) -> int:
    imm = (tgt - pc) // 4
    assert -(1 << 25) <= imm < (1 << 25), f"bl out of range: {hex(pc)} -> {hex(tgt)}"
    return 0x94000000 | (imm & 0x03ffffff)

def enc_adrp(pc: int, target_page: int, rd: int) -> int:
    assert (target_page & 0xfff) == 0
    delta = (target_page >> 12) - (pc >> 12)
    assert -(1 << 20) <= delta < (1 << 20), f"adrp out of range: {hex(pc)} -> {hex(target_page)}"
    u = delta & 0x1fffff
    immlo = u & 3
    immhi = (u >> 2) & 0x7ffff
    return 0x90000000 | (immlo << 29) | (immhi << 5) | (rd & 31)

def make_ips32(hunks: list[tuple[int, bytes]]) -> bytes:
    parts = [b"IPS32"]
    for va, payload in sorted(hunks):
        assert len(payload) <= 0xffff
        parts.append(struct.pack(">I", va + 0x100))
        parts.append(struct.pack(">H", len(payload)))
        parts.append(payload)
    parts.append(b"EEOF")
    return b"".join(parts)

def build_hunks() -> list[tuple[int, bytes]]:
    hunks: list[tuple[int, bytes]] = []

    # ---- Code caves in unused .text padding (0x1494c00..0x1494cc0, past Unburger max 0x1494ba0) ----
    CAVE_UIFIT      = 0x1494c00  # 4 insns: s9 = s8 - s0 * [PATCH_PAGE + 0x68]
    CAVE_RT_FPS     = 0x1494c10  # 4 insns: [PATCH_PAGE + 0x70] = x19; w8 = [PATCH_PAGE + 0x08]
    CAVE_RT_STEP    = 0x1494c20  # 3 insns: s1 = [PATCH_PAGE + 0x04]  (preserves w8!)
    CAVE_RT_MEAS    = 0x1494c30  # 3 insns: s0 = [PATCH_PAGE + 0x04]
    CAVE_RT_LIMITER = 0x1494c40  # 5 insns: w8 = w8 | w9 | [PATCH_PAGE + 0x0c]
    CAVE_MENU_STEP1 = 0x1494c60  # 5 insns: s0 = (float)[PATCH_PAGE + 0x08]; s1 = [PATCH_PAGE + 0x04]
    CAVE_EVENT_X20  = 0x1494c80  # 4 insns: [PATCH_PAGE + 0x78] = x20; x8 = [x20 + 0x68]
    CAVE_EVENT_X19  = 0x1494c90  # 4 insns: [PATCH_PAGE + 0x78] = x19; x8 = [x19 + 0x68]
    CAVE_ORBS_INC   = 0x1494ca0  # 3 insns: x8 = (x8 - (x8 >> 3)) + 1

    RET = 0xd65f03c0

    hunks.append((CAVE_UIFIT, struct.pack(
        "<IIII",
        enc_adrp(CAVE_UIFIT, PATCH_PAGE, 8),
        0xbd40690a,  # ldr   s10, [x8, #0x68]
        0x1f0aa009,  # fmsub s9, s0, s10, s8
        RET,
    )))

    hunks.append((CAVE_RT_FPS, struct.pack(
        "<IIII",
        enc_adrp(CAVE_RT_FPS, PATCH_PAGE, 8),
        0xf9003913,  # str x19, [x8, #0x70]
        0xb9400908,  # ldr w8,  [x8, #0x08]
        RET,
    )))

    hunks.append((CAVE_RT_STEP, struct.pack(
        "<III",
        enc_adrp(CAVE_RT_STEP, PATCH_PAGE, 9),
        0xbd400521,  # ldr s1, [x9, #0x04]
        RET,
    )))

    hunks.append((CAVE_RT_MEAS, struct.pack(
        "<III",
        enc_adrp(CAVE_RT_MEAS, PATCH_PAGE, 8),
        0xbd400500,  # ldr s0, [x8, #0x04]
        RET,
    )))

    hunks.append((CAVE_RT_LIMITER, struct.pack(
        "<IIIII",
        0x2a090108,  # orr  w8, w8, w9
        enc_adrp(CAVE_RT_LIMITER + 4, PATCH_PAGE, 10),
        0xb9400d4a,  # ldr  w10, [x10, #0x0c]
        0x2a0a0108,  # orr  w8, w8, w10
        RET,
    )))

    hunks.append((CAVE_MENU_STEP1, struct.pack(
        "<IIIII",
        enc_adrp(CAVE_MENU_STEP1, PATCH_PAGE, 8),
        0xb9400909,  # ldr   w9, [x8, #0x08]
        0x1e220120,  # scvtf s0, w9
        0xbd400501,  # ldr   s1, [x8, #0x04]
        RET,
    )))

    hunks.append((CAVE_EVENT_X20, struct.pack(
        "<IIII",
        enc_adrp(CAVE_EVENT_X20, PATCH_PAGE, 9),
        0xf9003d34,  # str x20, [x9, #0x78]
        0xf9403688,  # ldr x8,  [x20, #0x68]
        RET,
    )))

    hunks.append((CAVE_EVENT_X19, struct.pack(
        "<IIII",
        enc_adrp(CAVE_EVENT_X19, PATCH_PAGE, 9),
        0xf9003d33,  # str x19, [x9, #0x78]
        0xf9403668,  # ldr x8,  [x19, #0x68]
        RET,
    )))

    hunks.append((CAVE_ORBS_INC, struct.pack(
        "<III",
        0xcb480d08,  # sub x8, x8, x8, lsr #3
        0x91000508,  # add x8, x8, #1
        RET,
    )))

    # ---- 1. Canvas fix: keep layout manager [x19,#0x7c0]=1920.0f and [x19,#0x7cc]=1080.0f ----
    hunks.append((0x1174540, struct.pack("<II", 0x1e204060, 0xbd480a61)))  # fmov s0, s3; ldr s1, [x19, #0x808]
    hunks.append((0x117454c, struct.pack("<II", 0xd503201f, 0xd503201f)))  # nop; nop

    # ---- 2. Dynamic uifit world-projection spread (reads [PATCH_PAGE + 0x68], 1.0f at 16:9) ----
    for site in (0x649274, 0x7be244, 0x8c2544):
        hunks.append((site, struct.pack("<I", enc_bl(site, CAVE_UIFIT))))
    # Talk-bubble / field-icon projection (leaf function, in-place)
    hunks.append((0x1467970, struct.pack(
        "<III",
        enc_adrp(0x1467970, PATCH_PAGE, 9),
        0xbd406925,  # ldr s5, [x9, #0x68]
        0xbd420143,  # ldr s3, [x10, #0x200]
    )))
    hunks.append((0x146798c, struct.pack("<I", 0x1f058021)))  # fmsub s1, s1, s5, s0

    # ---- 3. Scene repeated-shrink bug fix: multiply frame size [x8,#0x28] instead of [x8,#0x18] ----
    hunks.append((0xfed180, struct.pack("<I", 0x2d450500)))  # ldp s0, s1, [x8, #0x28]

    # ---- 4. Loose romfs/ mod archive bypass (ml::DevFileArchiver::getFileInfo) ----
    hunks.append((0x144ca7c, struct.pack("<I", enc_bl(0x144ca7c, MOD_ARCH_HOOK))))
    hunks.append((0x144ca84, struct.pack("<I", enc_b(0x144ca84, 0x144ca9c))))

    # ---- 5. Real-time frame step (>60 fps), menu speed, limiter bypass, and cutscene event guard ----
    hunks.append((0x10cc0, struct.pack("<I", enc_bl(0x10cc0, CAVE_RT_FPS))))
    hunks.append((0x10cd0, struct.pack("<I", enc_bl(0x10cd0, CAVE_RT_STEP))))
    hunks.append((0x10ce0, struct.pack("<I", enc_bl(0x10ce0, CAVE_RT_MEAS))))
    hunks.append((0x1443334, struct.pack("<I", enc_bl(0x1443334, CAVE_RT_LIMITER))))
    # Layout manager rate update (drives all 13 menu/HUD animation sites)
    hunks.append((0x1149630, struct.pack("<I", enc_bl(0x1149630, CAVE_MENU_STEP1))))
    hunks.append((0x1149668, struct.pack("<II", enc_bl(0x1149668, CAVE_RT_STEP), enc_b(0x114966c, 0x11496a0))))
    # EventPlayer fiber loops (signal cutscene guard)
    hunks.append((0x397688, struct.pack("<I", enc_bl(0x397688, CAVE_EVENT_X20))))
    hunks.append((0x395f1c, struct.pack("<I", enc_bl(0x395f1c, CAVE_EVENT_X19))))
    hunks.append((0x399d30, struct.pack("<I", enc_bl(0x399d30, CAVE_EVENT_X19))))

    # ---- 6. Ether Channel 9th-orb crash fix ----
    hunks.append((0x521d90, struct.pack("<I", enc_bl(0x521d90, ORBS_HOOK))))
    hunks.append((0x521da8, struct.pack("<I", enc_bl(0x521da8, 0x3920a0))))  # move-assign (releases old handle)
    hunks.append((0x521ddc, struct.pack("<I", enc_bl(0x521ddc, CAVE_ORBS_INC))))

    return hunks

# Original 3.0.0 words for sanity-checking before applying
EXPECTED_ORIG = {
    0x10cc0:   0x1ac00d08,  # sdiv w8, w8, w0
    0x10cd0:   0x1e201821,  # fdiv s1, s1, s0
    0x10ce0:   0x9451ab38,  # bl 0x147b9c0
    0x395f1c:  0xf9403668,  # ldr x8, [x19, #0x68]
    0x397688:  0xf9403688,  # ldr x8, [x20, #0x68]
    0x399d30:  0xf9403668,  # ldr x8, [x19, #0x68]
    0x521d90:  0xf940ca68,  # ldr x8, [x19, #0x190]
    0x521da8:  0x97f9c0a6,  # bl 0x392040
    0x521ddc:  0x91000508,  # add x8, x8, #1
    0x649274:  0x1e203909,  # fsub s9, s8, s0
    0x7be244:  0x1e203909,  # fsub s9, s8, s0
    0x8c2544:  0x1e203909,  # fsub s9, s8, s0
    0xfed180:  0x2d430500,  # ldp s0, s1, [x8, #0x18]
    0x1149630: 0x1e201901,  # fdiv s1, s8, s0
    0x1149668: 0x940cc8d6,  # bl 0x147b9c0
    0x1443334: 0x2a090108,  # orr w8, w8, w9
    0x144ca7c: 0x8b080ef8,  # add x24, x23, x8, lsl #3
    0x144ca84: 0x14000008,  # b 0x144caa4
}

def main():
    out = sys.argv[1]
    if len(sys.argv) >= 4 and sys.argv[2] == "--verify":
        img = open(sys.argv[3], "rb").read()
        for va, exp in sorted(EXPECTED_ORIG.items()):
            got = struct.unpack_from("<I", img, va)[0]
            assert got == exp, f"mismatch at 0x{va:x}: got 0x{got:08x}, expected 0x{exp:08x}"
        print(f"verified all {len(EXPECTED_ORIG)} original 3.0.0 instruction words OK")

    hunks = build_hunks()
    ips = make_ips32(hunks)
    open(out, "wb").write(ips)
    print(f"wrote {out} ({len(ips)} bytes, {len(hunks)} hunks)")

if __name__ == "__main__":
    main()
