# Compatibility

**Xenoblade Chronicles 3 - Nintendo Switch 2 Edition**, v3.0.0.

| | id |
|---|---|
| ExeFS package (what is lifted) | `040074F013262001` |
| add-on content: the game's data (required) | `010074F013263009` (about 27 GB) |
| add-on contents: DLC packs | `010074F013263001` to `010074F013263004` (about 5 GB) |

You need your own `.nup`. No game data is distributed here.

## Requirements

- Windows 10 or 11, x64.
- A GPU with Vulkan 1.3 and a current driver (the runtime needs `VK_EXT_external_memory_host`).
- About 16 GB of RAM recommended; the runtime's memory limit is 24 GB of virtual address space.
- About 60 GB of free disk: the `.nup` is read-only, extraction is about 33 GB, plus the build and caches.
- The add-on content must be in the `.nup`: the game mounts it as add-on index 9 and stops at boot without it.

The first setup takes a long time (extraction, lift, compile, shader translation).

## What works

- Boots to the title menu and plays. This is the current milestone state, not a completed playthrough.
- 60 fps target.
- Windowed and fullscreen.
- Upscalers: built-in TAAU (default), AMD FSR 3 (works; needs `amd_fidelityfx_loader_vk.dll` and
  `amd_fidelityfx_upscaler_vk.dll` in `upscalers\fsr3` beside the exe, which the launcher can download), and DLSS
  (`[dlss] upscaler` in `nxrt.ini`). `[upscale] render_quality` sets the internal resolution.
- ASTC textures are transcoded to BC7, because desktop GPUs do not support ASTC.
- F1 settings overlay, F10 FPS counter.
- Keyboard + mouse and gamepad, remappable through `controls.ini`.
- Shader cache: about 23k shader programs, about 89% extracted from the game files; the rest is collected during setup and while playing.

## Known issues

- **A few shaders exist in no file.** They are collected by a short headless run during setup and when the game exits,
  and translated for the next launch. A new area can render with gaps until you restart.
- **Some textures and cinematic effects may still look wrong.** These are not catalogued yet.
- **GPU coverage is thin.** Testing so far is limited; no per-vendor results are recorded yet. Vulkan driver faults and `VK_ERROR_DEVICE_LOST` are possible; see
  [TROUBLESHOOTING.md](TROUBLESHOOTING.md) for the switches to try.
- **Frame generation** options exist in the runtime but have not been validated for this game.
- **Stencil samplers on NVIDIA.** A float sampler reading a stencil plane (`VUID-vkCmdDrawIndexed-format-07753`) is
  undefined behaviour on NVIDIA. `tools/shader/patch_ds_samplers.py` retypes the affected samplers on your own cache
  from a log; see `tools/shader/PATCHES.md`.

The roadmap is in [../TODO-XC3.md](../TODO-XC3.md).
