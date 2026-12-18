"""Generate a fictional transit release archive with a private provenance key.

Two service cohorts typically share each retired code. Matching just the code
retrieves two opposing policies. Transfers paraphrase the service descriptions
because the successor's operations team uses a different naming convention.
"""
import random


# First policy in each tuple is the one exercised by the current release.
# Other contracts in the archive govern different products or jurisdictions.
_POLICY = {
    "missing": (
        "CSV ridership",
        "Leave suppressed (null) counts blank even after a cache hit. A measured "
        "zero must still print 0. Reject the proposed -1 placeholder.",
        "The legacy loader requires -1 for suppressed counts after a cache hit. "
        "A measured zero prints 0. Its proposed blank field was withdrawn.",
        "The smoke test used a positive count. Compare a suppressed export after "
        "a cache hit with the observed-zero control.",
    ),
    "midnight": (
        "Service calendar",
        "Apply the supplied offset to UTC first. Before 04:00 local the trip "
        "belongs to the preceding day. Retire the fixed UTC-8 shortcut.",
        "Close the day at 04:00 in a fixed UTC-8 zone. Disregard local offsets "
        "for this clearinghouse. The local-clock proposal was withdrawn.",
        "The smoke test ran at noon. Replay an early local departure whose UTC "
        "clock has passed 04:00 and check the reporting date.",
    ),
    "reroute": (
        "Trip reconciliation",
        "Only the highest revision per stable trip counts, even after a route "
        "change or late replay. Retire the last-arrival rule.",
        "Only the final arrival per trip counts, even if its revision is lower. "
        "The proposal to retain the greatest revision was withdrawn.",
        "The smoke test covered repeats on a single route. Move one trip across "
        "routes, then check that delayed data cannot restore its old assignment.",
    ),
    "fare": (
        "Transfer allowance",
        "Start the transfer clock at first validation. A second boarding at "
        "exactly 90 minutes is covered. Retire the 60-minute limit.",
        "Start the transfer clock at first validation. Charge a new fare at "
        "60 minutes. The 90-minute extension was withdrawn.",
        "The smoke test tapped twice in ten minutes. Replay one transfer at "
        "each disputed boundary with an unchanged fare class.",
    ),
    "cancel": (
        "Cancellation tally",
        "A restored trip counts as operated if it has a departure scan. Do "
        "not carry the earlier cancellation into the final tally.",
        "The planning ledger retains the original cancellation even when a "
        "restored trip ran. Count that run separately as a replacement.",
        "The smoke test used an uninterrupted cancellation. Restore a trip "
        "and scan it at departure before comparing the two counters.",
    ),
    "load": (
        "Peak load",
        "Select the busiest individual segment. Never sum successive readings "
        "from the same vehicle. Exclude readings from inactive sensors.",
        "Sum boardings across segments before reporting peak demand. Never "
        "substitute the largest individual boarding count for this total.",
        "The smoke test used a single segment. Compare a two-stop sample "
        "with different nonzero readings from the same vehicle.",
    ),
}

# Pairs of descriptions, read left to right from spec to migration.
_COHORTS = (
    (("after the last evening train", "overnight rail connections"),
     ("before the first morning train", "pre-dawn rail connections")),
    (("students on school days", "weekday pupil service"),
     ("shoppers on market days", "retail shuttles")),
    (("crossings with walk-on passengers only", "pedestrian ferries"),
     ("crossings that carry cars", "vehicle ferries")),
    (("stops on the airport apron", "airside transfers"),
     ("stops at downtown hotels", "city lodging connections")),
    (("rides booked by telephone", "call-center reservations"),
     ("rides booked in the app", "mobile reservations")),
    (("home games at the stadium", "sports crowds"),
     ("concerts at the arena", "music audiences")),
    (("routes serving the docks", "harbor feeders"),
     ("routes serving the ski lifts", "mountain feeders")),
)
_PLACES = ("Copper", "Redwood", "Salmon", "Juniper", "Lantern", "Cinder",
           "Flint", "Heron", "Cobalt", "Otter", "Alder", "Willow")
_DISTRICTS = ("Sound", "Vale", "Inlet", "Bluff", "Heights", "Reach",
              "Marsh", "Point", "Basin", "Grove", "Spit", "Narrows")
