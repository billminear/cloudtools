"""Tests for labs/lab12.py: a passing and a failing test for every criterion cg checks.

Every AWS answer here is made up.
"""

import unittest

from helpers import IDENTITY, StubbedAws  # first: it sets the import path

import aws
import cg
import messages
from labs import lab12

ACCOUNT = IDENTITY["Account"]
TOPIC = f"arn:aws:sns:us-east-1:{ACCOUNT}:{lab12.TOPIC}"
OTHER_TOPIC = f"arn:aws:sns:us-east-1:{ACCOUNT}:example"
BUDGET_ARN = f"arn:aws:budgets::{ACCOUNT}:budget/{lab12.BUDGET}"
BUDGET_PARAMS = {"AccountId": ACCOUNT, "BudgetName": lab12.BUDGET}

GOOD_BUDGET = {
    "BudgetName": lab12.BUDGET,
    "BudgetLimit": {"Amount": f"{lab12.AMOUNT}.0", "Unit": "USD"},
    "TimeUnit": "MONTHLY",
    "BudgetType": "COST",
}

# Each alert criterion's check, with the alert it looks for
ALERT_CHECKS = [
    (lab12.actual_spend_notifies, "ACTUAL", lab12.ACTUAL_THRESHOLD),
    (lab12.forecasted_spend_notifies, "FORECASTED", lab12.FORECASTED_THRESHOLD),
]


def an_alert(kind, threshold, **changes):
    """A made-up alert on the budget."""
    alert = {"NotificationType": kind, "ComparisonOperator": "GREATER_THAN", "Threshold": float(threshold)}
    return dict(alert, **changes)


