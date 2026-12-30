import json
import os
import subprocess
import sys
import tempfile

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import fg_audit
import fg_check
import fg_diff
import fg_gen
import fg_packs
import fg_sbom
import fg_svd

SVD = os.path.join(ROOT, 'examples', 'stm32f407_subset.svd')
BUGGY = os.path.join(ROOT, 'examples', 'buggy.c')
FIXED = os.path.join(ROOT, 'examples', 'fixed.c')
CUSTOMER = os.path.join(ROOT, 'examples', 'customer_header.h')
GOOD = os.path.join(ROOT, 'examples', 'good_header.h')
SPLIT = [os.path.join(ROOT, 'examples', n) for n in
         ('split_clock.c', 'split_exti.c', 'app_main.c')]


# SVD

def test_svd_values():
    dev = fg_svd.load(SVD)
    pers = {p.name: p for p in dev.peripherals}
    rcc = {r.name: r for r in pers['RCC'].registers}
    gpioa = {r.name: r for r in pers['GPIOA'].registers}
    exti = {r.name: r for r in pers['EXTI'].registers}
    assert pers['RCC'].base == 0x40023800
    assert rcc['AHB1ENR'].offset == 0x30
    assert rcc['AHB1ENR'].reset == 0x00100000
    assert pers['GPIOA'].base == 0x40020000
    assert gpioa['BSRR'].offset == 0x18
    assert pers['EXTI'].base == 0x40013C00
    assert exti['PR'].offset == 0x14


# Header

def test_header_static_asserts():
    dev = fg_svd.load(SVD)
    text = fg_gen.header(dev)
    assert '_Static_assert(offsetof(GPIOA_TypeDef, BSRR) == 24U' in text
    assert '#define GPIOA_BSRR_BS5_MSK' in text
    assert '#define RCC_AHB1ENR_GPIOAEN_MSK' in text
    assert '#ifdef __cplusplus' in text


def test_derived_clock_gates():
    dev = fg_svd.load(SVD)
    gates = fg_packs.derive_clock_gates(dev)
    assert gates['GPIOA'] == ('RCC', 'AHB1ENR', 0, 'GPIOAEN')
    assert 'SYSCFG' not in gates


def test_rule_pack_json():
    dev = fg_svd.load(SVD)
    pack = os.path.join(ROOT, 'examples', 'stm32f4_rules.json')
    rules = fg_packs.load_rules(dev, pack)
    assert rules['w1c'][('EXTI', 'PR')] == 0x007FFFFF
    assert rules['gates']['GPIOA'] == ('RCC', 'AHB1ENR', 0, 'GPIOAEN')
    dump = json.loads(fg_packs.dump(rules))
    assert dump['w1c']['EXTI_PR'] == '0x007FFFFF'


def test_rule_pack_override(tmp_path):
    dev = fg_svd.load(SVD)
    pack = tmp_path / 'custom.json'
    pack.write_text('{"w1c": {"EXTI_PR": "0x000000FF"}}', encoding='utf-8')
    rules = fg_packs.load_rules(dev, str(pack))
    assert rules['w1c'][('EXTI', 'PR')] == 0x000000FF


