"""cg: grade a lab or exam build against its acceptance criteria.

Run it in AWS CloudShell with the lab number:  cg 3
For an exam, give its name instead:  cg midterm

It checks that this copy is up to date, runs the check file,
prints PASS or FAIL for each criterion and the score, and saves a report
in ~/lab-reports/. It only reads the AWS account.
"""

import importlib
import json
import os
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from fractions import Fraction
from pathlib import Path

import messages
from aws import Aws, AwsError, Problem

REPO = Path(__file__).resolve().parent.parent  # the cloudtools folder
REPORTS = Path.home() / "lab-reports"
LAST_LAB = 13

RULE = "─" * 62
PARTIAL_BLOCKS = ["", "▏", "▎", "▍", "▌", "▋", "▊", "▉"]  # 1/8 to 7/8 of a cell
GREEN = "\033[1;32m"
RED = "\033[1;31m"
RESET = "\033[0m"


@dataclass
class Target:
    """What one run of cg grades: a lab or an exam."""

    name: str  # how the screen and the report call it, such as "Lab 3"
    module: str  # its check file, such as "labs.lab03"
    report: str  # the file name of its report
    command: str  # what to type to run it again
    upload: bool = True  # True when the report goes to Blackboard


# The exams, by the name typed after cg. To add one, add a line here.
EXAMS = {
    "midterm": Target(messages.MIDTERM_NAME, "labs.midterm", "midterm-report.txt", "cg midterm"),
    "practice": Target(
        messages.PRACTICE_NAME, "labs.practice", "practice-report.txt", "cg practice", upload=False),
    "final": Target(messages.FINAL_NAME, "labs.final", "final-report.txt", "cg final"),
}


@dataclass
class Result:
    """One criterion's outcome."""

    text: str
    passed: bool | None  # None when the instructor checks it, not cg
    note: str = None  # why it failed, when cg knows
    need: str = None  # the need it belongs to, when the check file groups its criteria
    bonus: bool = False  # True when it earns extra points and is not part of the score out of 10


def main(args):
    """Run cg. Returns the exit code."""
    use_utf8_output()

    target = parse_target(args)
    if target is None:
        return 2

    status = check_version(REPO)
    if status == "behind":
        print(messages.BEHIND)
        print(messages.RUN_TO_UPDATE)
        print("  " + messages.PULL_COMMAND)
        return 1
    if status == "unknown":
        print(messages.CANNOT_CHECK)
        print(messages.TRY_AGAIN)
        return 1

    check_file = load_check_file(target.module)
    if check_file is None:
        print(messages.NO_CHECK_FILE.format(name=target.name))
        return 1

    aws = Aws()
    try:
        identity = aws.call("sts", "GetCallerIdentity")
    except AwsError:
        print(messages.NO_ACCOUNT)
        print(messages.START_SESSION)
        return 1

    results = [run_criterion(check, aws) for check in criteria(check_file)]
    run = {
        "version": version(REPO),
        "name": target.name,
        "command": target.command,
        "tickets": check_file.TICKETS,
        "account": identity["Account"],
        "arn": identity["Arn"],
        "time": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "remarks": aws.remarks,
        "bonus_points": getattr(check_file, "BONUS_POINTS", 0),  # what each bonus criterion met adds
    }

    print(screen(run, results, color=use_color()))
    if any(result.note for result in results):
        print("  " + messages.SEE_REPORT)
    path = REPORTS / target.report
    try:
        save_report(path, report(run, results, aws.calls))
    except OSError as error:
        print("  " + messages.CANNOT_SAVE.format(error=error))
        return 1
    saved = messages.SAVED if target.upload else messages.SAVED_NO_UPLOAD
    print("  " + saved.format(path=f"~/lab-reports/{path.name}"))
    return 0


# Starting up


def use_utf8_output():
    """Print the screen's lines and blocks even where the terminal defaults to another encoding."""
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass


