import ast
import json
import re

LITERAL = re.compile(r'(?<![A-Za-z0-9_])(0[xX][0-9A-Fa-f]+|\d+)(?:U|UL|ULL|L|LL)(?![A-Za-z0-9_])')
DEFINE = re.compile(r'^\s*#\s*define\s+([A-Za-z_]\w*)\s+(.+?)\s*$', re.M)
STRUCT = re.compile(r'typedef\s+struct\s*\{([^}]*)\}\s*([A-Za-z_]\w*)_TypeDef\s*;', re.S)
MEMBER = re.compile(r'(?:__IO|__O|__I|volatile|const|\s)*uint32_t\s+(\w+)\s*(?:\[\s*(\d+)\s*\])?\s*;')
PTR = re.compile(r'\(\s*\*\s*\(\s*volatile\s+uint32_t\s*\*\s*\)\s*\((.*)\)\s*\)\s*$', re.S)


# Expression evaluation

def _eval(text, macros):
    s = LITERAL.sub(r'\1', str(text).strip())
    try:
        tree = ast.parse(s, mode='eval')
    except SyntaxError:
        return None

    def walk(node):
        if isinstance(node, ast.Constant) and isinstance(node.value, int):
            return node.value
        if isinstance(node, ast.Name):
            return macros.get(node.id)
        if isinstance(node, ast.UnaryOp):
            v = walk(node.operand)
            if v is None:
                return None
            if isinstance(node.op, ast.UAdd):
                return v
            if isinstance(node.op, ast.USub):
                return -v
            if isinstance(node.op, ast.Invert):
                return ~v
            return None
        if isinstance(node, ast.BinOp):
            a, b = walk(node.left), walk(node.right)
            if a is None or b is None:
                return None
            if isinstance(node.op, ast.Add):
                return a + b
            if isinstance(node.op, ast.Sub):
                return a - b
            if isinstance(node.op, ast.Mult):
                return a * b
            if isinstance(node.op, ast.LShift):
                return a << b if 0 <= b < 64 else None
            if isinstance(node.op, ast.RShift):
                return a >> b if 0 <= b < 64 else None
            if isinstance(node.op, ast.BitOr):
                return a | b
            if isinstance(node.op, ast.BitAnd):
                return a & b
            if isinstance(node.op, ast.BitXor):
                return a ^ b
            if isinstance(node.op, ast.Div) and b:
                return a // b
        return None

    return walk(tree.body)


# Header parsing

def parse_header(path):
    with open(path, 'r', encoding='utf-8', errors='replace') as f:
        text = f.read()
    text = re.sub(r'/\*.*?\*/|//[^\n]*', '', text, flags=re.S)

    values = {}
    raw = {}
    for name, expr in DEFINE.findall(text):
        raw[name] = expr
        v = _eval(expr, values)
        if v is not None:
            values[name] = v

    structs = {}
    for body, pname in STRUCT.findall(text):
        offset = 0
        members = {}
        for line in body.split(';'):
            m = MEMBER.search(line + ';')
            if m is None:
                continue
            field, count = m.group(1), m.group(2)
            size = 4 * (int(count) if count else 1)
            if not field.startswith('_') and not field.upper().startswith('RESERVED'):
                members[field] = offset
            offset += size
        structs[pname] = members
    return values, raw, structs


# Canonical tables

def canonical(device):
    pers = {p.name: p.base for p in device.peripherals}
    regs = {}
    fields = {}
    for p in device.peripherals:
        for r in p.registers:
            regs[p.name + '_' + r.name] = (p.base + r.offset, r.offset)
            for f in r.fields:
                mask = ((1 << f.width) - 1) << f.offset
                fields[p.name + '_' + r.name + '_' + f.name] = (f.offset, f.width, mask)
    return pers, regs, fields


# Audit

