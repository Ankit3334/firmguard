# SVD revision drift

def compare(old, new):
    changes = []
    old_pers = {p.name: p for p in old.peripherals}
    new_pers = {p.name: p for p in new.peripherals}

    for name in sorted(set(old_pers) - set(new_pers)):
        changes.append(('REMOVED', 'PERIPHERAL', name, '', ''))
    for name in sorted(set(new_pers) - set(old_pers)):
        changes.append(('ADDED', 'PERIPHERAL', name, '', ''))

    for name in sorted(set(old_pers) & set(new_pers)):
        op, np = old_pers[name], new_pers[name]
        if op.base != np.base:
            changes.append(('CHANGED', 'BASE', name, hex(op.base), hex(np.base)))
        oregs = {r.name: r for r in op.registers}
        nregs = {r.name: r for r in np.registers}
        for rname in sorted(set(oregs) - set(nregs)):
            changes.append(('REMOVED', 'REGISTER', name + '_' + rname, '', ''))
        for rname in sorted(set(nregs) - set(oregs)):
            changes.append(('ADDED', 'REGISTER', name + '_' + rname, '', ''))
        for rname in sorted(set(oregs) & set(nregs)):
            or_, nr = oregs[rname], nregs[rname]
            full = name + '_' + rname
            if or_.offset != nr.offset:
                changes.append(('CHANGED', 'OFFSET', full, hex(or_.offset), hex(nr.offset)))
            if or_.size != nr.size:
                changes.append(('CHANGED', 'SIZE', full, str(or_.size), str(nr.size)))
            if or_.reset != nr.reset:
                changes.append(('CHANGED', 'RESET', full, hex(or_.reset), hex(nr.reset)))
            of = {f.name: f for f in or_.fields}
            nf = {f.name: f for f in nr.fields}
            for fname in sorted(set(of) & set(nf)):
                if (of[fname].offset, of[fname].width) != (nf[fname].offset, nf[fname].width):
                    changes.append(('CHANGED', 'FIELD', full + '_' + fname,
                                    '%d:%d' % (of[fname].offset, of[fname].width),
                                    '%d:%d' % (nf[fname].offset, nf[fname].width)))
    return changes


def report(changes):
    if not changes:
        return '[PASS] no drift'
    lines = []
    for kind, what, name, before, after in changes:
        detail = (' %s -> %s' % (before, after)) if before or after else ''
        lines.append('[%s] %s %s%s' % (kind, what, name, detail))
    return '\n'.join(lines)


def breaking(changes):
    return any(c[0] == 'CHANGED' or c[0] == 'REMOVED' for c in changes)