def parse_target(args):
    """Return what to grade from the command line, or None after printing help.

    The argument is a lab number or the name of an exam, in any case.
    """
    names = ", ".join(EXAMS)
    if len(args) != 1:
        print(messages.USAGE.format(names=names))
        return None
    text = args[0]
    if text.lower() in EXAMS:
        return EXAMS[text.lower()]
    if not text.isdigit() or not 1 <= int(text) <= LAST_LAB:
        print(messages.NOT_A_LAB.format(text=text, last=LAST_LAB, names=names))
        print(messages.USAGE.format(names=names))
        return None
    return lab_target(int(text))


def lab_target(lab):
    """Return what to grade for a lab number."""
    return Target(
        name=messages.LAB_NAME.format(number=lab),
        module=f"labs.lab{lab:02d}",
        report=f"lab-{lab:02d}-report.txt",
        command=f"cg {lab}",
    )


def load_check_file(name):
    """Import a check file by its module name, such as labs.lab03. None if there is none."""
    try:
        return importlib.import_module(name)
    except ModuleNotFoundError as error:
        if error.name == name:
            return None
        raise  # a different module is missing: that is a real error


# The version check


def git(repo, *args):
    """Run a git command in the repo. Returns its output, or None if it failed."""
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")  # never stop to ask for a password
    try:
        result = subprocess.run(
            ["git", "-C", str(repo), *args],
            capture_output=True, text=True, timeout=20, env=env,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    return result.stdout


def check_version(repo):
    """Compare this copy with the latest on GitHub.

    Returns "current", "behind", or "unknown" (GitHub could not be reached).
    It only reads. ls-remote asks GitHub for its latest commit and saves nothing.
    """
    remote = git(repo, "ls-remote", "origin", "HEAD")
    if not remote:
        return "unknown"
    latest = remote.split()[0]
    # This copy is current if it holds GitHub's latest commit.
    # A local copy with commits not yet on GitHub is current too.
    if git(repo, "merge-base", "--is-ancestor", latest, "HEAD") is None:
        return "behind"
    return "current"


def version(repo):
    """Return this copy's version: its last commit's date and short ID."""
    line = git(repo, "log", "-1", "--format=%cd %h", "--date=format:%Y.%m.%d")
    if not line:
        return "unknown"
    date, commit = line.split()
    return f"{date} ({commit})"


# Grading


def criteria(check_file):
    """Return the check file's criterion functions, in the order they are written."""
    return [value for value in vars(check_file).values() if hasattr(value, "criterion")]


def run_criterion(check, aws):
    """Run one criterion's check. Any error makes it FAIL, with a note for the report."""
    result = Result(
        check.criterion, False, need=getattr(check, "need", None), bonus=getattr(check, "bonus", False))
    if getattr(check, "instructor", False):
        result.passed = None
        return result
    try:
        result.passed = bool(check(aws))
    except Problem as problem:
        result.note = str(problem)
    except AwsError:
        result.note = messages.AWS_ERROR
    except Exception as error:  # a bug in cg must not hide the other criteria
        result.note = messages.CG_ERROR.format(error=repr(error))
    return result


def by_need(results):
    """Group the results by need, in the order they ran. With no needs, they are all one group."""
    groups = {}
    for result in results:
        groups.setdefault(result.need, []).append(result)
    return groups


def points(results, most=10):
    """Return most x met / graded, rounded half up to one decimal place."""
    met = sum(result.passed for result in results)
    tenths = Fraction(10 * met, len(results)) * Fraction(most)  # the points in tenths
    return int(tenths + Fraction(1, 2)) / 10


def score(results):
    """Return the score out of 10. Each need is worth the same.

    It adds up the points shown for each need, so the two always agree.
    """
    groups = by_need(results)
    total = sum(points(group, need_points(groups)) for group in groups.values())
    return round(total, 1)  # adding decimals can leave a tiny error


def need_points(groups):
    """Return the points each need is worth."""
    return 10 / len(groups)


def bonus_points(results, each):
    """Return the extra points the bonus criteria met earn, each worth the same."""
    return round(sum(result.passed for result in results) * each, 1)


def score_bar(score_of_10):
    """Draw the score as a bar of 10 cells, one cell per point."""
    eighths = round(score_of_10 * 8)
    full, part = divmod(eighths, 8)
    bar = "█" * full + PARTIAL_BLOCKS[part]
    return "[" + bar.ljust(10) + "]"


# The screen and the report


def use_color():
    """Color only a real terminal, and never when NO_COLOR is set."""
    return sys.stdout.isatty() and "NO_COLOR" not in os.environ


def result_line(result, color):
    """One criterion's line. The word PASS or FAIL carries the meaning without color."""
    word = messages.PASS if result.passed else messages.FAIL
    if color:
        word = (GREEN if result.passed else RED) + word + RESET
    return f"  {word}  {result.text}"


def title(run):
    """The title line. A check file with no ticket keys leaves them out."""
    if run["tickets"]:
        return messages.TITLE.format(version=run["version"], name=run["name"], tickets=run["tickets"])
    return messages.TITLE_NO_TICKETS.format(version=run["version"], name=run["name"])


def screen(run, results, color=False):
    """The lines cg prints, without the Saved line."""
    main = [result for result in results if not result.bonus]
    bonus = [result for result in results if result.bonus]
    graded = [result for result in main if result.passed is not None]
    others = [result for result in main if result.passed is None]
    lines = [
        " " + title(run),
        " " + messages.ACCOUNT_LINE.format(account=run["account"], time=run["time"]),
        " " + RULE,
    ]
    groups = by_need(graded)
    for need, group in groups.items():
        if need:
            most = need_points(groups)
            lines.append("  " + messages.NEED.format(need=need, points=points(group, most), most=most))
        lines += [result_line(result, color) for result in group]
        lines.append(" " + RULE)
    if bonus:
        lines.append("  " + messages.BONUS_HEADING)
        lines += [result_line(result, color) for result in bonus]
        lines.append(" " + RULE)
    if run["remarks"]:
        lines += [f"  {messages.REMARK}  {text}" for text in run["remarks"]]
        lines.append(" " + RULE)
    if others:
        lines.append("  " + messages.BY_INSTRUCTOR)
        lines += ["        " + result.text for result in others]
        lines.append(" " + RULE)
    lines.append("  " + score_line(graded, others))
    if bonus:
        earned = bonus_points(bonus, run.get("bonus_points", 0))
        met = sum(result.passed for result in bonus)
        lines.append("  " + messages.BONUS.format(points=earned, met=met, count=len(bonus)))
        if not others:  # with criteria left for the instructor, there is no score to add to yet
            lines.append("  " + messages.TOTAL.format(total=round(score(graded) + earned, 1)))
    return "\n".join(lines)


def score_line(graded, others):
    """The score. With criteria left for the instructor to check, only a count."""
    met = sum(result.passed for result in graded)
    if others:
        return messages.SCORE_LATER.format(met=met, graded=len(graded), others=len(others))
    total = score(graded)
    return messages.SCORE.format(score=f"{total:.1f}", bar=score_bar(total), met=met, graded=len(graded))


def report(run, results, calls):
    """The report: the screen's text, the notes, then every call."""
    lines = [
        screen(run, results),
        "",
        messages.CALLER_LINE.format(arn=run["arn"]),
        messages.POINTER,
        messages.RUN_OFTEN,
        messages.RUN_AGAIN,
        "  " + messages.PULL_COMMAND,
        "  " + run["command"],
    ]

    notes = [result for result in results if result.note]
    if notes:
        lines += ["", messages.NOTES_HEADING, ""]
        for result in notes:
            lines += [result_line(result, color=False), "        " + result.note]

    lines += ["", messages.CALLS_HEADING, messages.CALLS_INTRO]
    for number, call in enumerate(calls, start=1):
        lines += ["", f"[{number}] {call.cli}"]
        if call.error:
            lines += [messages.CALL_ERROR, call.error]
        elif isinstance(call.output, str):  # a web page's text
            lines.append(call.output)
        else:
            lines.append(json.dumps(call.output, indent=4, default=iso_time))
    return "\n".join(lines) + "\n"


def iso_time(value):
    """Print a date and time as the AWS CLI does: 2026-12-09T15:42:00+00:00"""
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def save_report(path, text):
    """Write the report, replacing the last run's."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
