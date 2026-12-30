import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field


# Model

@dataclass
class Field:
    name: str
    offset: int
    width: int


@dataclass
class Register:
    name: str
    offset: int
    size: int
    reset: int
    fields: list = field(default_factory=list)


@dataclass
class Peripheral:
    name: str
    base: int
    registers: list = field(default_factory=list)


@dataclass
class Device:
    name: str
    version: str
    peripherals: list = field(default_factory=list)


# Parsing

def parse_int(text, default=0):
    if text is None:
        return default
    s = str(text).strip()
    if not s:
        return default
    if s.startswith('#'):
        return int(s[1:], 2)
    return int(s, 0)


def parse_hex(text, default=0):
    if text is None:
        return default
    s = str(text).strip()
    return int(s, 16) if s else default


def _expand_dim(node):
    dim = node.findtext('dim')
    if dim is None:
        return [node]
    count = parse_int(dim)
    inc = parse_hex(node.findtext('dimIncrement'), 4)
    name = node.findtext('name')
    out = []
    for i in range(count):
        clone = ET.fromstring(ET.tostring(node))
        clone.find('name').text = name.replace('%s', str(i))
        off = clone.find('addressOffset')
        if off is not None:
            off.text = hex(parse_hex(off.text) + i * inc)
        out.append(clone)
    return out


def _parse_fields(reg, size):
    fields = []
    for f in reg.findall('./fields/field'):
        offset = parse_int(f.findtext('bitOffset'))
        width = parse_int(f.findtext('bitWidth'), 1)
        lsb = f.findtext('lsb')
        msb = f.findtext('msb')
        if lsb is not None and msb is not None:
            offset = parse_int(lsb)
            width = parse_int(msb) - offset + 1
        name = f.findtext('name')
        mask = ((1 << width) - 1) << offset
        if offset + width > size:
            raise ValueError('field outside register: %s.%s' % (reg.findtext('name'), name))
        fields.append(Field(name, offset, width))
    return fields


def load(path):
    root = ET.parse(path).getroot()
    size = parse_int(root.findtext('size'), 32)
    device = Device(root.findtext('name') or '', root.findtext('version') or '')

    for per in root.findall('./peripherals/peripheral'):
        pname = per.findtext('name')
        base = parse_hex(per.findtext('baseAddress'))
        registers = []
        for reg in per.findall('./registers/register'):
            for expanded in _expand_dim(reg):
                rname = expanded.findtext('name')
                offset = parse_hex(expanded.findtext('addressOffset'))
                rsize = parse_int(expanded.findtext('size'), size)
                reset = parse_hex(expanded.findtext('resetValue'), 0)
                registers.append(Register(
                    rname,
                    offset,
                    rsize,
                    reset,
                    _parse_fields(expanded, rsize),
                ))
        registers.sort(key=lambda r: r.offset)
        device.peripherals.append(Peripheral(pname, base, registers))

    return device
