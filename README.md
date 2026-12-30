# firmguard

SVD-driven MMIO regression guard and firmware SBOM exporter. Pure software, runs in CI, no board required.

## Problem

MCU vendors ship a PDF reference manual and an XML register description (SVD) separately. Firmware headers are hand-written and drift from the SVD. The resulting faults compile cleanly:

- writing a peripheral register before its RCC clock enable bit is set (silent no-op)
- read-modify-write (`|=`) on a write-1-to-clear register (clears unrelated pending flags)

`firmguard` converts both into CI failures with exact register addresses.

## Commands

```sh
python firmguard.py gen <chip.svd> --out reg_map.h --meta fg_meta.inc
python firmguard.py check <chip.svd> <firmware.c> [--expect-fail] [--subset RCC GPIOA EXTI]
python firmguard.py diff <old.svd> <new.svd> [--fail-on-change]
python firmguard.py sbom <firmware.elf> [linker.map] --out sbom.json
```

Observed on `examples/stm32f407_subset.svd` (exact values extracted from ST `STM32F40x.svd` v1.5):

```text
$ python firmguard.py check examples/stm32f407_subset.svd examples/buggy.c --expect-fail
[FAIL] WRITE GPIOA_BSRR @0x40020018 while RCC_AHB1ENR_GPIOAEN=0
[FAIL] W1C RMW EXTI_PR @0x40013C14: write-back 0x00000005 clears pending bits
[PASS] arm-none-eabi-gcc -std=c11 -mcpu=cortex-m4 -mthumb -Wall -Wextra -Werror -c

$ python firmguard.py check examples/stm32f407_subset.svd examples/fixed.c
[PASS] mmio rules clean
[PASS] arm-none-eabi-gcc -std=c11 -mcpu=cortex-m4 -mthumb -Wall -Wextra -Werror -c
```

Verified against the full 1.89 MB ST `STM32F40x.svd` as well (68 peripherals, alternate-register unions, bare-hex reset values).

## How it works

1. `fg_svd.py` parses CMSIS-SVD (hex `baseAddress`/`addressOffset`/`resetValue`, decimal bit fields, `dim` expansion, `lsb`/`msb`).
2. `fg_gen.py` emits dual-mode `reg_map.h`: C11 structs with padding, `_Static_assert` on every offset, field `POS`/`MSK`/`VAL` macros; C++17 `fg_reg_t` objects with address-initialised members and `=`/`|=`/`&=`/`^=` overloads.
3. `fg_rules.py` supplies semantics SVD 1.3 does not encode: W1C registers and RCC clock gates by peripheral.
4. `fg_mock.cpp` preloads SVD reset values and presets, then enforces clock-gate and W1C RMW rules on every read/write.
5. `fg_check.py` compiles firmware + mock as C++17 for the host run, and the same source as C11 with `arm-none-eabi-gcc` for the production compile gate.
6. `fg_diff.py` reports offset/size/reset/field drift between SVD revisions and exits non-zero on breaking changes.
7. `fg_sbom.py` parses ELF32/ELF64 section headers and symbol tables with the standard library only, combines with linker `.map`, and emits CycloneDX 1.5 JSON.

## Layout

| Path | Role |
|---|---|
| `firmguard.py` | CLI (`gen`, `check`, `diff`, `sbom`) |
| `fg_svd.py`, `fg_gen.py`, `fg_rules.py` | SVD parsing, header generation, rule packs |
| `fg_check.py`, `fg_mock.cpp` | Host harness and MMIO rule enforcement |
| `fg_diff.py`, `fg_sbom.py` | Drift report and CycloneDX export |
| `examples/` | STM32F407 SVD subset, `buggy.c`, `fixed.c` |
| `tests/test_firmguard.py` | 9 tests |
| `action.yml` | Composite GitHub Action for customer repos |
| `.github/workflows/ci.yml` | Verification gate |

## Verification

```sh
python -m py_compile firmguard.py fg_svd.py fg_gen.py fg_rules.py fg_check.py fg_diff.py fg_sbom.py
python -m pytest -q
gcc -std=c11 -Wall -Wextra -Werror -fsyntax-only reg_map.h
```

## Boundaries

Does not flash boards, replace the datasheet, or certify generated register code (vendor SVDs can be wrong — `diff` and `check` surface mismatches for human sign-off). W1C and clock-gate rules are explicit per-family rule packs, not inferred from SVD XML.
