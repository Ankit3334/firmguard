import os
import shutil
import subprocess
import tempfile

import fg_gen


# Process

def run(cmd, cwd=None):
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    return p.returncode, (p.stdout + p.stderr).strip()


def _tool(name):
    return shutil.which(name)


# Host harness

def main_cpp(src_name):
    return '\n'.join([
        '#include "reg_map.h"',
        '#include "fg_mock.cpp"',
        '#define main fg_firmware_main',
        '#include "%s"' % src_name,
        '#undef main',
        'int main() { int rc = fg_firmware_main(); return fg_report(rc); }',
        '',
    ])


def check(device, src, subset=None, expect_fail=False):
    src = os.path.abspath(src)
    src_dir = os.path.dirname(src)
    src_name = os.path.basename(src)
    result = {'host_rc': None, 'host_out': '', 'cross_rc': None, 'cross_out': '', 'ok': False}

    with tempfile.TemporaryDirectory(prefix='firmguard_') as tmp:
        with open(os.path.join(tmp, 'reg_map.h'), 'w', encoding='utf-8') as f:
            f.write(fg_gen.header(device, subset))
        with open(os.path.join(tmp, 'fg_meta.inc'), 'w', encoding='utf-8') as f:
            f.write(fg_gen.meta(device, subset))
        with open(os.path.join(tmp, 'fg_main.cpp'), 'w', encoding='utf-8') as f:
            f.write(main_cpp(src_name))
        shutil.copyfile(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fg_mock.cpp'),
                        os.path.join(tmp, 'fg_mock.cpp'))
        shutil.copyfile(src, os.path.join(tmp, src_name))

        gpp = _tool('g++')
        if gpp is None:
            result['host_out'] = 'UNVERIFIED: g++ not found'
            return result
        cmd = [gpp, '-std=c++17', '-Wall', '-Wextra', '-Werror',
               '-I' + tmp, '-I' + src_dir, os.path.join(tmp, 'fg_main.cpp'),
               '-o', os.path.join(tmp, 'fg_test')]
        rc, out = run(cmd)
        if rc != 0:
            result.update(host_rc=rc, host_out=out)
            return result

        rc, out = run([os.path.join(tmp, 'fg_test')])
        result['host_rc'] = rc
        result['host_out'] = out

        arm = _tool('arm-none-eabi-gcc')
        if arm is not None:
            rc, out = run([arm, '-std=c11', '-mcpu=cortex-m4', '-mthumb',
                           '-Wall', '-Wextra', '-Werror', '-c', src,
                           '-I' + tmp, '-I' + src_dir,
                           '-o', os.path.join(tmp, 'firmware.o')])
            result['cross_rc'] = rc
            result['cross_out'] = out
        else:
            result['cross_out'] = 'UNVERIFIED: arm-none-eabi-gcc not found'

        host_failed = (result['host_rc'] != 0)
        cross_ok = (result['cross_rc'] is None or result['cross_rc'] == 0)
        result['ok'] = (host_failed == bool(expect_fail)) and cross_ok
    return result
