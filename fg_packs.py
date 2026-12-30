import re

import fg_rules

ENR = re.compile(r'^(AHB\d|APB\d)ENR$')


# Clock gates derived from SVD RCC enable registers

def derive_clock_gates(device):
    pers = {p.name for p in device.peripherals}
    gates = {}
    for p in device.peripherals:
        if p.name != 'RCC':
            continue
        for r in p.registers:
            if not ENR.match(r.name):
                continue
            for f in r.fields:
                if not f.name.endswith('EN'):
                    continue
                per = f.name[:-2]
                if per in pers:
                    gates[per] = ('RCC', r.name, f.offset, f.name)
    return gates


def rules_for(device, pack=None):
    gates = derive_clock_gates(device)
    return dict(gates=gates, w1c=fg_rules.W1C, presets=fg_rules.PRESETS, pack=pack or 'auto')
