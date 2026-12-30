import json
import os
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


# Rule packs

def _num(v):
    return int(v, 0) if isinstance(v, str) else int(v)


def load_rules(device, pack=None):
    gates = derive_clock_gates(device)
    w1c = dict(fg_rules.W1C)
    presets = dict(fg_rules.PRESETS)
    source = pack or 'auto'

    if pack and pack != 'auto':
        if not os.path.isfile(pack):
            raise ValueError('rule pack not found: ' + pack)
        with open(pack, 'r', encoding='utf-8') as f:
            data = json.load(f)
        for per, (gper, greg, bit, fname) in data.get('gates', {}).items():
            gates[per] = (gper, greg, int(bit), fname)
        for name, mask in data.get('w1c', {}).items():
            per, reg = name.split('_', 1)
            w1c[(per, reg)] = _num(mask)
        for name, value in data.get('presets', {}).items():
            presets[name] = _num(value)
        source = data.get('source', pack)

    return dict(gates=gates, w1c=w1c, presets=presets, pack=source)


def dump(rules):
    return json.dumps(dict(
        source=rules['pack'],
        gates={k: list(v) for k, v in sorted(rules['gates'].items())},
        w1c={'%s_%s' % k: '0x%08X' % v for k, v in sorted(rules['w1c'].items())},
        presets={k: '0x%08X' % v for k, v in sorted(rules['presets'].items())},
    ), indent=2)
