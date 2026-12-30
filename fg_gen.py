import fg_rules


# Helpers

def _hex(v):
    return '0x%08XU' % (v & 0xFFFFFFFF)


def _subset(device, names):
    if not names:
        return device.peripherals
    return [p for p in device.peripherals if p.name in names]


def _field_lines(per, reg):
    out = []
    for f in reg.fields:
        p = '%s_%s_%s' % (per.name, reg.name, f.name)
        mask = ((1 << f.width) - 1) << f.offset
        out.append('#define %s_POS %dU' % (p, f.offset))
        out.append('#define %s_MSK %s' % (p, _hex(mask)))
        out.append('#define %s_VAL(x) (((x) << %dU) & %s)' % (p, f.offset, _hex(mask)))
    return out


# Header

def header(device, subset=None):
    pers = _subset(device, subset)
    lines = ['#ifndef FG_REG_MAP_H', '#define FG_REG_MAP_H', '', '#ifdef __cplusplus',
             '#include <cstdint>', '',
             'uint32_t fg_read(uint32_t addr);',
             'void fg_write(uint32_t addr, uint32_t val);',
             'int fg_report(int rc);', '',
             'class fg_reg_t {',
             '  uint32_t addr_;',
             'public:',
             '  explicit fg_reg_t(uint32_t a) : addr_(a) {}',
             '  fg_reg_t &operator=(uint32_t v) { fg_write(addr_, v); return *this; }',
             '  fg_reg_t &operator|=(uint32_t v) { fg_write(addr_, fg_read(addr_) | v); return *this; }',
             '  fg_reg_t &operator&=(uint32_t v) { fg_write(addr_, fg_read(addr_) & v); return *this; }',
             '  fg_reg_t &operator^=(uint32_t v) { fg_write(addr_, fg_read(addr_) ^ v); return *this; }',
             '  operator uint32_t() const { return fg_read(addr_); }',
             '};', '']
    for per in pers:
        lines.append('struct %s_TypeDef {' % per.name)
        for reg in per.registers:
            lines.append('  fg_reg_t %s;' % reg.name)
        lines.append('};')
        lines.append('[[maybe_unused]] static %s_TypeDef fg_obj_%s = {' % (per.name, per.name))
        for i, reg in enumerate(per.registers):
            comma = ',' if i + 1 < len(per.registers) else ''
            lines.append('  fg_reg_t(%s)%s' % (_hex(per.base + reg.offset), comma))
        lines.append('};')
        lines.append('#define %s (&fg_obj_%s)' % (per.name, per.name))
        lines.append('')
    for per in pers:
        lines.append('#define %s_BASE %s' % (per.name, _hex(per.base)))
        for reg in per.registers:
            lines.append('#define %s_%s_RESET %s' % (per.name, reg.name, _hex(reg.reset)))
            lines.extend(_field_lines(per, reg))
        lines.append('')
    lines.extend(['#else', '#include <stddef.h>', '#include <stdint.h>', '',
                  'typedef volatile uint32_t fg_reg_t;', ''])
    for per in pers:
        groups = []
        for reg in per.registers:
            if groups and groups[-1][0] == reg.offset:
                groups[-1][1].append(reg)
            else:
                groups.append((reg.offset, [reg]))
        lines.append('typedef struct {')
        cursor = 0
        idx = 0
        for offset, regs in groups:
            gap = offset - cursor
            if gap < 0 or gap % 4:
                raise ValueError('unsupported layout: %s.%s' % (per.name, regs[0].name))
            if gap:
                lines.append('  volatile uint32_t _FG_R%02d[%d];' % (idx, gap // 4))
                idx += 1
            if len(regs) == 1:
                lines.append('  volatile uint32_t %s;' % regs[0].name)
            else:
                lines.append('  union {')
                for reg in regs:
                    lines.append('    volatile uint32_t %s;' % reg.name)
                lines.append('  };')
            cursor = offset + 4
        lines.append('} %s_TypeDef;' % per.name)
        lines.append('#define %s_BASE %s' % (per.name, _hex(per.base)))
        lines.append('#define %s ((%s_TypeDef *)%s_BASE)' % (per.name, per.name, per.name))
        for reg in per.registers:
            lines.append('_Static_assert(offsetof(%s_TypeDef, %s) == %dU, "%s_%s");' % (
                per.name, reg.name, reg.offset, per.name, reg.name))
            lines.append('#define %s_%s_RESET %s' % (per.name, reg.name, _hex(reg.reset)))
            lines.extend(_field_lines(per, reg))
        lines.append('')
    lines.extend(['#endif', '', '#endif', ''])
    return '\n'.join(lines)


# Meta descriptor table

def meta(device, subset=None):
    lines = ['#ifndef FG_META_INC', '#define FG_META_INC', '',
             '#define FG_W1C 1U', '',
             'struct fg_reg_desc { const char *name; uint32_t addr; uint32_t reset; uint32_t flags; };',
             'static const fg_reg_desc fg_table[] = {']
    for per in _subset(device, subset):
        for reg in per.registers:
            flags = 1 if fg_rules.is_w1c(per.name, reg.name) else 0
            lines.append('  { "%s_%s", %s, %s, %dU },' % (
                per.name, reg.name, _hex(per.base + reg.offset), _hex(reg.reset), flags))
    lines.extend(['};', '',
                  'struct fg_clock_desc { const char *per; const char *gate; const char *field; uint32_t bit; };',
                  'static const fg_clock_desc fg_clock_gates[] = {'])
    for per, (gper, greg, bit) in fg_rules.CLOCK_GATES.items():
        gname = '%s_%s' % (gper, greg)
        fields = {f.name: f for p in device.peripherals if p.name == gper
                  for r in p.registers if r.name == greg for f in r.fields}
        fname = next((n for n, f in fields.items() if f.offset == bit and f.width == 1), 'BIT%d' % bit)
        lines.append('  { "%s", "%s", "%s", %dU },' % (per, gname, fname, bit))
    lines.extend(['};', '',
                  'struct fg_preset { const char *name; uint32_t value; };',
                  'static const fg_preset fg_presets[] = {'])
    for name, value in fg_rules.PRESETS.items():
        lines.append('  { "%s", %s },' % (name, _hex(value)))
    lines.extend(['};', '', '#endif', ''])
    return '\n'.join(lines)
