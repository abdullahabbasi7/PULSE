"""Measure the false acceptance rate (FAR) of face check-in on real photos.

Put photos of enrolled people in one folder per person (consent recorded first):

    photos/
      faisal/  1.jpg 2.jpg 3.jpg ...   (at least 4 photos each)
      imran/   ...

Then run, from backend/:

    python -m scripts.measure_far photos --enrol 4

The first --enrol photos of each person form their gallery, as at registration.
Every other photo is a probe. Two measurements are made with the same rules the
check-in route uses (cosine >= MATCH_THRESHOLD and a margin over the runner-up):

* Genuine attempts: a probe against the full gallery. A wrong person or no
  match counts against the false rejection rate (FRR).
* Impostor attempts: a probe against the gallery with its own person removed,
  as if they had never been registered. Any match is a false acceptance.

It also reports the 1:1 false match rate over every probe/other-person pair and,
when no false acceptance is seen, the 95% upper bound 3/n (the rule of three).
Photos are read from disk only; nothing is written to the database.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import cv2
import numpy as np

from app.modules.attendance.ai.face import MATCH_THRESHOLD, MIN_MARGIN, FaceError, cosine, get_engine, identify

IMAGE_TYPES = {".jpg", ".jpeg", ".png", ".webp"}


def embed_folder(folder: Path) -> list[tuple[str, np.ndarray]]:
    engine = get_engine()
    out = []
    for path in sorted(p for p in folder.iterdir() if p.suffix.lower() in IMAGE_TYPES):
        img = cv2.imread(str(path))
        if img is None:
            print(f"skip {path}: not an image", file=sys.stderr)
            continue
        try:
            face = engine.single_face(img)
            problem = engine.quality_problem(img, face)
            if problem:
                raise FaceError(problem)
            out.append((path.name, engine.embed(img, face)))
        except FaceError as error:
            print(f"skip {path}: {error}", file=sys.stderr)
    return out


def measure(root: Path, enrol: int) -> dict:
    gallery: dict[str, list[np.ndarray]] = {}
    probes: list[tuple[str, np.ndarray]] = []
    for person_dir in sorted(p for p in root.iterdir() if p.is_dir()):
        embs = embed_folder(person_dir)
        if len(embs) <= enrol:
            print(f"skip {person_dir.name}: needs more than {enrol} usable photos", file=sys.stderr)
            continue
        gallery[person_dir.name] = [e for _, e in embs[:enrol]]
        probes += [(person_dir.name, e) for _, e in embs[enrol:]]
    if len(gallery) < 2:
        raise SystemExit("Need at least two people with enough usable photos.")

    genuine_ok = genuine_wrong = genuine_none = 0
    impostor_n = impostor_accepted = 0
    pairs_n = pairs_matched = 0
    impostor_scores, genuine_scores = [], []
    for person, probe in probes:
        who, best, _ = identify(probe, gallery)
        genuine_scores.append(max(cosine(probe, e) for e in gallery[person]))
        if who == person:
            genuine_ok += 1
        elif who is None:
            genuine_none += 1
        else:
            genuine_wrong += 1
        others = {k: v for k, v in gallery.items() if k != person}
        who, best, _ = identify(probe, others)
        impostor_n += 1
        impostor_scores.append(best)
        if who is not None:
            impostor_accepted += 1
        for embs in others.values():
            pairs_n += 1
            pairs_matched += max(cosine(probe, e) for e in embs) >= MATCH_THRESHOLD

    genuine_n = len(probes)
    result = {
        "people": len(gallery), "probes": genuine_n, "threshold": MATCH_THRESHOLD, "margin": MIN_MARGIN,
        "genuine_accepted_correctly": genuine_ok, "genuine_wrong_person": genuine_wrong, "genuine_no_match": genuine_none,
        "FRR": round((genuine_wrong + genuine_none) / genuine_n, 4),
        "impostor_attempts": impostor_n, "impostor_accepted": impostor_accepted, "FAR": round(impostor_accepted / impostor_n, 4),
        "FAR_95pct_upper_bound": round(min(1.0, 3 / impostor_n), 4) if impostor_accepted == 0 else None,
        "one_to_one_pairs": pairs_n, "FMR_1to1": round(pairs_matched / pairs_n, 5),
        "highest_impostor_score": round(max(impostor_scores), 3),
        "lowest_genuine_score": round(min(genuine_scores), 3),
    }
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", type=Path, help="one sub-folder of photos per person")
    parser.add_argument("--enrol", type=int, default=4, help="photos per person used as the gallery (default 4)")
    args = parser.parse_args()
    print(json.dumps(measure(args.folder, args.enrol), indent=2))


if __name__ == "__main__":
    main()
