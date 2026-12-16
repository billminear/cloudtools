"""Tests for cg.py: the command line, the version check, scoring, the screen, and the report."""

import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from helpers import IDENTITY, StubbedAws  # first: it sets the import path

import aws
import cg
import messages
from labs import lab04, midterm

VERSION = "2020.01.01 (abc1234)"

RUN = {
    "version": VERSION,
    "name": "Lab 1",
    "command": "cg 1",
    "tickets": "EXAMPLE",
    "account": IDENTITY["Account"],
    "arn": IDENTITY["Arn"],
    "time": "2020-01-01 00:00 UTC",
    "remarks": [],
}

SAMPLE_RESULTS = [
    cg.Result("The first example works.", True),
    cg.Result("The second example works.", True),
    cg.Result("The third example works.", False, "A note."),
    cg.Result("The fourth example works.", True),
]


# A made-up check file with two criteria


@aws.criterion("The example security group exists.")
def group_exists(aws_object):
    aws_object.security_group(tag=("color", "blue"))
    return True


@aws.criterion("The example EC2 instance is running.")
def instance_runs(aws_object):
    return aws_object.instance(tag=("color", "blue"))["State"]["Name"] == "running"


@aws.criterion("The example bonus works.", bonus=True)
def bonus_works(aws_object):
    return True


CHECK_FILE = SimpleNamespace(TICKETS="EXAMPLE", first=group_exists, second=instance_runs)
BONUS_CHECK_FILE = SimpleNamespace(
    TICKETS="EXAMPLE", BONUS_POINTS=0.5, first=group_exists, second=instance_runs, extra=bonus_works)


def results(met, graded):
    """Make a list of results with this many met."""
    return [cg.Result("criterion", number < met) for number in range(graded)]


def quietly(function, *args):
    """Run a function, returning its result and what it printed."""
    printed = io.StringIO()
    with redirect_stdout(printed):
        value = function(*args)
    return value, printed.getvalue()


class ParseTargetTest(unittest.TestCase):
    def test_a_lab_number(self):
        for text in ["1", "01", str(cg.LAST_LAB)]:
            with self.subTest(text=text):
                target = quietly(cg.parse_target, [text])[0]
                number = int(text)
                self.assertEqual(target.name, messages.LAB_NAME.format(number=number))
                self.assertEqual(target.module, f"labs.lab{number:02d}")
                self.assertEqual(target.report, f"lab-{number:02d}-report.txt")
                self.assertEqual(target.command, f"cg {number}")
                self.assertTrue(target.upload)

    def test_an_exam_name_in_any_case(self):
        for name in cg.EXAMS:
            for text in [name, name.upper(), name.title()]:
                with self.subTest(text=text):
                    self.assertIs(quietly(cg.parse_target, [text])[0], cg.EXAMS[name])

    def test_each_exam_has_its_own_check_file_report_and_command(self):
        self.assertEqual(
            {name: (target.module, target.report, target.command) for name, target in cg.EXAMS.items()},
            {
                "midterm": ("labs.midterm", "midterm-report.txt", "cg midterm"),
                "practice": ("labs.practice", "practice-report.txt", "cg practice"),
                "final": ("labs.final", "final-report.txt", "cg final"),
            },
        )
        self.assertEqual(cg.EXAMS["midterm"].name, messages.MIDTERM_NAME)
        self.assertEqual(cg.EXAMS["practice"].name, messages.PRACTICE_NAME)
        self.assertEqual(cg.EXAMS["final"].name, messages.FINAL_NAME)

    def test_only_the_practice_does_not_upload(self):
        self.assertTrue(cg.EXAMS["midterm"].upload)
        self.assertTrue(cg.EXAMS["final"].upload)
        self.assertFalse(cg.EXAMS["practice"].upload)

    def test_no_argument_prints_usage(self):
        value, printed = quietly(cg.parse_target, [])
        self.assertIsNone(value)
        self.assertIn(messages.USAGE.format(names="midterm, practice, final"), printed)

    def test_the_help_names_the_exams(self):
        value, printed = quietly(cg.parse_target, ["nine"])
        self.assertIsNone(value)
        self.assertIn("midterm", printed)
        self.assertIn("practice", printed)
        self.assertIn("final", printed)

    def test_an_argument_cg_does_not_know(self):
        names = ", ".join(cg.EXAMS)
        for text in ["0", str(cg.LAST_LAB + 1), "one", "-1", "finals", "midterm2"]:
            with self.subTest(text=text):
                value, printed = quietly(cg.parse_target, [text])
                self.assertIsNone(value)
                self.assertIn(messages.NOT_A_LAB.format(text=text, last=cg.LAST_LAB, names=names), printed)
                self.assertIn(messages.USAGE.format(names=names), printed)

    def test_two_arguments_print_usage(self):
        value, printed = quietly(cg.parse_target, ["1", "2"])
        self.assertIsNone(value)
        self.assertIn(messages.USAGE.format(names="midterm, practice, final"), printed)


