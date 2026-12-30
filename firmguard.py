import argparse
import json
import sys

import fg_audit
import fg_check
import fg_diff
import fg_gen
import fg_packs
import fg_sbom
import fg_svd


# Commands

def cmd_gen(args):
    dev = fg_svd.load(args.svd)
    subset = set(args.subset) if args.subset else None
    rules = fg_packs.load_rules(dev, args.rule_pack)
    with open(args.out, 'w', encoding='utf-8') as f:
        f.write(fg_gen.header(dev, subset))
    if args.meta:
        with open(args.meta, 'w', encoding='utf-8') as f:
            f.write(fg_gen.meta(dev, rules, subset))
    print('[PASS] generated %s' % args.out)
    return 0


def cmd_check(args):
    dev = fg_svd.load(args.svd)
    subset = set(args.subset) if args.subset else None
    rules = fg_packs.load_rules(dev, args.rule_pack)
    res = fg_check.check(dev, args.src, subset, args.expect_fail,
                         args.include, rules, args.entry)
    if res['host_rc'] is None:
        print(res['host_out'])
        return 2
    for line in res['host_out'].splitlines():
        print(line)
    if res['cross_out'] and not res['cross_out'].startswith('[PASS]'):
        print(res['cross_out'])
    if res['cross_rc'] is not None and res['cross_rc'] == 0:
        print('[PASS] arm-none-eabi-gcc -std=c11 -mcpu=cortex-m4 -mthumb -Wall -Wextra -Werror -c')
    return 0 if res['ok'] else 1


def cmd_audit(args):
    dev = fg_svd.load(args.svd)
    issues = fg_audit.audit(dev, args.header, args.unknown)
    print(fg_audit.report(issues, args.json))
    return 1 if issues else 0


def cmd_rules(args):
    dev = fg_svd.load(args.svd)
    print(fg_packs.dump(fg_packs.load_rules(dev, args.rule_pack)))
    return 0


def cmd_diff(args):
    changes = fg_diff.compare(fg_svd.load(args.old), fg_svd.load(args.new))
    print(fg_diff.report(changes))
    if args.fail_on_change and fg_diff.breaking(changes):
        return 1
    return 0


def cmd_sbom(args):
    bom = fg_sbom.build(args.elf, args.map)
    text = json.dumps(bom, indent=2)
    if args.out:
        with open(args.out, 'w', encoding='utf-8') as f:
            f.write(text + '\n')
        print('[PASS] generated %s' % args.out)
    else:
        print(text)
    return 0


# CLI

def main():
    ap = argparse.ArgumentParser(prog='firmguard')
    sub = ap.add_subparsers(dest='cmd', required=True)

    p = sub.add_parser('gen')
    p.add_argument('svd')
    p.add_argument('--out', default='reg_map.h')
    p.add_argument('--meta')
    p.add_argument('--subset', nargs='*')
    p.add_argument('--rule-pack')
    p.set_defaults(fn=cmd_gen)

    p = sub.add_parser('check')
    p.add_argument('svd')
    p.add_argument('src', nargs='+')
    p.add_argument('--expect-fail', action='store_true')
    p.add_argument('--subset', nargs='*')
    p.add_argument('--include', nargs='*', default=[])
    p.add_argument('--entry')
    p.add_argument('--rule-pack')
    p.set_defaults(fn=cmd_check)

    p = sub.add_parser('audit')
    p.add_argument('svd')
    p.add_argument('header')
    p.add_argument('--json', action='store_true')
    p.add_argument('--unknown', action='store_true')
    p.set_defaults(fn=cmd_audit)

    p = sub.add_parser('rules')
    p.add_argument('svd')
    p.add_argument('--rule-pack')
    p.set_defaults(fn=cmd_rules)

    p = sub.add_parser('diff')
    p.add_argument('old')
    p.add_argument('new')
    p.add_argument('--fail-on-change', action='store_true')
    p.set_defaults(fn=cmd_diff)

    p = sub.add_parser('sbom')
    p.add_argument('elf')
    p.add_argument('map', nargs='?')
    p.add_argument('--out')
    p.set_defaults(fn=cmd_sbom)

    args = ap.parse_args()
    return args.fn(args)


if __name__ == '__main__':
    sys.exit(main())
