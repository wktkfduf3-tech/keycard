"""keycard - least-privilege QNX 8.0 security policies from source code.

  keycard scan  SRC                 what each process needs, and why
  keycard gen   SRC [-o FILE]       write a policy with the reason for every rule
  keycard check SRC POLICY          compare an existing policy with the code
  keycard diff  OLD NEW [--fail-on privileged|any|none]   review a policy change
"""
import argparse
import os
import sys

from . import __version__
from .abilities import ABILITIES, privileged
from .policy import check, diff, fmt_sub, generate, needed, parse
from .scan import scan

RED, YEL, GRN, DIM, BOLD, OFF = "\033[31m", "\033[33m", "\033[32m", "\033[2m", "\033[1m", "\033[0m"


def paint(s, c):
    return f"{c}{s}{OFF}" if (sys.stdout.isatty() or os.environ.get("FORCE_COLOR")) else s


def cmd_scan(a):
    procs = scan(a.src)
    print(paint(f"keycard {__version__}", BOLD) + f" - {len(procs)} processes in {a.src}")
    for p in procs:
        need = needed(p)
        priv = [ab for ab in need if privileged(ab)]
        print()
        print(paint(f"{p.name}", BOLD) + paint(f"  ({p.type}, {len(p.files)} files)", DIM)
              + (paint(f"  {len(priv)} privileged", RED) if priv else paint("  no privileged abilities", GRN)))
        for ab, (subs, sites) in sorted(need.items(), key=lambda kv: (not privileged(kv[0]), kv[0])):
            label = f"{ab}:{fmt_sub(ab, subs)}" if subs else ab
            s = sites[0]
            more = f" (+{len(sites) - 1})" if len(sites) > 1 else ""
            pad = " " * max(1, 32 - len(label))
            print(f"  {paint(label, RED) if privileged(ab) else label}{pad}" + paint(f"{s.file}:{s.line}  {s.text}{more}", DIM))
        for q, path, site in p.connects:
            label = f"connect -> {q.type}"
            print(f"  {label}{' ' * max(1, 32 - len(label))}" + paint(f"{site.file}:{site.line}  \"{path}\"", DIM))
        for n in p.notes:
            print(paint(f"  note: {n}", YEL))
    return 0


def cmd_gen(a):
    procs = scan(a.src)
    text = generate(procs, a.src.replace("\\", "/"), __version__)
    if a.output:
        open(a.output, "w", encoding="utf-8", newline="\n").write(text)
        rules = sum(len(needed(p)) for p in procs)
        print(f"wrote {a.output}: {len(procs)} types, {rules} ability rules, "
              f"{sum(len(p.connects) for p in procs)} channel rules")
    else:
        sys.stdout.write(text)
    return 0


def cmd_check(a):
    procs = scan(a.src)
    pol = parse(open(a.policy, encoding="utf-8").read())
    rows = check(procs, pol)
    order = {"missing": 0, "unused": 1, "wide": 2, "unknown": 3}
    color = {"missing": RED, "unused": YEL, "wide": YEL, "unknown": DIM}
    print(paint(f"keycard check {a.policy}", BOLD) + f" against {a.src}")
    for kind, t, ab, msg in sorted(rows, key=lambda r: (order[r[0]], r[1], r[2])):
        print(f"  {paint(kind.ljust(8), color[kind])} {t:<14} {ab:<18} {msg}")
    unused_priv = sum(1 for r in rows if r[0] == "unused" and "privileged" in r[3])
    missing = sum(1 for r in rows if r[0] == "missing")
    print(f"{missing} missing, {unused_priv} privileged abilities granted but unused, "
          f"{sum(1 for r in rows if r[0] == 'wide')} wider than needed")
    return 1 if missing or unused_priv else 0


def cmd_diff(a):
    old = parse(open(a.old, encoding="utf-8").read())
    new = parse(open(a.new, encoding="utf-8").read())
    rows = diff(old, new)
    print(paint(f"keycard diff {a.old} -> {a.new}", BOLD))
    if not rows:
        print("  no change in abilities or channels")
    fail = False
    for op, t, ab, sub, priv in rows:
        label = f"{ab}:{fmt_sub(ab, sub)}" if sub else ab
        tag = " (privileged)" if priv else ""
        if op in ("+", "~+"):
            word = "gains" if op == "+" else "widens"
            print(paint(f"  + {t:<14} {word} {label}{tag}", RED if priv else YEL))
            why = new.get("why", {}).get((t, ab))
            if why:
                print(paint(f"      because {why}", DIM))
            fail |= a.fail_on == "any" or (a.fail_on == "privileged" and priv)
        else:
            word = "loses" if op == "-" else "narrows"
            print(paint(f"  - {t:<14} {word} {label}", GRN))
    if fail:
        print(paint("review required: this change grants new privileged abilities", RED))
    return 1 if fail else 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="keycard", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=f"keycard {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scan"); s.add_argument("src"); s.set_defaults(fn=cmd_scan)
    g = sub.add_parser("gen"); g.add_argument("src"); g.add_argument("-o", "--output"); g.set_defaults(fn=cmd_gen)
    c = sub.add_parser("check"); c.add_argument("src"); c.add_argument("policy"); c.set_defaults(fn=cmd_check)
    d = sub.add_parser("diff"); d.add_argument("old"); d.add_argument("new")
    d.add_argument("--fail-on", choices=("privileged", "any", "none"), default="privileged"); d.set_defaults(fn=cmd_diff)
    sub.add_parser("abilities").set_defaults(fn=lambda a: [print(f"{k:<24}{'privileged' if v[0] else '':<12}{v[2]}")
                                                           for k, v in ABILITIES.items()] and 0)
    a = ap.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