class LoadCheckFileTest(unittest.TestCase):
    def test_a_missing_check_file_is_none(self):
        self.assertIsNone(cg.load_check_file("labs.lab99"))

    def test_every_check_file_loads_with_criteria(self):
        labs = [path.stem for path in (cg.REPO / "cloudgrader" / "labs").glob("lab*.py")]
        self.assertGreater(len(labs), 0, "the search found no check files, so it is not working")
        names = [f"labs.{stem}" for stem in labs] + [target.module for target in cg.EXAMS.values()]
        self.assertIn("labs.midterm", names)
        self.assertIn("labs.practice", names)
        self.assertIn("labs.final", names)
        for name in names:
            with self.subTest(file=name):
                check_file = cg.load_check_file(name)
                self.assertIsInstance(check_file.TICKETS, str)
                self.assertGreater(len(cg.criteria(check_file)), 0)


class VersionCheckTest(unittest.TestCase):
    def fake_git(self, ls_remote, is_ancestor):
        """Stand in for git: ls-remote prints a commit, merge-base passes or fails."""

        def git(repo, *args):
            if args[0] == "ls-remote":
                return ls_remote
            if args[0] == "merge-base":
                return "" if is_ancestor else None
            raise AssertionError(f"unexpected git command {args}")

        return git

    def test_current(self):
        with mock.patch.object(cg, "git", self.fake_git("abc1234\tHEAD\n", True)):
            self.assertEqual(cg.check_version(Path(".")), "current")

    def test_behind(self):
        with mock.patch.object(cg, "git", self.fake_git("abc1234\tHEAD\n", False)):
            self.assertEqual(cg.check_version(Path(".")), "behind")

    def test_github_cannot_be_reached(self):
        with mock.patch.object(cg, "git", self.fake_git(None, True)):
            self.assertEqual(cg.check_version(Path(".")), "unknown")

    def test_version_string(self):
        with mock.patch.object(cg, "git", lambda repo, *args: "2020.01.01 abc1234\n"):
            self.assertEqual(cg.version(Path(".")), VERSION)


class ScoreTest(unittest.TestCase):
    def test_scores(self):
        cases = [(3, 4, 7.5), (4, 4, 10.0), (0, 4, 0.0), (2, 3, 6.7), (1, 3, 3.3), (1, 8, 1.3)]
        for met, graded, expected in cases:
            with self.subTest(met=met, graded=graded):
                self.assertEqual(cg.score(results(met, graded)), expected)

    def test_each_need_is_worth_the_same(self):
        # One need with 2 criteria and one with 3. Each is worth 5 points.
        cases = [
            ([True, True], [True, True, True], 10.0),
            ([True, False], [True, True, True], 7.5),
            ([False, False], [True, False, False], 1.7),
            ([False, False], [False, False, False], 0.0),
        ]
        for first, second, expected in cases:
            with self.subTest(first=first, second=second):
                sample = [cg.Result("criterion", passed, need="One") for passed in first]
                sample += [cg.Result("criterion", passed, need="Two") for passed in second]
                self.assertEqual(cg.score(sample), expected)

    def test_the_score_is_the_sum_of_the_points_shown(self):
        # Four needs, at 2.5 points each. Half of one need is 1.25 points, which shows as 1.3.
        sample = []
        for need in ("One", "Two", "Three", "Four"):
            sample += [cg.Result("criterion", passed, need=need) for passed in (True, False)]
        self.assertEqual(cg.points(sample[:2], most=2.5), 1.3)
        self.assertEqual(cg.score(sample), 5.2)

    def test_bonus_points(self):
        cases = [(0, 2, 0.0), (1, 2, 0.5), (2, 2, 1.0), (3, 4, 1.5)]
        for met, count, expected in cases:
            with self.subTest(met=met, count=count):
                self.assertEqual(cg.bonus_points(results(met, count), 0.5), expected)

    def test_score_bar(self):
        self.assertEqual(cg.score_bar(7.5), "[███████▌  ]")
        self.assertEqual(cg.score_bar(10.0), "[██████████]")
        self.assertEqual(cg.score_bar(0.0), "[          ]")