def audit(device, path, unknown=False):
    values, raw, structs = parse_header(path)
    cpers, cregs, cfields = canonical(device)
    issues = []

    def add(kind, name, expected, found):
        issues.append(dict(kind=kind, name=name, expected=expected, found=found))

    for per, base in cpers.items():
        key = per + '_BASE'
        if key in values and values[key] != base:
            if values.get(per + '_R_BASE') == base:
                continue
            add('MISMATCH', key, '0x%08X' % base, '0x%08X' % values[key])

    for pname, members in structs.items():
        if pname not in cpers:
            continue
        regmap = {r.split('_', 1)[1]: addr_off for r, addr_off in cregs.items()
                  if r.startswith(pname + '_')}
        for mname, off in members.items():
            key = pname + '_' + mname
            if key in regmap and regmap[key][1] != off:
                add('MISMATCH', key + ' (struct)', '0x%X' % regmap[key][1], '0x%X' % off)

    for name, val in values.items():
        if name.endswith('_OFFSET'):
            reg = name[:-7]
            if reg in cregs and cregs[reg][1] != val:
                add('MISMATCH', name, '0x%X' % cregs[reg][1], '0x%X' % val)
            continue
        expr = raw.get(name, '')
        m = PTR.match(expr)
        if m is None or not any(name.startswith(p + '_') for p in cpers):
            continue
        inner = _eval(m.group(1), values)
        if inner is None:
            continue
        reg = name
        if reg in cregs:
            expected = cregs[reg][0] if inner > 0xFFFF else cregs[reg][1]
            if expected != inner:
                add('MISMATCH', name, '0x%08X' % expected, '0x%08X' % inner)

    for name, val in values.items():
        for suffix in ('_POS', '_Pos', '_POSITION'):
            if name.endswith(suffix):
                key = name[:-len(suffix)]
                if key in cfields and cfields[key][0] != val:
                    add('MISMATCH', name, cfields[key][0], val)
                break
        else:
            for suffix in ('_MSK', '_Msk', '_MASK'):
                if name.endswith(suffix):
                    key = name[:-len(suffix)]
                    if key in cfields and cfields[key][2] != val:
                        add('MISMATCH', name, '0x%08X' % cfields[key][2], '0x%08X' % val)
                    break
            else:
                if name in cfields and cfields[name][1] == 1 and val.bit_count() == 1:
                    pos = val.bit_length() - 1
                    if cfields[name][0] != pos:
                        add('MISMATCH', name, cfields[name][0], pos)

    if unknown:
        reported = set()
        for name, val in values.items():
            if '_' not in name:
                continue
            head = name.split('_')[0]
            base_name = name
            for sfx in ('_POS', '_Pos', '_POSITION', '_MSK', '_Msk', '_MASK',
                        '_OFFSET', '_RESET', '_VAL', '_BASE', '_R_BASE'):
                if name.endswith(sfx):
                    base_name = name[:-len(sfx)]
                    break
            known = (name in cpers or name in cfields or name in cregs or
                     base_name in cfields or base_name in cregs or base_name in cpers)
            if head in cpers and not known and (name.endswith('_OFFSET') or
                                                name.endswith('_BASE') or
                                                name.endswith('_R_BASE')):
                add('UNKNOWN', name, '-', '0x%08X' % val)
                reported.add(name)
        for name, expr in raw.items():
            if name in reported or '_' not in name:
                continue
            head = name.split('_')[0]
            if head not in cpers or name in cregs:
                continue
            m = PTR.match(expr)
            if m is None:
                continue
            inner = _eval(m.group(1), values)
            if inner is not None:
                add('UNKNOWN', name, '-', '0x%08X' % inner)

    return issues


def report(issues, as_json=False):
    if as_json:
        return json.dumps(issues, indent=2)
    if not issues:
        return '[PASS] header matches SVD'
    return '\n'.join('[%s] %s expected=%s found=%s' % (i['kind'], i['name'], i['expected'], i['found'])
                     for i in issues)