class Lab12Test(unittest.TestCase):
    def setUp(self):
        self.stubbed = StubbedAws()

    def tearDown(self):
        self.stubbed.check_all_used()

    # Made-up answers for each call

    def answer_budget(self, **changes):
        """Queue the budget, with any settings that differ. A setting of None is left out."""
        budget = {name: value for name, value in dict(GOOD_BUDGET, **changes).items() if value is not None}
        self.stubbed.answer("sts", "get_caller_identity", dict(IDENTITY))
        self.stubbed.answer("budgets", "describe_budget", {"Budget": budget}, BUDGET_PARAMS)

    def answer_tags(self, *tags):
        found = [{"Key": key, "Value": value} for key, value in tags]
        self.stubbed.answer("budgets", "list_tags_for_resource", {"ResourceTags": found}, {"ResourceARN": BUDGET_ARN})

    def answer_alerts(self, *alerts):
        self.stubbed.answer(
            "budgets", "describe_notifications_for_budget", {"Notifications": list(alerts)}, BUDGET_PARAMS)

    def answer_topic(self, *arns):
        found = {"Topics": [{"TopicArn": arn} for arn in arns or [TOPIC]]}
        self.stubbed.answer("sns", "list_topics", found, {})

    def answer_subscribers(self, kind, threshold, *subscribers):
        """Queue what an alert notifies. Each subscriber is its type and its address."""
        found = [{"SubscriptionType": type_, "Address": address} for type_, address in subscribers]
        alert = {"NotificationType": kind, "ComparisonOperator": "GREATER_THAN", "Threshold": threshold}
        self.stubbed.answer(
            "budgets", "describe_subscribers_for_notification", {"Subscribers": found},
            dict(BUDGET_PARAMS, Notification=alert))

    # Shared by the tests

    def fresh(self, case):
        """Start one of several cases in a test, with a fresh Stubber."""
        self.stubbed.check_all_used()
        self.stubbed = StubbedAws()
        return self.subTest(case=case)

    def assert_problem(self, check, message):
        """Run a check that must fail with exactly this note."""
        with self.assertRaises(aws.Problem) as raised:
            check(self.stubbed.aws)
        self.assertEqual(str(raised.exception), message)

    # Every criterion that reads the budget

    def test_the_budget_is_missing(self):
        checks = [lab12.budget_exists, lab12.budget_has_tag, lab12.actual_spend_notifies, lab12.forecasted_spend_notifies]
        for check in checks:
            with self.fresh(check.__name__):
                self.stubbed.answer("sts", "get_caller_identity", dict(IDENTITY))
                self.stubbed.refuse("budgets", "describe_budget", code="NotFoundException")
                self.assert_problem(check, messages.NO_BUDGET.format(name=lab12.BUDGET))

    def test_another_error_is_not_a_missing_budget(self):
        self.stubbed.answer("sts", "get_caller_identity", dict(IDENTITY))
        self.stubbed.refuse("budgets", "describe_budget", code="AccessDeniedException")
        with self.assertRaises(aws.AwsError):
            lab12.budget_exists(self.stubbed.aws)

    # budget_exists

    def test_budget_passes(self):
        for amount in (f"{lab12.AMOUNT}", f"{lab12.AMOUNT}.0", f"{lab12.AMOUNT}.00"):
            with self.fresh(amount):
                self.answer_budget(BudgetLimit={"Amount": amount, "Unit": "USD"})
                self.assertTrue(lab12.budget_exists(self.stubbed.aws))

    def test_budget_fails_with_another_setting(self):
        changes = [
            {"BudgetLimit": {"Amount": "50.0", "Unit": "USD"}},
            {"BudgetLimit": {"Amount": f"{lab12.AMOUNT}.0", "Unit": "EUR"}},
            {"BudgetLimit": None},
            {"TimeUnit": "DAILY"},
            {"BudgetType": "USAGE"},
        ]
        for change in changes:
            with self.fresh(change):
                self.answer_budget(**change)
                self.assert_problem(lab12.budget_exists, messages.OTHER_BUDGET.format(
                    name=lab12.BUDGET, amount=lab12.AMOUNT))

    # budget_has_tag

    def test_tag_passes(self):
        self.answer_budget()
        self.answer_tags(("color", "blue"), lab12.TAG)
        self.assertTrue(lab12.budget_has_tag(self.stubbed.aws))

    def test_tag_fails_without_it(self):
        key, value = lab12.TAG
        for tags in ([], [(key, "example")], [("example", value)]):
            with self.fresh(tags):
                self.answer_budget()
                self.answer_tags(*tags)
                self.assert_problem(lab12.budget_has_tag, messages.NO_BUDGET_TAG.format(
                    name=lab12.BUDGET, key=key, value=value))

    # actual_spend_notifies and forecasted_spend_notifies

    def test_alert_passes(self):
        for check, kind, threshold in ALERT_CHECKS:
            for change in ({}, {"ThresholdType": "PERCENTAGE"}):
                with self.fresh((kind, change)):
                    self.answer_budget()
                    self.answer_alerts(an_alert(kind, 50), an_alert(kind, threshold, **change))
                    self.answer_topic(OTHER_TOPIC, TOPIC)
                    self.answer_subscribers(kind, threshold, ("EMAIL", "ana@example.com"), ("SNS", TOPIC))
                    self.assertTrue(check(self.stubbed.aws))

    def test_alert_fails_with_another_alert(self):
        for check, kind, threshold in ALERT_CHECKS:
            other_kind = "FORECASTED" if kind == "ACTUAL" else "ACTUAL"
            cases = [
                [],
                [an_alert(other_kind, threshold)],
                [an_alert(kind, 85)],
                [an_alert(kind, threshold, ComparisonOperator="LESS_THAN")],
                [an_alert(kind, threshold, ThresholdType="ABSOLUTE_VALUE")],
            ]
            for alerts in cases:
                with self.fresh((kind, alerts)):
                    self.answer_budget()
                    self.answer_alerts(*alerts)
                    self.assert_problem(check, messages.NO_BUDGET_ALERT.format(
                        name=lab12.BUDGET, kind=kind.lower(), threshold=threshold))

    def test_alert_fails_without_the_topic(self):
        for check, kind, threshold in ALERT_CHECKS:
            with self.fresh(kind):
                self.answer_budget()
                self.answer_alerts(an_alert(kind, threshold))
                self.answer_topic(OTHER_TOPIC)
                self.assert_problem(check, messages.NO_TOPIC.format(name=lab12.TOPIC))

    def test_alert_fails_when_it_notifies_something_else(self):
        for check, kind, threshold in ALERT_CHECKS:
            for subscribers in ([("EMAIL", "ana@example.com")], [("SNS", OTHER_TOPIC)]):
                with self.fresh((kind, subscribers)):
                    self.answer_budget()
                    self.answer_alerts(an_alert(kind, threshold))
                    self.answer_topic()
                    self.answer_subscribers(kind, threshold, *subscribers)
                    self.assert_problem(check, messages.BUDGET_NOT_NOTIFYING.format(
                        name=lab12.BUDGET, topic=lab12.TOPIC, kind=kind.lower(), threshold=threshold))

    # The criteria cg does not check

    def test_the_instructor_checks_the_last_two(self):
        checked = [check.instructor for check in cg.criteria(lab12)]
        self.assertEqual(checked, [False, False, False, False, True, True])

    # The commands the report shows

    def test_the_commands(self):
        self.answer_budget()
        self.answer_tags(lab12.TAG)
        self.answer_alerts(an_alert("ACTUAL", lab12.ACTUAL_THRESHOLD))
        self.answer_topic()
        self.answer_subscribers("ACTUAL", lab12.ACTUAL_THRESHOLD, ("SNS", TOPIC))
        lab12.budget_has_tag(self.stubbed.aws)
        lab12.actual_spend_notifies(self.stubbed.aws)
        budget = f"--account-id {ACCOUNT} --budget-name {lab12.BUDGET}"
        self.assertEqual([call.cli for call in self.stubbed.aws.calls], [
            "aws sts get-caller-identity",
            f"aws budgets describe-budget {budget}",
            f"aws budgets list-tags-for-resource --resource-arn {BUDGET_ARN}",
            f"aws budgets describe-notifications-for-budget {budget}",
            "aws sns list-topics",
            f"aws budgets describe-subscribers-for-notification {budget} --notification"
            f" NotificationType=ACTUAL,ComparisonOperator=GREATER_THAN,Threshold={lab12.ACTUAL_THRESHOLD}",
        ])


if __name__ == "__main__":
    unittest.main()