class ScreenTest(unittest.TestCase):
    def test_screen_layout(self):
        rule = " " + cg.RULE
        score = messages.SCORE.format(score="7.5", bar="[███████▌  ]", met=3, graded=4)
        expected = "\n".join([
            " " + messages.TITLE.format(version=VERSION, name="Lab 1", tickets="EXAMPLE"),
            " " + messages.ACCOUNT_LINE.format(account="123456789012", time="2020-01-01 00:00 UTC"),
            rule,
            "  PASS  The first example works.",
            "  PASS  The second example works.",
            "  FAIL  The third example works.",
            "  PASS  The fourth example works.",
            rule,
            "  " + score,
        ])
        self.assertEqual(cg.screen(RUN, SAMPLE_RESULTS), expected)

    def test_title_without_ticket_keys(self):
        run = dict(RUN, tickets="")
        expected = " " + messages.TITLE_NO_TICKETS.format(version=VERSION, name="Lab 1")
        self.assertEqual(cg.screen(run, SAMPLE_RESULTS).splitlines()[0], expected)

    def test_criteria_the_instructor_checks_are_listed_with_no_score(self):
        rule = " " + cg.RULE
        sample = [SAMPLE_RESULTS[0], SAMPLE_RESULTS[2], cg.Result("The fifth example works.", None)]
        expected = [
            rule,
            "  PASS  The first example works.",
            "  FAIL  The third example works.",
            rule,
            "  " + messages.BY_INSTRUCTOR,
            "        The fifth example works.",
            rule,
            "  " + messages.SCORE_LATER.format(met=1, graded=2, others=1),
        ]
        self.assertEqual(cg.screen(RUN, sample).split("\n")[2:], expected)

    def test_criteria_are_grouped_by_need(self):
        rule = " " + cg.RULE
        sample = [
            cg.Result("The first example works.", True, need="One"),
            cg.Result("The second example works.", False, need="One"),
            cg.Result("The third example works.", True, need="Two"),
        ]
        score = messages.SCORE.format(score="7.5", bar="[███████▌  ]", met=2, graded=3)
        expected = [
            rule,
            "  " + messages.NEED.format(need="One", points=2.5, most=5),
            "  PASS  The first example works.",
            "  FAIL  The second example works.",
            rule,
            "  " + messages.NEED.format(need="Two", points=5, most=5),
            "  PASS  The third example works.",
            rule,
            "  " + score,
        ]
        self.assertEqual(cg.screen(RUN, sample).split("\n")[2:], expected)

    def test_bonus_criteria_are_listed_after_the_main_ones_and_apart_from_the_score(self):
        rule = " " + cg.RULE
        run = dict(RUN, bonus_points=0.5)
        sample = SAMPLE_RESULTS + [
            cg.Result("The first bonus works.", True, bonus=True),
            cg.Result("The second bonus works.", False, "A note.", bonus=True),
        ]
        score = messages.SCORE.format(score="7.5", bar="[███████▌  ]", met=3, graded=4)
        expected = [
            rule,
            "  PASS  The first example works.",
            "  PASS  The second example works.",
            "  FAIL  The third example works.",
            "  PASS  The fourth example works.",
            rule,
            "  " + messages.BONUS_HEADING,
            "  PASS  The first bonus works.",
            "  FAIL  The second bonus works.",
            rule,
            "  " + score,
            "  " + messages.BONUS.format(points=0.5, met=1, count=2),
            "  " + messages.TOTAL.format(total=8.0),
        ]
        self.assertEqual(cg.screen(run, sample).split("\n")[2:], expected)
        self.assertEqual(expected[-2], "  Bonus +0.5   1 of 2 bonus criteria met")

    def test_the_bonus_line_follows_the_score_line_when_the_instructor_checks_criteria(self):
        run = dict(RUN, bonus_points=0.5)
        sample = [SAMPLE_RESULTS[0], cg.Result("The fifth example works.", None), cg.Result("A bonus.", True, bonus=True)]
        lines = cg.screen(run, sample).split("\n")
        self.assertEqual(lines[-2], "  " + messages.SCORE_LATER.format(met=1, graded=1, others=1))
        self.assertEqual(lines[-1], "  " + messages.BONUS.format(points=0.5, met=1, count=1))

    def test_bonus_results_are_in_the_report_and_never_in_the_base_score(self):
        run = dict(RUN, bonus_points=0.5)
        sample = [cg.Result("The first example works.", True), cg.Result("A bonus.", False, "A note.", bonus=True)]
        text = cg.report(run, sample, [])
        self.assertIn("\n  " + messages.BONUS_HEADING + "\n  FAIL  A bonus.\n", text)
        self.assertIn("  " + messages.SCORE.format(score="10.0", bar="[██████████]", met=1, graded=1) + "\n", text)
        self.assertIn("  " + messages.BONUS.format(points=0.0, met=0, count=1) + "\n", text)
        self.assertIn("        A note.\n", text)  # a bonus FAIL gets its note too

    def check_without_bonus_is_unchanged(self, check_file, name):
        """Grade every criterion of a check file as met, and compare with the layout before bonus existed."""
        checks = cg.criteria(check_file)
        self.assertFalse(any(check.bonus for check in checks))
        self.assertFalse(hasattr(check_file, "BONUS_POINTS"))
        sample = [cg.Result(check.criterion, True, need=check.need, bonus=check.bonus) for check in checks]
        run = dict(RUN, name=name, tickets=check_file.TICKETS)
        rule = " " + cg.RULE
        expected = "\n".join([
            " " + (messages.TITLE.format(version=VERSION, name=name, tickets=check_file.TICKETS)
                   if check_file.TICKETS
                   else messages.TITLE_NO_TICKETS.format(version=VERSION, name=name)),
            " " + messages.ACCOUNT_LINE.format(account="123456789012", time="2020-01-01 00:00 UTC"),
            rule,
            *[f"  PASS  {check.criterion}" for check in checks],
            rule,
            "  " + messages.SCORE.format(score="10.0", bar="[██████████]", met=len(checks), graded=len(checks)),
        ])
        self.assertEqual(cg.screen(run, sample), expected)
        text = cg.report(run, sample, [])
        self.assertTrue(text.startswith(expected + "\n\n" + messages.CALLER_LINE.format(arn=RUN["arn"])))
        self.assertNotIn("Bonus", text)

    def test_a_lab_without_bonus_criteria_is_unchanged(self):
        self.check_without_bonus_is_unchanged(lab04, "Lab 4")

    def test_the_midterm_without_bonus_criteria_is_unchanged(self):
        self.check_without_bonus_is_unchanged(midterm, messages.MIDTERM_NAME)

    def test_remarks_are_listed_and_cost_nothing(self):
        run = dict(RUN, remarks=["A remark."])
        score = messages.SCORE.format(score="10.0", bar="[██████████]", met=1, graded=1)
        expected = [f"  {messages.REMARK}  A remark.", " " + cg.RULE, "  " + score]
        self.assertEqual(cg.screen(run, SAMPLE_RESULTS[:1]).split("\n")[-3:], expected)

    def test_color_wraps_only_the_word(self):
        line = cg.result_line(SAMPLE_RESULTS[2], color=True)
        self.assertEqual(line, f"  {cg.RED}FAIL{cg.RESET}  {SAMPLE_RESULTS[2].text}")

    def test_report_has_no_color_and_holds_notes_and_calls(self):
        calls = [
            aws.Call("aws sts get-caller-identity", output=IDENTITY),
            aws.Call("aws ec2 describe-vpcs", error="Denied."),
            aws.Call("curl http://203.0.113.10/", output="<h1>Example</h1>\n<p>Text</p>"),
        ]
        text = cg.report(RUN, SAMPLE_RESULTS, calls)
        self.assertNotIn("\033[", text)
        self.assertIn(messages.CALLER_LINE.format(arn=RUN["arn"]), text)
        self.assertIn("  cg 1\n", text)
        self.assertIn("        A note.\n", text)
        self.assertIn("[1] aws sts get-caller-identity\n{\n", text)
        self.assertIn("[2] aws ec2 describe-vpcs\n" + messages.CALL_ERROR + "\nDenied.", text)
        self.assertIn("[3] curl http://203.0.113.10/\n<h1>Example</h1>\n<p>Text</p>\n", text)


