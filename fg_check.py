import os
import re
import shutil
import subprocess
import tempfile

import fg_gen
import fg_packs

MAIN_RE = re.compile(r'\bmain\s*\(')


# Process

def run(cmd, cwd=None):
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    return p.returncode, (p.stdout + p.stderr).strip()


def _tool(name):
    return shutil.which(name)


def _strip_comments(text):
    return re.sub(r'/\*.*?\*/|//[^\n]*', '', text, flags=re.S)


# Host harness

def main_cpp(src_names, has_main, entry):
    lines = ['#include "reg_map.h"', '#include "fg_mock.cpp"']
    if has_main:
        lines.append('#define main fg_firmware_main')
    for name in src_names:
        lines.append('#include "%s"' % name.replace('\\', '/'))
    if has_main:
        lines.append('#undef main')
    elif entry:
        lines.append('void %s();' % entry)
        lines.append('int fg_firmware_main(void) { %s(); return 0; }' % entry)
    else:
        lines.append('int fg_firmware_main(void) { return 0; }')
    lines.append('int main() { int rc = fg_firmware_main(); return fg_report(rc); }')
    return '\n'.join(lines) + '\n'


def check(device, srcs, subset=None, expect_fail=False, includes=None, rules=None, entry=None):
    rules = rules or fg_packs.load_rules(device)
    if isinstance(srcs, str):
        srcs = [srcs]
    srcs = [os.path.abspath(s) for s in srcs]
    includes = [os.path.abspath(p) for p in (includes or [])]
    src_dirs = list(dict.fromkeys([os.path.dirname(s) for s in srcs] + includes))
    result = {'host_rc': None, 'host_out': '', 'cross_rc': None, 'cross_out': '', 'ok': False}

    with tempfile.TemporaryDirectory(prefix='firmguard_') as tmp:
        with open(os.path.join(tmp, 'reg_map.h'), 'w', encoding='utf-8') as f:
            f.write(fg_gen.header(device, subset))
        with open(os.path.join(tmp, 'fg_meta.inc'), 'w', encoding='utf-8') as f:
            f.write(fg_gen.meta(device, rules, subset))
        shutil.copyfile(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fg_mock.cpp'),
                        os.path.join(tmp, 'fg_mock.cpp'))

        names = []
        used = set()
        for i, src in enumerate(srcs):
            name = os.path.basename(src)
            if name in used:
                name = '%d_%s' % (i, name)
            used.add(name)
            shutil.copyfile(src, os.path.join(tmp, name))
            names.append(name)

        with open(os.path.join(tmp, 'fg_main.cpp'), 'w', encoding='utf-8') as f:
            texts = [_strip_comments(open(s, encoding='utf-8', errors='replace').read()) for s in srcs]
            has_main = any(MAIN_RE.search(t) for t in texts)
            f.write(main_cpp(names, has_main, entry))

        gpp = _tool('g++')
        if gpp is None:
            result['host_out'] = 'UNVERIFIED: g++ not found'
            return result
        inc_flags = ['-I' + tmp] + ['-I' + d for d in src_dirs]
        cmd = [gpp, '-std=c++17', '-Wall', '-Wextra', '-Werror'] + inc_flags + [
            os.path.join(tmp, 'fg_main.cpp'), '-o', os.path.join(tmp, 'fg_test')]
        rc, out = run(cmd)
        if rc != 0:
            result.update(host_rc=rc, host_out=out)
            return result

        rc, out = run([os.path.join(tmp, 'fg_test')])
        result['host_rc'] = rc
        result['host_out'] = out

        arm = _tool('arm-none-eabi-gcc')
        if arm is not None:
            cross_lines = []
            for i, src in enumerate(srcs):
                obj = os.path.join(tmp, 'firmware_%d.o' % i)
                rc, out = run([arm, '-std=c11', '-mcpu=cortex-m4', '-mthumb',
                               '-Wall', '-Wextra', '-Werror', '-c', src] +
                              ['-I' + tmp] + ['-I' + d for d in src_dirs] + ['-o', obj])
                cross_lines.append((rc, out))
            result['cross_rc'] = next((rc for rc, _ in cross_lines if rc != 0), 0)
            result['cross_out'] = '\n'.join(o for _, o in cross_lines if o)
        else:
            result['cross_out'] = 'UNVERIFIED: arm-none-eabi-gcc not found'

        host_failed = (result['host_rc'] != 0)
        cross_ok = (result['cross_rc'] is None or result['cross_rc'] == 0)
        result['ok'] = (host_failed == bool(expect_fail)) and cross_ok
    return result
