# 11. Admin errors vs. real loss

The variance number blends two very different things:

- **Admin errors**: Beer Saver or Toast is set up wrong. The beer was sold, or it's sitting in the keg, but the report can't see it. Fix the setup. Nobody on the floor did anything wrong.
- **Real loss**: beer left a keg and nobody rang it.

Clean up the admin errors first, every day, before anyone talks to staff. What's left after that is a fair conversation.

## Daily check (automated)

`sync/admin_watch.py` runs on the Mac mini each morning. It reads yesterday from the API and writes two lists to `~/BeerSaver/admin-watch/<date>.txt`:

- **ADMIN**: setup to fix. You get a Mac notification when this list isn't empty.
- **FLOOR**: beers still losing more than 8% once setup problems are excluded.

It only reads data. It never changes Beer Saver.

```bash
python3 sync/admin_watch.py               # yesterday
python3 sync/admin_watch.py --date 2026-12-16
```

To schedule it, add a LaunchAgent that runs it at 9 AM. The setup is the same as for `tap_sync.py`; see [INSTALL-Mac-mini.md](../sync/INSTALL-Mac-mini.md).

## The admin errors to look for

| Sign in Beer Saver | What happened | Fix |
|--------------------|---------------|-----|
| Pours on **\*EMPTY** | A keg went on a tap, but the tap still shows \*EMPTY in ON TAP. All of its pours count as loss. | ON TAP → UPDATE that tap to the real beer, using the time it went on. |
| A beer **sold but 0 poured**, often with a tap showing 100% full for days | The beer is set to the wrong tap. Its real pours land on another tap (often an \*EMPTY one). | Move the beer to the tap it's actually on. |
| **Two beers mirror each other** (+X and −X) | Taps or buttons are swapped between them. | Check ON TAP and LINKING for both beers. |
| **Poured, nothing rung, −100%** for a beer that's selling | One of its Toast buttons isn't linked. Base items without a size (e.g. "Hornig [Showroom Beer]", "Sixth Lord IPA [Foundry Beer]") and pitchers are the usual gaps. | LINKING: link it, or remove the size-less button from Toast so staff must pick a size. |
| ON TAP shows **Keg Rollover: N** or **No Keg** | The keg ran past its size and no new keg was entered. Beer Saver guessed. | Enter the change (ON TAP → UPDATE, or Retap Same Beer Keg). |
| **Off-hours pours** before open | Line cleaning, keg change foam | Move them to Line Cleaning or Adjustment (Blown Keg / Foam). |

### Where keg changes show up

- **Keg Change History** lists only beer changes made with **UPDATE**.
- **Retap Same Beer Keg** has its own "Keg last changed" column. A tap showing `N/A` or an old date there, with a Keg Rollover on ON TAP, has had no keg change entered at all.

Check both pages before deciding a keg change "didn't stick".

## Real loss: what the timeline shows

When you match every pour to sales of the same beer within a couple of hours, the unmatched pours fall into a few groups:

| Pour size with no sale | Usually | What helps |
|------------------------|---------|------------|
| under 6 oz | Tasters, foam, top-offs | A $0 **Taster** button linked in Beer Saver |
| 6–12 oz | Half pours, comps, staff | $0 **Comp** / **Staff** buttons, linked |
| 12–20 oz, no sale at all | Unrung pints | Individual Toast logins, so the timeline shows who rang what |
| 30 oz and up | Keg-change foam, pitchers, crowlers | Move foam to Adjustment; link pitcher and crowler buttons |

### Shared logins hide everything

If most Toast sales are rung under one shared login, Beer Saver can show **when** and **which tap** a pint went unrung, but not **who** poured it. Give each bartender their own Toast login. The same goes for the Beer Saver app: if every keg change is logged under the owner's name, nobody can see who forgot one.
