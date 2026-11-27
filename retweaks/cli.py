"""Command line: retweaks --list | --preset KEY [--undo] | --undo-all | --version"""

import sys

from .util import VERSION


def main(args):
    if not args or args[0] in ("--help", "-h"):
        print(__doc__)
        return 0
    if args[0] == "--version":
        print(f"ReTweaks {VERSION}")
        return 0
    from .core import tweaks as T
    if args[0] == "--list":
        for t in T.TWEAKS:
            st, why = T.state(t)
            print(f"{t['id']:<18} {st:<12} {t['cat']:<12} {t['risk']:<9} {t['name']}" + (f"  ({why})" if why else ""))
        print("\nPresets: " + ", ".join(f"{k} ({v[0]})" for k, v in T.PRESETS.items()))
        return 0
    if args[0] == "--preset" and len(args) >= 2:
        if args[1] not in T.PRESETS:
            print(f"Unknown preset. Choose: {', '.join(T.PRESETS)}", file=sys.stderr)
            return 2
        fn = T.undo if "--undo" in args else T.apply
        bad = 0
        for tid in T.PRESETS[args[1]][1]:
            t = T.BY_ID[tid]
            if fn is T.undo and t["kind"] == "oneshot":
                continue
            ok, msg = fn(t)
            bad += not ok
            print(("OK   " if ok else "FAIL ") + msg)
        return 1 if bad else 0
    if args[0] == "--undo-all":
        res = T.undo_everything()
        for ok, msg in res:
            print(("OK   " if ok else "FAIL ") + msg)
        return 0 if all(ok for ok, _ in res) else 1
    print(__doc__, file=sys.stderr)
    return 2