class RunCriterionTest(unittest.TestCase):
    def test_a_problem_fails_with_its_note(self):
        def check(aws_object):
            raise aws.Problem("What went wrong.")

        check.criterion = "A criterion."
        result = cg.run_criterion(check, None)
        self.assertEqual((result.passed, result.note), (False, "What went wrong."))

    def test_an_aws_error_fails(self):
        def check(aws_object):
            raise aws.AwsError("denied")

        check.criterion = "A criterion."
        result = cg.run_criterion(check, None)
        self.assertEqual((result.passed, result.note), (False, messages.AWS_ERROR))

    def test_a_criterion_the_instructor_checks_is_not_run(self):
        @aws.criterion("A criterion.", instructor=True)
        def check(aws_object):
            raise AssertionError("cg ran a check it leaves to the instructor")

        result = cg.run_criterion(check, None)
        self.assertEqual((result.passed, result.note), (None, None))

    def test_a_bonus_criterion_is_marked(self):
        @aws.criterion("A criterion.", bonus=True)
        def check(aws_object):
            return True

        self.assertTrue(cg.run_criterion(check, None).bonus)

    def test_a_criterion_is_not_a_bonus_by_default(self):
        @aws.criterion("A criterion.")
        def check(aws_object):
            return True

        self.assertFalse(check.bonus)
        self.assertFalse(cg.run_criterion(check, None).bonus)

    def test_the_need_is_kept(self):
        @aws.criterion("A criterion.", need="One")
        def check(aws_object):
            return True

        result = cg.run_criterion(check, None)
        self.assertEqual((result.passed, result.need), (True, "One"))

    def test_a_bug_fails_without_stopping_cg(self):
        def check(aws_object):
            return {}["missing"]

        check.criterion = "A criterion."
        result = cg.run_criterion(check, None)
        self.assertFalse(result.passed)
        self.assertIn("KeyError", result.note)


