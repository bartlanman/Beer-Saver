#!/usr/bin/env python3
"""
Beer Saver admin watch: separate setup mistakes from real loss, every morning.

BeerSAVER rolls every problem into one "slippage" number. Most of the big
numbers are setup mistakes (a tap left on *EMPTY, a beer on the wrong tap, a
Toast button that isn't linked), not staff. This script reads yesterday from
the Beer Saver API and sorts each problem into one of two lists:

  ADMIN  - fix in Beer Saver / Toast. Nobody on the floor did anything wrong.
  FLOOR  - what is left after setup is clean: beer poured that nobody rang.

Read only: it never changes anything in Beer Saver.
Credentials: same env vars / Keychain items as tap_sync.py.

  python3 admin_watch.py                 # yesterday
  python3 admin_watch.py --date 2026-12-16

UNTESTED against the live Variance/Sales endpoints: field names follow the
API document (docs/10-api.md). Run it by hand once and check the output.
"""
import argparse, base64, datetime, json, os, subprocess, sys, urllib.request
from pathlib import Path

BRANCH_ID = 1392
BS_API = f"https://api.usbeersaver.com/api/{BRANCH_ID}"
OUT = Path(os.environ.get("ADMIN_WATCH_OUT", Path.home() / "BeerSaver" / "admin-watch"))
FLOOR_PCT = float(os.environ.get("ADMIN_WATCH_FLOOR_PCT", "8"))   # flag beers worse than -8%


def secret(name, keychain_service):
    v = os.environ.get(name)
    if v:
        return v
    try:
        return subprocess.run(["security", "find-generic-password", "-s", keychain_service, "-w"],
                              capture_output=True, text=True, check=True).stdout.strip()
    except Exception:
        sys.exit(f"Missing credential {name} (env var or Keychain service '{keychain_service}')")


def get(path, user, pw):
    req = urllib.request.Request(f"{BS_API}/{path}")
    req.add_header("Authorization", "Basic " + base64.b64encode(f"{user}:{pw}".encode()).decode())
    req.add_header("Accept", "application/json")
    with urllib.request.urlopen(req, timeout=60) as r:
        raw = r.read()
    data = json.loads(raw) if raw.strip() else []
    return data if isinstance(data, list) else data.get("Data") or data.get("data") or [data]


def f(row, *names, default=None):
    """Case-insensitive field lookup; the API document isn't consistent about casing."""
    low = {k.lower(): v for k, v in row.items()}
    for n in names:
        if n.lower() in low and low[n.lower()] not in (None, ""):
            return low[n.lower()]
    return default


def num(x):
    try:
        return float(str(x).replace(",", ""))
    except (TypeError, ValueError):
        return 0.0


