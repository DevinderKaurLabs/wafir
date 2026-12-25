"""Per-unit prices, so different pack sizes are compared fairly.

Every offer gets a price per kg, per litre or per piece, worked out from the pack size shown on
the store page. Stores are then compared on what the SAME amount costs at each one (the amount
the person asked for, or the usual pack size when they didn't say). What they would actually pay
at the till for whole packs is kept alongside.
"""
import math
import re
import statistics

# unit word -> (base unit, multiplier to the base)
_UNITS = {
    "kg": ("kg", 1.0), "kgs": ("kg", 1.0), "kilo": ("kg", 1.0), "kilos": ("kg", 1.0), "kilogram": ("kg", 1.0),
    "kilograms": ("kg", 1.0), "g": ("kg", 0.001), "gm": ("kg", 0.001), "gms": ("kg", 0.001), "gr": ("kg", 0.001),
    "gram": ("kg", 0.001), "grams": ("kg", 0.001), "gramme": ("kg", 0.001),
    "l": ("L", 1.0), "lt": ("L", 1.0), "ltr": ("L", 1.0), "ltrs": ("L", 1.0), "litre": ("L", 1.0),
    "litres": ("L", 1.0), "liter": ("L", 1.0), "liters": ("L", 1.0),
    "ml": ("L", 0.001), "cl": ("L", 0.01),
    "pc": ("pc", 1.0), "pcs": ("pc", 1.0), "piece": ("pc", 1.0), "pieces": ("pc", 1.0), "count": ("pc", 1.0),
    "ct": ("pc", 1.0), "pack": ("pc", 1.0), "eggs": ("pc", 1.0), "egg": ("pc", 1.0), "rolls": ("pc", 1.0),
    "roll": ("pc", 1.0), "sachets": ("pc", 1.0), "bags": ("pc", 1.0), "tablets": ("pc", 1.0),
    "pods": ("pc", 1.0), "capsules": ("pc", 1.0), "nappies": ("pc", 1.0), "diapers": ("pc", 1.0),
    "wipes": ("pc", 1.0), "sheets": ("pc", 1.0), "units": ("pc", 1.0), "s": ("pc", 1.0),
}
_WORD = "|".join(sorted((re.escape(k) for k in _UNITS), key=len, reverse=True))
_NUM = r"(\d+(?:[.,]\d+)?)"
# "6 x 200 ml", "6x1.5L", "12 × 330ml"
_MULTI = re.compile(rf"(\d+)\s*[x×*]\s*{_NUM}\s*({_WORD})\b", re.I)
# "200 ml x 6"
_MULTI_AFTER = re.compile(rf"{_NUM}\s*({_WORD})\b\s*[x×*]\s*(\d+)\b", re.I)
_SINGLE = re.compile(rf"{_NUM}\s*({_WORD})\b", re.I)
_PACK_OF = re.compile(r"(?:pack|box|tray|set)\s+of\s+(\d+)", re.I)
_APOS_S = re.compile(r"\b(\d+)\s*'\s*s\b", re.I)  # "30's"

LABEL = {"kg": "per kg", "L": "per litre", "pc": "each"}


def _num(s):
    return float(s.replace(",", "."))


def _candidates(t):
    """Every size the text states, in order of trust: multipacks, then weight/volume, then counts."""
    out = []
    for m in _MULTI.finditer(t):
        unit, mult = _UNITS[m.group(3).lower()]
        out.append((round(int(m.group(1)) * _num(m.group(2)) * mult, 6), unit))
    for m in _MULTI_AFTER.finditer(t):
        unit, mult = _UNITS[m.group(2).lower()]
        out.append((round(int(m.group(3)) * _num(m.group(1)) * mult, 6), unit))
    singles = []
    for m in _SINGLE.finditer(t):
        unit, mult = _UNITS[m.group(2).lower()]
        amt = _num(m.group(1)) * mult
        if amt > 0:
            singles.append((round(amt, 6), unit))
    for kind in ("kg", "L", "pc"):
        out += [x for x in singles if x[1] == kind]
    for m in list(_PACK_OF.finditer(t)) + list(_APOS_S.finditer(t)):
        out.append((float(m.group(1)), "pc"))
    return out