class MainTest(unittest.TestCase):
    """cg from start to finish, with the Stubber in place of AWS and a made-up check file."""

    def setUp(self):
        self.reports = tempfile.TemporaryDirectory()
        self.addCleanup(self.reports.cleanup)
        self.stubbed = StubbedAws()
        self.replace("REPORTS", Path(self.reports.name))
        self.replace("check_version", lambda repo: "current")
        self.replace("version", lambda repo: VERSION)
        self.replace("load_check_file", lambda name: CHECK_FILE)
        self.replace("Aws", lambda: self.stubbed.aws)

    def replace(self, name, stand_in):
        """Swap one part of cg for a stand-in until the test ends."""
        patch = mock.patch.object(cg, name, stand_in)
        patch.start()
        self.addCleanup(patch.stop)

    def answer(self, groups):
        """Queue an answer for every call the made-up check file causes, in order."""
        instance = {"InstanceId": "i-example", "State": {"Name": "running"}}
        self.stubbed.answer("sts", "get_caller_identity", dict(IDENTITY))
        self.stubbed.answer("ec2", "describe_security_groups", {"SecurityGroups": groups})
        self.stubbed.answer("ec2", "describe_instances", {"Reservations": [{"Instances": [instance]}]})

    def test_everything_passes_and_saves_the_report(self):
        self.answer(groups=[{"GroupId": "sg-example"}])
        code, printed = quietly(cg.main, ["1"])
        self.stubbed.check_all_used()
        self.assertEqual(code, 0)
        self.assertEqual(printed.count("  PASS  "), 2)
        self.assertIn(messages.TITLE.format(version=VERSION, name="Lab 1", tickets="EXAMPLE"), printed)
        self.assertIn(messages.SAVED.format(path="~/lab-reports/lab-01-report.txt"), printed)
        self.assertNotIn(messages.SEE_REPORT, printed)
        report = (Path(self.reports.name) / "lab-01-report.txt").read_text(encoding="utf-8")
        self.assertIn("[3] aws ec2 describe-instances", report)

    def test_a_check_file_with_bonus_criteria_shows_its_bonus_line(self):
        self.replace("load_check_file", lambda name: BONUS_CHECK_FILE)
        self.answer(groups=[{"GroupId": "sg-example"}])
        code, printed = quietly(cg.main, ["1"])
        self.stubbed.check_all_used()
        self.assertEqual(code, 0)
        self.assertEqual(printed.count("  PASS  "), 3)
        self.assertIn("  " + messages.BONUS_HEADING + "\n  PASS  The example bonus works.\n", printed)
        self.assertIn("  " + messages.BONUS.format(points=0.5, met=1, count=1) + "\n", printed)
        report = (Path(self.reports.name) / "lab-01-report.txt").read_text(encoding="utf-8")
        self.assertIn("  " + messages.BONUS.format(points=0.5, met=1, count=1) + "\n", report)

    def test_a_check_file_without_bonus_criteria_shows_no_bonus_line(self):
        self.answer(groups=[{"GroupId": "sg-example"}])
        printed = quietly(cg.main, ["1"])[1]
        self.assertNotIn("Bonus", printed)
        self.assertNotIn(messages.BONUS_HEADING, printed)

    def test_a_fail_with_a_note_points_to_the_report(self):
        self.answer(groups=[])
        code, printed = quietly(cg.main, ["1"])
        self.stubbed.check_all_used()
        self.assertEqual(code, 0)
        self.assertEqual(printed.count("  PASS  "), 1)
        self.assertEqual(printed.count("  FAIL  "), 1)
        self.assertIn("  " + messages.SEE_REPORT, printed)

    def run_exam(self, text):
        """Run cg on an exam name that grades the made-up check file. Returns what it printed."""
        self.answer(groups=[{"GroupId": "sg-example"}])
        code, printed = quietly(cg.main, [text])
        self.stubbed.check_all_used()
        self.assertEqual(code, 0)
        return printed

    def read_report(self, name):
        return (Path(self.reports.name) / name).read_text(encoding="utf-8")

    def test_the_midterm_has_its_own_title_report_and_upload_line(self):
        printed = self.run_exam("midterm")
        self.assertIn(messages.TITLE.format(version=VERSION, name=messages.MIDTERM_NAME, tickets="EXAMPLE"), printed)
        self.assertIn(messages.SAVED.format(path="~/lab-reports/midterm-report.txt"), printed)
        self.assertIn("\n  cg midterm\n", self.read_report("midterm-report.txt"))
        self.assertEqual(os.listdir(self.reports.name), ["midterm-report.txt"])

    def test_the_practice_has_its_own_title_report_and_no_upload_line(self):
        printed = self.run_exam("practice")
        self.assertIn(
            messages.TITLE.format(version=VERSION, name=messages.PRACTICE_NAME, tickets="EXAMPLE"), printed)
        self.assertIn(messages.SAVED_NO_UPLOAD.format(path="~/lab-reports/practice-report.txt"), printed)
        self.assertNotIn("Blackboard", printed)
        self.assertIn("\n  cg practice\n", self.read_report("practice-report.txt"))
        self.assertEqual(os.listdir(self.reports.name), ["practice-report.txt"])

    def test_the_final_has_its_own_title_report_and_upload_line(self):
        printed = self.run_exam("final")
        self.assertIn(messages.TITLE.format(version=VERSION, name=messages.FINAL_NAME, tickets="EXAMPLE"), printed)
        self.assertIn(messages.SAVED.format(path="~/lab-reports/final-report.txt"), printed)
        self.assertIn("\n  cg final\n", self.read_report("final-report.txt"))
        self.assertEqual(os.listdir(self.reports.name), ["final-report.txt"])

    def test_an_exam_name_in_capitals_runs_the_exam(self):
        printed = self.run_exam("MIDTERM")
        self.assertIn(messages.MIDTERM_NAME, printed)

    def test_every_lab_still_uploads_and_reruns_with_its_number(self):
        self.answer(groups=[{"GroupId": "sg-example"}])
        printed = quietly(cg.main, ["07"])[1]
        self.assertIn("Lab 7", printed)
        self.assertIn(messages.SAVED.format(path="~/lab-reports/lab-07-report.txt"), printed)
        self.assertIn("\n  cg 7\n", self.read_report("lab-07-report.txt"))

    def test_an_old_copy_grades_nothing(self):
        self.replace("check_version", lambda repo: "behind")
        code, printed = quietly(cg.main, ["1"])
        self.assertEqual(code, 1)
        self.assertIn(messages.PULL_COMMAND, printed)
        self.assertEqual(self.stubbed.aws.calls, [])

    def test_no_github_grades_nothing(self):
        self.replace("check_version", lambda repo: "unknown")
        code, printed = quietly(cg.main, ["1"])
        self.assertEqual(code, 1)
        self.assertIn(messages.CANNOT_CHECK, printed)
        self.assertEqual(self.stubbed.aws.calls, [])

    def test_a_lab_without_a_check_file(self):
        self.replace("load_check_file", lambda name: None)
        code, printed = quietly(cg.main, ["1"])
        self.assertEqual(code, 1)
        self.assertIn(messages.NO_CHECK_FILE.format(name="Lab 1"), printed)

    def test_no_account_grades_nothing(self):
        self.stubbed.refuse("sts", "get_caller_identity", code="ExpiredToken")
        code, printed = quietly(cg.main, ["1"])
        self.assertEqual(code, 1)
        self.assertIn(messages.NO_ACCOUNT, printed)


if __name__ == "__main__":
    unittest.main()
