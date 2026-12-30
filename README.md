# firmguard

SVD-driven header audit, MMIO regression guard and firmware SBOM exporter. Pure software, runs in CI, no board required.

## Problem

MCU vendors ship a PDF reference manual and an XML register description (SVD) separately. Firmware headers are hand-written and drift from the SVD. The resulting faults compile cleanly:

- writing a peripheral register before its RCC clock enable bit is set (silent no-op)
- read-modify-write (`|=`) on a write-1-to-clear register (wipes unrelated pending flags)
- wrong register offsets, field positions, or masks in hand-written headers

`firmguard` turns all three into CI failures with exact register addresses.

## Commands

```sh
python firmguard.py audit <chip.svd> <customer_header.h> [--json] [--unknown]
python firmguard.py check <chip.svd> <src.c> [more.c ...] [--include DIR] [--entry FUNC] [--expect-fail]
python firmguard.py gen <chip.svd> --out reg_map.h --meta fg_meta.inc
python firmguard.py diff <old.svd> <new.svd> [--fail-on-change]
python firmguard.py sbom <firmware.elf> [linker.map] --out sbom.json
python firmguard.py rules <chip.svd> [--rule-pack pack.json]
```

Observed on `examples/stm32f407_subset.svd` (exact values extracted from ST `STM32F40x.svd` v1.5):

```text
$ python firmguard.py audit examples/stm32f407_subset.svd examples/customer_header.h
[MISMATCH] GPIOA_BSRR_OFFSET expected=0x18 found=0x1C
[MISMATCH] RCC_AHB1ENR_GPIOAEN expected=0 found=1
[MISMATCH] GPIOA_BSRR_BS5_Pos expected=5 found=4
[MISMATCH] GPIOA_BSRR_BS5_Msk expected=0x00000020 found=0x00000010
[UNKNOWN] GPIOA_BOGUS_REG expected= found=0x00000008

$ python firmguard.py audit examples/stm32f407_subset.svd examples/good_header.h
[PASS] header matches SVD

$ python firmguard.py audit examples/stm32f407_subset.svd examples/customer_header.h --unknown
[MISMATCH] GPIOA_BSRR_OFFSET expected=0x18 found=0x1C
[MISMATCH] RCC_AHB1ENR_GPIOAEN expected=0 found=1
[MISMATCH] GPIOA_BSRR_BS5_Pos expected=5 found=4
[MISMATCH] GPIOA_BSRR_BS5_Msk expected=0x00000020 found=0x00000010
[UNKNOWN] GPIOA_BOGUS_REG expected=- found=0x40020020

$ python firmguard.py check examples/stm32f407_subset.svd examples/buggy.c --expect-fail
[FAIL] WRITE GPIOA_BSRR @0x40020018 while RCC_AHB1ENR_GPIOAEN=0
[FAIL] W1C RMW EXTI_PR @0x40013C14: write-back 0x00000005 clears pending bits
[PASS] arm-none-eabi-gcc -std=c11 -mcpu=cortex-m4 -mthumb -Wall -Wextra -Werror -c

$ python firmguard.py check examples/stm32f407_subset.svd examples/fixed.c
[PASS] mmio rules clean
[PASS] arm-none-eabi-gcc -std=c11 -mcpu=cortex-m4 -mthumb -Wall -Wextra -Werror -c
```

Verified against the full 1.89 MB ST `STM32F40x.svd` (73 peripherals, alternate-register unions, bare-hex reset values, 51 clock gates derived directly from RCC enable fields).

## How it works

1. `fg_svd.py` parses CMSIS-SVD (hex `baseAddress`/`addressOffset`/`resetValue`, decimal bit fields, `dim` expansion, `lsb`/`msb`).
2. `fg_audit.py` parses a customer's hand-written header (`#define` expressions, CMSIS `PER_TypeDef` structs, `PER_REG_OFFSET`, absolute/relative MMIO casts, `_Pos`/`_Msk`/single-bit macros) with a safe AST expression evaluator and reports exact mismatches against the SVD. Default mode reports high-confidence mismatches only; `--unknown` additionally lists register/base definitions absent from the SVD (informational — vendor headers often define sub-peripheral bases such as `DMA1_Stream0_BASE`). Verified clean on the official `stm32f407xx.h` against the full `STM32F40x.svd`.
3. `fg_packs.py` derives RCC clock gates from the SVD's own `AHB*ENR`/`APB*ENR` fields — no hardcoded guesses. `fg_rules.py` supplies W1C bit masks (SVD 1.3 does not encode them) and test presets. `--rule-pack pack.json` overlays verified W1C masks/presets/gates on top of the derived rules; `rules` dumps the active set for review.
4. `fg_gen.py` emits dual-mode `reg_map.h`: C11 structs with padding, `_Static_assert` on every offset, field `POS`/`MSK`/`VAL` macros; C++17 `fg_reg_t` objects with address-initialised members and `=`/`|=`/`&=`/`^=` overloads.
5. `fg_mock.cpp` preloads SVD reset values and presets, then enforces clock-gate and W1C RMW rules on every read/write.
6. `fg_check.py` compiles one or more sources + mock as C++17 for the host run (with `main()` or `--entry FUNC`), and every source as C11 with `arm-none-eabi-gcc` for the production compile gate.
7. `fg_diff.py` reports offset/size/reset/field drift between SVD revisions; `fg_sbom.py` parses ELF32/64 and linker `.map` with the standard library only and emits CycloneDX 1.5 JSON.

## Layout

| Path | Role |
|---|---|
| `firmguard.py` | CLI (`audit`, `check`, `gen`, `diff`, `sbom`) |
| `fg_svd.py`, `fg_gen.py`, `fg_rules.py`, `fg_packs.py` | SVD parsing, header generation, rule packs |
| `fg_audit.py` | Customer header drift audit |
| `fg_check.py`, `fg_mock.cpp` | Multi-source host harness and MMIO rules |
| `fg_diff.py`, `fg_sbom.py` | Drift report and CycloneDX export |
| `examples/` | STM32F407 SVD subset, headers, buggy/fixed/split firmware |
| `examples/stm32f4_rules.json` | Auditable W1C rule-pack template |
| `tests/test_firmguard.py` | 17 tests |
| `action.yml` | Composite GitHub Action for customer repos |
| `.github/workflows/ci.yml` | Verification gate |

## Verification

```sh
python -m py_compile firmguard.py fg_svd.py fg_gen.py fg_rules.py fg_packs.py fg_check.py fg_audit.py fg_diff.py fg_sbom.py
python -m pytest -q
gcc -std=c11 -Wall -Wextra -Werror -fsyntax-only reg_map.h
```

## Boundaries

Does not flash boards or replace the datasheet. W1C bit masks are an explicit per-family rule pack (only `EXTI_PR` verified so far), not inferred from SVD XML. Clock-gate detection is dynamic on paths the supplied test harness executes.