def parse_amount(text, prefer=None):
    """'Almarai Milk 2L' -> (2.0, 'L'); '6 x 200ml' -> (1.2, 'L'); '30 pcs' -> (30.0, 'pc').
    With prefer='pc', 'Eggs 15 pieces 1 kg' -> (15.0, 'pc'). None when no size can be read."""
    if not text:
        return None
    found = _candidates(str(text))
    if prefer:
        for x in found:
            if x[1] == prefer:
                return x
    return found[0] if found else None


def _offer_amount(off, prefer=None):
    """Pack size of an offer, from the pack text first, then the product name."""
    if prefer:
        for field in ("pack", "product"):
            got = parse_amount(off.get(field), prefer)
            if got and got[1] == prefer:
                return got
    for field in ("pack", "product"):
        got = parse_amount(off.get(field))
        if got:
            return got
    return None


def _wanted(item, offers):
    """The amount to compare on: what was asked for, else the usual pack size at these stores."""
    asked = parse_amount(item.get("size"))
    qty = max(1, int(item.get("qty") or 1))
    if asked:
        return asked[0] * qty, asked[1], "asked"
    packs = [a for a in (_offer_amount(o) for o in offers.values()) if a]
    if not packs:
        return None
    units = [u for _, u in packs]
    unit = max(set(units), key=units.count)
    amounts = [a for a, u in packs if u == unit]
    if unit == "pc" and qty > 1 and all(a == 1 for a in amounts):
        return float(qty), "pc", "asked"  # "30 eggs" sold one by one
    usual = statistics.median_low(amounts)
    return usual * qty, unit, "usual"


def _fmt_amount(amount, unit):
    if unit == "kg":
        return f"{amount * 1000:g} g" if amount < 1 else f"{amount:g} kg"
    if unit == "L":
        return f"{amount * 1000:g} ml" if amount < 1 else f"{amount:g} L"
    return f"{amount:g} pcs"


def enrich(items, offers_by_item):
    """Add per-unit prices and a like-for-like cost to every offer (in place). Returns the
    comparison basis per item, e.g. {"amount": 2, "unit": "L", "label": "2 L", "basis": "asked"}."""
    bases = []
    for item, offers in zip(items, offers_by_item):
        want = _wanted(item, offers)
        basis = None
        if want:
            amount, unit, how = want
            basis = {"amount": amount, "unit": unit, "label": _fmt_amount(amount, unit), "basis": how}
        for off in offers.values():
            off.setdefault("pay_total", off["line_total"])
            got = _offer_amount(off, basis["unit"] if basis else None)
            off["unit_price"] = off["unit"] = off["unit_label"] = None
            off["compare_cost"] = off["line_total"]
            off["size_note"] = None
            if not got or not basis or got[1] != basis["unit"]:
                continue
            pack_amt, unit = got
            per = off["price"] / pack_amt
            off["unit_price"] = round(per, 4)
            off["unit"] = unit
            off["unit_label"] = LABEL[unit]
            off["pack_amount"] = pack_amt
            # what the asked-for amount costs here, at this store's per-unit price
            off["compare_cost"] = round(per * basis["amount"], 2)
            # what they'd really pay: whole packs to cover the amount
            # whole packs to cover the amount; a pack within 15% of it counts as "the same size"
            # (nobody buys two 350 g jars because they asked for 400 g)
            packs = max(1, math.ceil(basis["amount"] / pack_amt - 0.15))
            off["packs"] = packs
            off["line_total"] = off["pay_total"] = round(off["price"] * packs, 2)
            if pack_amt >= 1.5 * basis["amount"]:
                off["size_note"] = f"bigger pack ({_fmt_amount(pack_amt, unit)})"
            elif pack_amt * packs > 1.25 * basis["amount"]:
                off["size_note"] = f"{packs} × {_fmt_amount(pack_amt, unit)}"
        bases.append(basis)
    return bases


def per_unit_text(off):
    """'AED 0.42 each', 'AED 6.25 per litre', 'AED 12.40 per kg' (small units for tiny prices)."""
    if not off.get("unit_price"):
        return ""
    p, u = off["unit_price"], off["unit"]
    if u == "kg" and p < 1:
        return f"AED {p / 10:.2f} per 100 g"
    if u == "L" and p < 1:
        return f"AED {p / 10:.2f} per 100 ml"
    return f"AED {p:.2f} {LABEL[u]}"