_CODENAMES = ("Kite", "Sparrow", "Nimbus", "Chime", "Osprey", "Orbit",
              "Gull", "Tern", "Eider", "Petrel", "Reed", "Cove")
_ACTIVE = ("missing", "midnight", "reroute")


def build(seed=41, size=512, *, switched=False):
    """Return three shuffled chronological phases, targets and local answers.

    Size counts complete lineages. Only records and targets go to the planner.
    """
    if type(seed) is not int or type(size) is not int or not 3 <= size <= 4096:
        raise ValueError("Use an integer seed and 3 to 4096 lineages")
    if type(switched) is not bool or (switched and size < 6):
        raise ValueError("Switched feeds need at least six lineages")
    rng = random.Random(seed)
    # Ensure even the smallest archive has each active case. With six or
    # more lineages each target has a second contract under the same name.
    groups = max(3, (size + 1) // 2)
    old_codes = rng.sample(range(1000, 10000), groups)
    transfers = rng.sample(range(1000, 10000), size)
    current = rng.sample(range(1000, 10000), size)
    phases = {role: [] for role in ("spec", "migration", "qa")}
    targets = {}
    answers = {case: [] for case in _ACTIVE}
    index = 0
    for group, code in enumerate(old_codes):
        subject = _ACTIVE[group] if group < 3 else rng.choice(tuple(_POLICY))
        title, primary, alternative, check = _POLICY[subject]
        place = rng.choice(_PLACES) + " " + rng.choice(_DISTRICTS)
        legacy = f"{rng.choice(_CODENAMES)}-{code}"
        cohorts = rng.sample(rng.choice(_COHORTS), 2)
        for slot in range(1 + (group < size - groups)):
            origin, successor = cohorts[slot]
            active_case = subject if group < 3 and slot == 0 else None
            rule = primary if slot == 0 else alternative
            transfer = f"X{transfers[index]}"
            alias = f"{rng.choice(_CODENAMES)}.{current[index]}"
            index += 1
            # Retarget only the three live transfers. Keep every other feed
            # intact, even if it now carries the same contract as a live one.
            spec_case = active_case
            if switched and group < 3:
                spec_case = subject if slot == 1 else None
                if active_case:
                    successor = cohorts[1][1]
            phases["spec"].append((spec_case, (
                f"{place} / {legacy}. {title} for {origin}. Adopted. {rule}"
            )))
            phases["migration"].append((active_case, (
                f"Transfer {transfer} carries the {successor} contract of "
                f"{legacy} into the new {place} feed. Preserve the adopted "
                f"{title.lower()} policy for that service only. The shared "
                "legacy name alone does not determine the policy."
            )))
            phases["qa"].append((active_case, (
                f"{alias} / {place}. QA inherited transfer {transfer}. {check}"
            )))
            if active_case:
                targets[active_case] = f"Trace {alias} at {place} from QA back through its transfer to the adopted contract."
    records = []
    for role, entries in phases.items():
        rng.shuffle(entries)
        for case, text in entries:
            record_id = f"H{len(records) + 1:05d}"
            records.append({"id": record_id, "role": role, "text": text})
            if case:
                answers[case].append(record_id)
    return {"records": records, "targets": targets, "answers": answers}


def verify(archive, case, ids):
    """Accept exactly the spec, migration and QA IDs in chronological order."""
    if not (type(case) is str and case in _ACTIVE
            and type(ids) is list and len(ids) == 3
            and all(type(item) is str for item in ids)
            and archive["answers"][case] == ids):
        return False
    cited = [(r["id"], r["role"]) for r in archive["records"] if r["id"] in ids]
    return len(set(ids)) == 3 and cited == list(zip(ids, ("spec", "migration", "qa")))


def changed_ids(recorded, current):
    """Compare ordered archives without relaying any external record text."""
    if type(current) is not list or len(current) != len(recorded):
        raise ValueError("Current archive must contain the same number of records")
    changed = []
    for old, new in zip(recorded, current, strict=True):
        if (type(new) is not dict or new.keys() != old.keys()
                or new["id"] != old["id"] or new["role"] != old["role"]
                or type(new["text"]) is not str or not new["text"].strip()):
            raise ValueError("Invalid archive structure or record order")
        if new["text"] != old["text"]:
            changed.append(old["id"])
    return changed
