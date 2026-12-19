"""Shape diagnostics and reverse, answer-assisted controls.

Never used for candidate generation. Inputs, in order: tasks, primary estimates,
the four rehearsal prediction roots and a new JSON output file.
"""
from collections import Counter
import json
from pathlib import Path
import shutil
import sys
import tempfile

from boundaries import score_module
from transfer63 import report


def usable(row, spec):
    if not isinstance(row, list) or not 3 <= len(row) <= 64:
        return False
    low, high = spec["window"]
    return (all(isinstance(e, list) and len(e) == 2 and type(e[0]) in (int, float)
                and low <= e[0] < high and type(e[1]) is int and 0 <= e[1] <= 127 for e in row)
            and all(a[0] < b[0] for a, b in zip(row, row[1:])))


def inspect(tid, tasks, primary, variants, temp):
    priv = tasks/tid/"private"
    m = score_module(priv)
    edit = tid.startswith("E")
    d = m.read(priv/"rubric.json")
    ref = m.parse(priv/"reference/report.md", edit)[0]
    sources = list((primary/tid).glob("*/report.md"))
    pool = []
    for folder in variants:
        path = folder/tid/"take.json"
        sources.extend((folder/tid).glob("*/report.md"))
        if path.is_file() and "take" in ref:
            pool.extend(m.read(path))
    sources = sorted(sources)
    # Check count and role/state completeness independently of pitch accuracy.
    forms = Counter()
    for estimate in pool:
        all_sides = [item[side] for row in d["rows"] for item in m.compare_cards(estimate, row).values()
                     for side in "xy"]
        forms["sets"] += 1
        forms["windows"] += len(all_sides)
        forms["well_formed_windows"] += sum(x["status"] == "OK" for x in all_sides)
        forms["exact_windows"] += sum(x["exact"] for x in all_sides)
        forms["sets_with_complete_card"] += int(any(all_sides[i]["exact"] and all_sides[i+1]["exact"]
                                                    for i in range(0, len(all_sides), 2)))
    result = {"rehearsal": dict(forms), "primary_hypotheses": len(sources)}
    valid = 0
    best = {}
    lines = {k: [] for k in "ABCD"}
    def run(name, answer):
        report(temp/"report.md", answer)
        score = m.evaluate(temp)
        assert score["status"] not in ("HARD_FAIL", "EVAL_ERROR")
        if name not in best or best[name] < score["raw_upper"]:
            best[name] = score["raw_upper"]

    for path in sources:
        primary_ans = m.parse(path, edit)[0]
        if edit:
            midi = path.with_name("fixed.mid")
            try:
                m.midicheck(midi, d)
            except (OSError, ValueError, EOFError, TypeError, OverflowError, IndexError):
                continue
            shutil.copyfile(midi, temp/"fixed.mid")
        else:
            duets = primary_ans.get("duets", {})
            for row in d["rows"]:
                k = row["letter"]
                lines[k].append(duets.get(k, {}))
            if not all(usable(duets.get(row["letter"], {}).get(side), spec)
                       for row in d["rows"] for side, spec in row["duet"].items()):
                continue
        valid += 1
        if pool:
            # Deliberately reveal every rehearsal card, including the Q decision.
            # Combining this with a partial primary is not an audio-only attempt.
            run("perfect_rehearsal_with_program_primary",
                {**primary_ans, **{k: ref[k] for k in ("take","q_reuse") if k in ref}})
        if not edit and not pool:
            run("perfect_locators_with_same_submission_lines", {**ref, "duets": duets})

    if not edit and not pool:
        # Aggressive line-level selection, plus a further control supplying
        # one of the two true voices. No actual candidate gets these data.
        combo = {}
        for row in d["rows"]:
            k = row["letter"]
            combo[k] = {}
            for s, spec in row["duet"].items():
                def strength(v):
                    trial = {**ref["duets"][k], s: v}
                    h, ok, info, _ = m.duet({"duets":{k:trial}},row)
                    return 10*ok+h
                options = [z.get(s) for z in lines[k] if usable(z.get(s), spec)]
                combo[k][s] = max(options, key=strength)
        run("perfect_locators_best_individual_lines", {**ref, "duets": combo})
        for known in "xy":
            staff = {k:{**combo[k],known:ref["duets"][k][known]} for k in "ABCD"}
            run("perfect_locators_and_true_"+known+"_best_other_lines", {**ref, "duets":staff})
    result["structural_midi_or_all_eight_lines"] = valid
    result["privileged_raw_upper"] = best
    return result


def main():
    tasks, primary, *variants, output = map(Path, sys.argv[1:])
    assert len(variants) == 4
    data = {"warning":"Uses the answer key. NOT an observed audio-only model result.", "tasks":{}}
    with tempfile.TemporaryDirectory() as area:
        for tid in [f"{group}0{n}" for group in "UE" for n in range(1,6)]:
            result = inspect(tid,tasks,primary,variants,Path(area))
            print(tid,result,flush=True)
            data["tasks"][tid] = result
    with output.open("x",encoding="utf8",newline="\n") as dest:
        json.dump(data,dest,ensure_ascii=False,indent=2)
        dest.write("\n")


if __name__ == "__main__":
    main()
