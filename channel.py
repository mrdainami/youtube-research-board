"""Find an own-channel video to reference when developing an idea."""
import re


def reference(rows, handle, text, exclude=""):
    terms = set(re.findall(r"\w{3,}", text.lower())) - {
        "the",
        "how",
        "your",
        "with",
        "and",
        "for",
        "video",
    }
    matches = []
    for row in rows:
        if row.get("handle") != handle or row["id"] == exclude:
            continue
        overlap = terms.intersection(re.findall(r"\w{3,}", row["title"].lower()))
        if overlap:
            matches.append((len(overlap), row.get("score") or 0, row["id"], row))
    return max(matches)[-1] if matches else None