def check(day, user, pw):
    y, d = day.year, day.timetuple().tm_yday
    variance = get(f"Variance?Year={y}&Day={d}", user, pw)
    sales = get(f"Sales?Year={y}&Day={d}", user, pw)
    inventory = get("Inventory", user, pw)

    admin, floor = [], []
    rows = [{"beer": f(r, "BeverageName", "Beverage", default="?"),
             "poured": num(f(r, "Poured", default=0)), "sold": num(f(r, "Sold", default=0))} for r in variance]
    for r in rows:
        r["var"] = r["sold"] - r["poured"]

    # 1. A tap marked *EMPTY that pours: someone changed a keg but didn't put the beer on that tap.
    for r in rows:
        if r["beer"].strip("* ").upper() == "EMPTY" and r["poured"] > 2:
            admin.append(f"{r['poured']:.0f} oz poured on a tap marked *EMPTY. Check ON TAP: put the real "
                         "beer on that tap with the time it went on (Variance > View Timeline shows which tap).")

    # 2. Sold but never poured: the beer is on the wrong tap in ON TAP (or the button is linked to the wrong beer).
    for r in rows:
        if r["sold"] > 0 and r["poured"] < 1 and r["beer"].upper() != "*EMPTY":
            admin.append(f"{r['beer']}: {r['sold']:.0f} oz rung, nothing poured. It is on the wrong tap in ON TAP "
                         "(or its Toast button is linked to the wrong beer).")

    # 3. Mirror pair: one beer up by about what another is down = swapped taps or buttons.
    ups = [r for r in rows if r["var"] > 16]
    downs = [r for r in rows if r["var"] < -16 and r["beer"].upper() != "*EMPTY"]
    for u in ups:
        for dn in downs:
            if abs(u["var"] + dn["var"]) <= 0.25 * u["var"]:
                admin.append(f"{u['beer']} (+{u['var']:.0f} oz) mirrors {dn['beer']} ({dn['var']:.0f} oz): "
                             "likely swapped taps or buttons. Check ON TAP and LINKING for both.")

    # 4. Poured but nothing rung at all: usually an unlinked Toast button or the wrong beer on the tap.
    for r in rows:
        if r["poured"] > 16 and r["sold"] < 1 and r["beer"].upper() != "*EMPTY":
            admin.append(f"{r['beer']}: {r['poured']:.0f} oz poured, nothing rung. Check its Toast buttons are "
                         "linked in LINKING and that this beer is really on that tap.")

    # 5. Toast sales that Beer Saver couldn't tie to a beer = unlinked buttons.
    unlinked = {}
    for s in sales:
        if not f(s, "BeverageID", "BeverageName"):
            name = f(s, "PLUName", "PLU", default="?")
            unlinked[name] = unlinked.get(name, 0) + int(num(f(s, "Quantity", default=1)) or 1)
    for name, qty in sorted(unlinked.items(), key=lambda kv: -kv[1]):
        admin.append(f"Toast button '{name}' sold {qty}x but isn't linked to a beer. Link it in LINKING.")

    # 6. Keg bookkeeping: beer on tap but the keg reads empty = keg change not entered (use UPDATE or Retap).
    for t in inventory:
        beer = f(t, "BeverageName", default="")
        if beer and beer.upper() != "*EMPTY":
            amt = f(t, "CurrentKegAmtRemaining")
            if amt is None or num(amt) <= 0:
                admin.append(f"{f(t, 'Description', default='?')} ({beer}): keg reads empty. If a new keg went on, "
                             "enter it (ON TAP > UPDATE, or Retap Same Beer Keg) at the time it was changed.")

    # What's left is real: beers losing more than FLOOR_PCT once setup problems are excluded.
    flagged = {a.split(":")[0] for a in admin}
    for r in sorted(rows, key=lambda r: r["var"]):
        if r["poured"] > 32 and r["sold"] > 0 and r["beer"] not in flagged:
            pct = 100 * r["var"] / r["poured"]
            if pct <= -FLOOR_PCT:
                floor.append(f"{r['beer']}: {-r['var']:.0f} oz poured but not rung ({pct:.0f}%). "
                             "Open its oz Variance in the portal to see the times of the unrung pours.")

    total_p = sum(r["poured"] for r in rows)
    total_s = sum(r["sold"] for r in rows)
    lines = [f"Beer Saver admin watch, {day:%a %b %d, %Y}",
             f"Poured {total_p:,.0f} oz, rung {total_s:,.0f} oz, "
             f"variance {total_s - total_p:,.0f} oz ({100 * (total_s - total_p) / total_p:.1f}%)" if total_p else "No pours.",
             "", "ADMIN (setup to fix, not anyone's fault):"]
    lines += [f"  - {a}" for a in admin] or ["  - none"]
    lines += ["", f"FLOOR (real unrung beer, worse than -{FLOOR_PCT:.0f}%):"]
    lines += [f"  - {x}" for x in floor] or ["  - none"]
    return "\n".join(lines), bool(admin)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", help="YYYY-MM-DD (default: yesterday)")
    a = ap.parse_args()
    day = datetime.date.fromisoformat(a.date) if a.date else datetime.date.today() - datetime.timedelta(days=1)
    user = secret("BEERSAVER_USER", "beersaver-api-user")
    pw = secret("BEERSAVER_PASS", "beersaver-api-pass")
    text, has_admin = check(day, user, pw)
    print(text)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{day:%Y-%m-%d}.txt").write_text(text + "\n")
    if has_admin and sys.platform == "darwin":  # Mac notification only when there's setup to fix
        subprocess.run(["osascript", "-e", 'display notification "Setup fixes needed: see admin-watch" '
                        'with title "Beer Saver"'], check=False)


if __name__ == "__main__":
    main()