def test_header_c_syntax(tmp_path):
    dev = fg_svd.load(SVD)
    h = tmp_path / 'reg_map.h'
    h.write_text(fg_gen.header(dev), encoding='utf-8')
    p = subprocess.run(['gcc', '-std=c11', '-Wall', '-Wextra', '-Werror',
                        '-fsyntax-only', str(h)], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr


# MMIO checks

def test_buggy_detects_clock_and_w1c():
    dev = fg_svd.load(SVD)
    res = fg_check.check(dev, BUGGY)
    assert res['host_rc'] == 1
    assert 'GPIOA_BSRR' in res['host_out'] and 'GPIOAEN' in res['host_out']
    assert 'W1C RMW' in res['host_out'] and 'EXTI_PR' in res['host_out']
    assert res['cross_rc'] == 0


def test_buggy_expect_fail_ok():
    dev = fg_svd.load(SVD)
    res = fg_check.check(dev, BUGGY, expect_fail=True)
    assert res['ok'] is True


def test_fixed_clean():
    dev = fg_svd.load(SVD)
    res = fg_check.check(dev, FIXED)
    assert res['host_rc'] == 0
    assert '[PASS] mmio rules clean' in res['host_out']
    assert res['ok'] is True


# Diff

def test_diff_identical():
    dev = fg_svd.load(SVD)
    assert fg_diff.compare(dev, dev) == []
    assert '[PASS] no drift' == fg_diff.report([])


def test_diff_detects_change(tmp_path):
    dev = fg_svd.load(SVD)
    changed = fg_svd.load(SVD)
    for p in changed.peripherals:
        if p.name == 'GPIOA':
            for r in p.registers:
                if r.name == 'BSRR':
                    r.offset = 0x1C
    changes = fg_diff.compare(dev, changed)
    assert ('CHANGED', 'OFFSET', 'GPIOA_BSRR', '0x18', '0x1c') in changes
    assert fg_diff.breaking(changes) is True


# SBOM

def test_sbom_from_arm_elf(tmp_path):
    dev = fg_svd.load(SVD)
    h = tmp_path / 'reg_map.h'
    h.write_text(fg_gen.header(dev), encoding='utf-8')
    obj = tmp_path / 'fixed.o'
    p = subprocess.run(['arm-none-eabi-gcc', '-std=c11', '-mcpu=cortex-m4', '-mthumb',
                        '-Wall', '-Wextra', '-Werror', '-c', FIXED,
                        '-I' + str(tmp_path), '-o', str(obj)],
                       capture_output=True, text=True)
    if p.returncode != 0:
        pytest.skip('arm-none-eabi-gcc not available')
    bom = fg_sbom.build(str(obj))
    assert bom['bomFormat'] == 'CycloneDX'
    assert bom['specVersion'] == '1.5'
    props = {x['name']: x['value'] for x in bom['metadata']['component']['properties']}
    assert 'section.text' in props and 'section.bss' in props
    assert int(props['undefined.symbols']) >= 1


# Audit

def test_audit_customer_header():
    dev = fg_svd.load(SVD)
    issues = fg_audit.audit(dev, CUSTOMER, unknown=True)
    got = {(i['kind'], i['name']) for i in issues}
    assert ('MISMATCH', 'GPIOA_BSRR_OFFSET') in got
    assert ('MISMATCH', 'RCC_AHB1ENR_GPIOAEN') in got
    assert ('MISMATCH', 'GPIOA_BSRR_BS5_Pos') in got
    assert ('MISMATCH', 'GPIOA_BSRR_BS5_Msk') in got
    assert ('UNKNOWN', 'GPIOA_BOGUS_REG') in got


def test_audit_good_header():
    dev = fg_svd.load(SVD)
    assert fg_audit.audit(dev, GOOD) == []
    assert fg_audit.report([]) == '[PASS] header matches SVD'


def test_audit_struct_offsets():
    dev = fg_svd.load(SVD)
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'h.h')
        with open(path, 'w', encoding='utf-8') as f:
            f.write('typedef struct {\n  volatile uint32_t MODER;\n'
                    '  volatile uint32_t ODR;\n  volatile uint32_t BSRR;\n'
                    '} GPIOA_TypeDef;\n')
        issues = fg_audit.audit(dev, path)
        assert issues == []


# Multi-file check

def test_multifile_check_clean():
    dev = fg_svd.load(SVD)
    rules = fg_packs.load_rules(dev)
    res = fg_check.check(dev, SPLIT, rules=rules)
    assert res['host_rc'] == 0
    assert res['cross_rc'] == 0
    assert res['ok'] is True


def test_no_main_entry():
    dev = fg_svd.load(SVD)
    rules = fg_packs.load_rules(dev)
    res = fg_check.check(dev, [SPLIT[0]], rules=rules, entry='pa5_set')
    assert res['host_rc'] == 0
    assert res['cross_rc'] == 0
    assert res['ok'] is True
