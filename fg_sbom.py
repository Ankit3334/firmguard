import json
import os
import re
import struct
import uuid


# ELF

def _cstr(buf, off):
    end = buf.find(b'\x00', off)
    return buf[off:end if end >= 0 else len(buf)].decode('utf-8', 'replace')


def read_elf(path):
    with open(path, 'rb') as f:
        data = f.read()
    if data[:4] != b'\x7fELF':
        raise ValueError('not an ELF file')
    cls = data[4]
    end = '<' if data[5] == 1 else '>'
    if cls == 1:
        shoff = struct.unpack_from(end + 'I', data, 32)[0]
        shentsize, shnum, shstrndx = struct.unpack_from(end + 'HHH', data, 46)
    elif cls == 2:
        shoff = struct.unpack_from(end + 'Q', data, 40)[0]
        shentsize, shnum, shstrndx = struct.unpack_from(end + 'HHH', data, 58)
    else:
        raise ValueError('bad ELF class')

    sections = []
    for i in range(shnum):
        off = shoff + i * shentsize
        if cls == 1:
            vals = struct.unpack_from(end + 'IIIIIIIIII', data, off)
            sh_name, sh_type, sh_flags, sh_addr, sh_offset, sh_size, sh_link, sh_info, _, sh_entsize = vals
        else:
            vals = struct.unpack_from(end + 'IIQQQQIIQQ', data, off)
            sh_name, sh_type, sh_flags, sh_addr, sh_offset, sh_size, sh_link, sh_info, _, sh_entsize = vals
        sections.append(dict(name_index=sh_name, type=sh_type, addr=sh_addr,
                             offset=sh_offset, size=sh_size, link=sh_link,
                             entsize=sh_entsize))

    if not sections:
        raise ValueError('no ELF sections')
    shstr = data[sections[shstrndx]['offset']:sections[shstrndx]['offset'] + sections[shstrndx]['size']]
    for s in sections:
        s['name'] = _cstr(shstr, s['name_index'])

    symbols = []
    for s in sections:
        if s['type'] != 2 or s['entsize'] == 0:
            continue
        strtab = sections[s['link']]
        strings = data[strtab['offset']:strtab['offset'] + strtab['size']]
        for i in range(s['size'] // s['entsize']):
            off = s['offset'] + i * s['entsize']
            if cls == 1:
                st_name, st_value, st_size, st_info, _, st_shndx = struct.unpack_from(end + 'IIIBBH', data, off)
            else:
                st_name, st_info, _, st_shndx, st_value, st_size = struct.unpack_from(end + 'IBBHQQ', data, off)
            symbols.append(dict(name=_cstr(strings, st_name), value=st_value,
                                size=st_size, shndx=st_shndx))
    return sections, symbols


# Components

SIGNATURES = [
    ('STM32F4xx HAL', 'BSD-3-Clause', ('HAL_',)),
    ('STM32F4xx CMSIS', 'BSD-3-Clause', ('SystemInit', 'NVIC_', '__NVIC_')),
    ('FreeRTOS', 'MIT', ('xQueue', 'xTask', 'vTask', 'pvPortMalloc')),
    ('newlib', 'Newlib', ('__sbrk', '__libc_', '_exit')),
]


def _components(symbols, map_text):
    names = {s['name'] for s in symbols if s['shndx'] == 0}
    names.update(re.findall(r'[A-Za-z0-9_.-]+\.a\([A-Za-z0-9_.-]+\)', map_text))
    found = []
    for cname, licence, prefixes in SIGNATURES:
        if any(n.startswith(prefixes) for n in names):
            found.append(dict(name=cname, licence=licence))
    return found


# CycloneDX

def build(elf_path, map_path=None):
    sections, symbols = read_elf(elf_path)
    map_text = ''
    if map_path and os.path.exists(map_path):
        with open(map_path, 'r', encoding='utf-8', errors='replace') as f:
            map_text = f.read()
    props = []
    for s in sections:
        if s['name'] in ('.text', '.data', '.bss', '.rodata', '.stack', '.isr_vector'):
            props.append(dict(name='section' + s['name'], value=str(s['size'])))
    props.append(dict(name='undefined.symbols', value=str(sum(s['shndx'] == 0 for s in symbols))))
    comps = []
    for c in _components(symbols, map_text):
        comps.append(dict(type='library', name=c['name'],
                          licenses=[dict(license=dict(name=c['licence']))]))
    return dict(
        bomFormat='CycloneDX',
        specVersion='1.5',
        serialNumber='urn:uuid:' + str(uuid.uuid4()),
        version=1,
        metadata=dict(component=dict(type='application',
                                     name=os.path.basename(elf_path),
                                     properties=props)),
        components=comps,
    )
