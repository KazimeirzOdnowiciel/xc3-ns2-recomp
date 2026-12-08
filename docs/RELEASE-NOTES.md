# Release notes

## 0.0.1 – first public release (release candidate)

- One input: your own *Xenoblade Chronicles 3 – Nintendo Switch 2 Edition* `.nup` (v3.0.0). The
  launcher extracts the ExeFS and the add-on contents, recompiles the game for this PC, translates the
  game's shaders and starts it. Nothing derived from the game ships in this package.
- 60 fps target, window or fullscreen, TAAU / AMD FSR 3 / NVIDIA DLSS upscaling (`F1` settings overlay, `F10` FPS
  counter). The launcher downloads the AMD FSR 3 (and NVIDIA DLSS) packages from Settings > Upscaler.
- Keyboard + mouse and gamepad. F1 > Controls > "Confirm button" swaps A and B on the pad.
- The 3D pass follows `Render quality` in `F1`. It starts at `Native` (the game's own dynamic resolution); on a laptop-class
  NVIDIA card pick **Quality** (the 3D pass renders at 1280x720 and holds 60 fps).
- AMD graphics cards: a pass that reads its own colour target takes a snapshot copy instead of reading it in place
  (`[nvn] feedback_loop_hw`, automatic: off on AMD, on elsewhere), because the in-place read made shadows on walls
  unstable in the opening on an RX 9070 XT.
- The game log counts the shaders the cache lacked in the run ("N missing so far this run").
- Game pipelines are built as the game meets them, so the first fights and new effects can stutter for a moment. A
  list of the pipelines of the opening and first fights ships with the package and is built ahead at start-up; the
  game records the new ones it meets and builds them ahead on the next launch.
- Known issues: see [../TODO-XC3.md](../TODO-XC3.md) and [COMPATIBILITY.md](COMPATIBILITY.md). A few shaders exist
  in no game file; they are collected during setup and, if any is still missing, while you play (the cache is
  completed in the background on the next launch).
