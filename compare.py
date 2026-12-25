"""Turn per-item offers into one clear recommendation."""
from itertools import combinations

import config
import units


def build_plan(items, offers_by_item):
    """
    items: list of item dicts (name, qty, size)
    offers_by_item: list (same order) of {store_key: offer}
    """
    n = len(items)
    # like-for-like: every offer priced for the same amount (per kg / litre / piece)
    bases = units.enrich(items, offers_by_item)
    stores = sorted({s for offers in offers_by_item for s in offers})
    per_store = {}
    for s in stores:
        found, missing, total, pay = [], [], 0.0, 0.0
        for item, offers in zip(items, offers_by_item):
            if s in offers:
                found.append(item["name"])
                total += offers[s]["compare_cost"]
                pay += offers[s]["pay_total"]
            else:
                missing.append(item["name"])
        per_store[s] = {"total": round(total, 2), "pay_total": round(pay, 2), "found": found, "missing": missing}

    not_found_anywhere = [it["name"] for it, o in zip(items, offers_by_item) if not o]
    plan = {"items": items, "offers": offers_by_item, "per_store": per_store, "bases": bases,
            "not_found": not_found_anywhere, "best": None, "split": None,
            "saving": None, "compared_with": None, "stores_checked": stores}
    if not stores:
        return plan

    # Best single store: cover the most items, then lowest total
    max_cover = max(len(v["found"]) for v in per_store.values())
    best_cover = [s for s, v in per_store.items() if len(v["found"]) == max_cover]
    best = min(best_cover, key=lambda s: per_store[s]["total"])
    plan["best"] = best

    # Saving: only compare stores that have the same items (fair comparison)
    if len(best_cover) > 1:
        worst = max(best_cover, key=lambda s: per_store[s]["total"])
        diff = per_store[worst]["total"] - per_store[best]["total"]
        if diff > 0.009:
            plan["saving"] = round(diff, 2)
            plan["compared_with"] = worst

    # Split across two stores if it clearly saves money
    best_total = per_store[best]["total"]
    best_split = None
    for a, b in combinations(stores, 2):
        lines, total, covered = [], 0.0, 0
        for item, offers in zip(items, offers_by_item):
            options = [(s, offers[s]) for s in (a, b) if s in offers]
            if not options:
                continue
            s, off = min(options, key=lambda x: x[1]["compare_cost"])
            lines.append({"item": item["name"], "store": s, "line_total": off["compare_cost"]})
            total += off["compare_cost"]
            covered += 1
        if covered < max_cover:
            continue
        if best_split is None or total < best_split["total"]:
            best_split = {"stores": [a, b], "total": round(total, 2), "lines": lines}
    if best_split:
        save = best_total - best_split["total"]
        threshold = max(config.SPLIT_MIN_SAVING_AED, 0.08 * best_total)
        if save >= threshold:
            best_split["saving"] = round(save, 2)
            plan["split"] = best_split
    return plan
