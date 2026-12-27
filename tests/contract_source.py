"""Optional comparison against the trusted jobSeeker v0.46 developer checkout.

Run only on the published reference tree. The packaged skill never imports an external project.
"""

import argparse
from contextlib import closing
import inspect
from pathlib import Path
import sys


REVISION = "064758f9d5ed407a84142ed8877da932cb3c973f"
EXPECTED = {
    "feed-1": ((20, 5), (True, False)),
    "feed-2": ((20, 6), (True, True)),
    "feed-3": ((20, 5, 5), (True, False, False)),
    "feed-4": ((20, 5, 5), (True, False, True)),
    "feed-5": ((19, 4), (True, True)),
}


def check(value, message):
    if not value:
        raise AssertionError(message)


def board(visible, initial):
    """One software role among non-software posts. Replace that role after the first scan."""
    def post(number, title):
        return dict(id=number, title=title, location={"name": "San Francisco, CA"},
                    content="JavaScript and React. Expected graduation 2027.")

    roles = [post(10 if initial else 11, "Backend Software Engineer Intern")]
    roles.extend(post(100 + i, "Designer") for i in range(visible - 1))
    return {"jobs": roles, "meta": {"total": len(roles)}}


def compare(catalog, changes, module):
    lines, start = inspect.getsourcelines(changes.check)
    check((start, start + len(lines) - 1) == (77, 98), "wrong reference location")
    check(inspect.getsource(module.check).strip() == "".join(lines).strip(), "teaching excerpt differs")
    evidence = Path(module.__file__).resolve().parents[1] / "references" / "jobseeker-source.md"
    doc = evidence.read_text(encoding="utf-8")
    for source, lower, upper in ((catalog, 291, 305), (changes, 51, 60), (changes, 63, 74), (changes, 77, 98)):
        file = Path(source.__file__)
        code = file.read_text(encoding="utf-8").splitlines()
        actual = "\n".join(f"{i} | {code[i - 1]}" for i in range(lower, upper + 1))
        check(f"{REVISION}/forge/{file.name}#L{lower}-L{upper}" in doc, "citation drift")
        check(f"```text\n{actual}\n```" in doc, "public source or line numbering changed")
    check(doc.count("```text\n") == 4, "unexpected source excerpt")
    for name, (sizes, decisions) in EXPECTED.items():
        observed, trace, _scope = module.observe(name)
        check(trace["revision"] == REVISION, "unexpected source revision")
        check(trace["source"] == "forge/changes.py:77-98", "wrong source")
        steps = trace["steps"]
        check(tuple(step["seen"] for step in steps) == sizes, "unexpected fixture")
        check(tuple(step["allowed"] for step in steps) == decisions, "wrong baseline or drop rule")
        check(type(observed) is int and observed == int(decisions[-1]), "wrong recorded outcome")
        with closing(catalog.connect(":memory:")) as db:
            for index, step in enumerate(steps):
                fixture = board(step["seen"], index == 0)
                catalog.refresh(db, ["stripe"], lambda _: fixture, step["day"])
                result = catalog.snapshot(db)
                rows = {j["id"]: j for j in result["jobs"]}
                report = result["reports"][0]
                actual = report["drops"].get("stripe")
                check((actual is None) == step["allowed"], "gate differs in full application")
                check((actual["before"] if actual else None) == step["reference"], "reference changed")
                if index:
                    check(11 in rows and rows[11]["last"] == step["day"], "positive evidence lost")
                    check(10 in rows, "original listing deleted")
                    check(bool(rows[10]["missing"]) == step["allowed"], "missing evidence overclaimed")
                    check(not rows[10]["withdrawn"], "one eligible absence is not a withdrawal")
        print(name, "counts", sizes, "eligible", decisions, "positive evidence retained")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jobseeker", required=True, type=Path, help="Trusted jobSeeker v0.46 source directory")
    args = parser.parse_args()
    repo = args.jobseeker.resolve(strict=True)
    here = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(repo), str(here)]
    from forge import catalog, changes
    from skills.careerforge.scripts import volume

    check(Path(catalog.__file__).resolve() == repo / "forge" / "catalog.py", "wrong project imported")
    compare(catalog, changes, volume)


if __name__ == "__main__":
    main()
