"""Offline evidence coverage for paired transit histories. No model is run."""

from collections import Counter
from math import log1p
import re

import history


def tokens(text):
    # Keep alias and retired code suffixes attached to their names.
    return re.findall(r"[a-z0-9]+(?:[.-][a-z0-9]+)*", text.lower())


class BM25:
    """One query per target. Equal scores retain the original record order."""

    def __init__(self, rows):
        self.docs = [(row["id"], Counter(tokens(row["text"]))) for row in rows]
        df = Counter(term for _, counts in self.docs for term in counts)
        self.idf = {t: log1p((len(rows) - n + .5) / (n + .5)) for t, n in df.items()}
        self.mean = sum(c.total() for _, c in self.docs) / len(rows)

    def ranked(self, cue):
        terms = [t for t in dict.fromkeys(tokens(cue)) if t in self.idf]

        def score(doc):
            counts = doc[1]
            norm = 1.2 * (.25 + .75 * counts.total() / self.mean)
            return sum(self.idf[t] * counts[t] * 2.2 / (counts[t] + norm)
                       for t in terms if t in counts)

        return [key for key, _ in sorted(self.docs, key=score, reverse=True)]


def follow(rows, cue):
    """Trace exact public identifiers, retaining both conflicting policies."""
    query = {t for t in tokens(cue) if re.fullmatch(r"[a-z]+\.\d{4}", t)}
    found = set()
    for role, next_pattern in (("qa", r"x\d{4}"), ("migration", r"[a-z]+-\d{4}"),
                               ("spec", None)):
        links = set()
        for row in rows:
            if row["role"] != role:
                continue
            words = tokens(row["text"])
            if query.intersection(words):
                found.add(row["id"])
                if next_pattern:
                    links.update(t for t in words if re.fullmatch(next_pattern, t))
        query = links
    return found


def retrieve(rows, targets):
    """Only public rows and target cues enter these methods."""
    index = BM25(rows)
    ranking = {case: index.ranked(cue) for case, cue in targets.items()}
    for k in (4, 32, 192):
        yield f"BM25 top {k}", {case: set(ids[:k]) for case, ids in ranking.items()}
    yield "Follow IDs", {case: follow(rows, cue) for case, cue in targets.items()}
    ids = {row["id"] for row in rows}
    yield "All records", dict.fromkeys(targets, ids)


def summarize(seeds, size=512):
    """Score each target separately and charge shared records once per archive."""
    stats = {}
    for seed in seeds:
        for switched in (False, True):
            a = history.build(seed, size, switched=switched)
            for label, retrieved in retrieve(a["records"], a["targets"]):
                counts = stats.setdefault(label, Counter())
                complete = sum(set(ids) <= retrieved[key] for key, ids in a["answers"].items())
                n = len(a["targets"])
                counts.update(targets=n, covered=complete, releases=1,
                              all_covered=int(complete == n),
                              distinct=len(set.union(*retrieved.values())))
    return stats


if __name__ == "__main__":
    for title, seeds in (("Replay seed 41", [41]), ("Additional seeds 42–49", range(42, 50))):
        print(f"\n{title} • both histories, 1,536 rows each")
        print(f"{'Method':<15} {'Targets':>8} {'Releases':>10} {'Mean rows/release':>20}")
        for name, c in summarize(seeds).items():
            print(f"{name:<15} {c['covered']:>4}/{c['targets']:<3}"
                  f" {c['all_covered']:>6}/{c['releases']:<3}"
                  f" {c['distinct']/c['releases']:>19.1f}")
