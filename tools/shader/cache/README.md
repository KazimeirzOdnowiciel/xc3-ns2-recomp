# shader-cache

The tools that build the shader cache from **your own** game files.

The cache cannot be shipped. Every entry is SPIR-V translated from the game's own shaders, so it is a derivative work;
this repository carries the tools and nothing else. You run them against your own RomFS and the result stays on your
machine.

## Where the shaders are

The game keeps its shaders in two places: the plain containers (`monolib/shader/*.wishp` and `ndsr.pck`) and groups
embedded in ordinary resource files (`.wismt`, `.wilay`, `.wimdo`, `.wiefb`, `.wismda`, ...), often inside zlib or zstd
`xbc1` records. The base RomFS and the add-on RomFS both hold some.

## The flow

```powershell
# 1. extract every shader block (about 28.8k distinct blocks and 18.1k paired programs, every shader a play test asked for)
python tools/shader/cache/extract_xc3.py --romfs <romfs> --romfs <dlc romfs> --out <blocks>

# 2. translate with the Ryujinx translator harness, validate with spirv-val, install the cache
python tools/shader/cache/build_cache.py --blocks <blocks> --cache <spirv> `
    --harness <spirv_harness.exe> --jobs 10
```

- `extract_xc3.py` walks the files of one or more RomFS trees, inflates every `xbc1` stream and hands each blob to
  `extract_embedded.parse_record`, which knows the group layouts. It writes `code_<id>.bin` / `ctrl_<id>.bin` pairs and
  `manifest.tsv`. A block's id is the first 16 hex digits of the SHA-1 of its code, the id the runtime asks the cache
  for. Pass `--known <results.tsv or folder>` to check how many blocks a real session asked for were found.
- `build_cache.py` translates only what the cache is missing and writes the `.spv` files plus a `results.tsv`.
  `--dry-run` reports the plan, `--json` emits one object per step. Exit codes: 0 ok, 2 bad arguments, 3 input
  mismatch, 4 missing dependency, 5 a step failed.

In a source checkout the harness is built from `third_party/fefw-recomp/tools/shaders/harness`; a package ships it as
`tools/spirv_harness`. The setup runs both steps for you.

## What is left over

The blocks of the files cover every shader a play test asked for (28.8k blocks; the last two, the auto-exposure histogram
compute shaders, need the translator's `SURED` support). A block that exists in no file is still possible, so the game
dumps what it misses (`NXRT_NVN_DUMP_MISSING`; the setup's headless prefill sets it, and the launcher sets it for every
session as `<install>/work/missing`) and the next Set up translates it into the cache and empties the folder. The
translator rejects a few misaligned slices; that is harmless.

## The embedded group format

Most groups are HCPS containers: a header whose `SLCT` tables name, for each group, its control section and its code area.
Reading those tables is the only exact way: the padding between two `SLCT` code areas looks like code, and a contiguous
scan drifts across it and labels a block with the stage of its neighbour. The Firehawk `.wipac` / `.wiefxa` archives
(`ARC\0`) hold standalone blocks and `cmp\0zlib` / `cmp\0zstd` streams of blocks. Anything left follows the older layout:

```
control sections first, contiguous, 0xd8 apart
code areas follow at  code_base = round_up(last control + 0xd8, 0x1000)
each block at the previous one rounded up to 0x100
```

An `xbc1` record starts with the magic `xbc1`, the kind at `+0x04` (1 = zlib, 3 = zstd), the uncompressed size at `+0x08`,
the compressed size at `+0x0c`, a NUL-terminated name at `+0x14` and the payload at `+0x30`.

The `results.tsv` header must come from the harness, never from a hardcoded string: the runtime locates the resource
records by looking for a column named `resources` (`parse_results_tsv` in `nvn_shaders.cpp`), so a cache written under
any other header loses every shader's descriptor bindings and the scene renders flat.

## Files

| file | what |
|---|---|
| `extract_xc3.py` | the extractor for this game (RomFS to blocks) |
| `extract_embedded.py` | the group and NDSR container parser `extract_xc3.py` uses |
| `build_cache.py` | translate and install |
| `pack.py` | the optional preload pack builder |
| `ard_index.py` | an older archive scanner from the fork; the XC1 DE flow does not use it |

## Platform

The tools are plain Python with no Windows calls, and the shader harness is .NET with explicit
`OperatingSystem.IsWindows()` branches, so the shader pipeline itself is not Windows-bound. The runtime build is.
