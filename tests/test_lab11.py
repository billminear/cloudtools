"""Tests for labs/lab11.py: a passing and a failing test for every criterion.

Every AWS answer here is made up.
"""

import json
import unittest

from helpers import StubbedAws  # first: it sets the import path

import aws
import messages
from labs import lab11

ARN = "arn:aws:{service}:us-east-1:123456789012:{name}"
TOPIC = ARN.format(service="sns", name=lab11.TOPIC)
OTHER_TOPIC = ARN.format(service="sns", name="example")
SUBSCRIPTION = f"{TOPIC}:example"
SERVER = "i-example"

GOOD_ALARM = {
    "AlarmName": lab11.ALARM,
    "ActionsEnabled": True,
    "AlarmActions": [TOPIC],
    "Namespace": "AWS/EC2",
    "MetricName": lab11.METRIC,
    "Dimensions": [{"Name": "InstanceId", "Value": SERVER}],
    "Statistic": lab11.STATISTIC,
    "Period": lab11.PERIOD,
    "ComparisonOperator": "GreaterThanThreshold",
    "Threshold": float(lab11.THRESHOLD),
    "EvaluationPeriods": 1,
    "DatapointsToAlarm": 1,
}

# Entries in an alarm's history, as (kind, details)
WENT_OFF = ("StateUpdate", {"newState": {"stateValue": "ALARM"}})
WENT_OK = ("StateUpdate", {"oldState": {"stateValue": "ALARM"}, "newState": {"stateValue": "OK"}})
NOTIFIED = ("Action", {"actionState": "Succeeded", "notificationResource": TOPIC})
NOTIFIED_OTHER = ("Action", {"actionState": "Succeeded", "notificationResource": OTHER_TOPIC})
NOT_SENT = ("Action", {"actionState": "Failed", "notificationResource": TOPIC})
OTHER_ACTION = ("Action", {"actionState": "Succeeded"})
CREATED = ("ConfigurationUpdate", {"type": "Create"})
DELETED = ("ConfigurationUpdate", {"type": "Delete"})

CLI = "aws-cli/2.0.0 example"
LAB_FILTER = {"name": "key", "valueSet": {"items": [{"value": "lab"}]}}
OTHER_KEY_FILTER = {"name": "key", "valueSet": {"items": [{"value": "example"}]}}
RESOURCE_FILTER = {"name": "resource-id", "valueSet": {"items": [{"value": "lab"}]}}


class Lab11Test(unittest.TestCase):
    def setUp(self):
        self.stubbed = StubbedAws()

    def tearDown(self):
        self.stubbed.check_all_used()

    # Made-up answers for each call

    def answer_topic(self, *arns):
        found = {"Topics": [{"TopicArn": arn} for arn in arns or [TOPIC]]}
        self.stubbed.answer("sns", "list_topics", found, {})

    def answer_subscriptions(self, *subscriptions):
        """Queue the topic's subscriptions. Each one is its protocol and its ARN."""
        found = [{"Protocol": protocol, "SubscriptionArn": arn} for protocol, arn in subscriptions]
        self.stubbed.answer("sns", "list_subscriptions_by_topic", {"Subscriptions": found}, {"TopicArn": TOPIC})

    def answer_alarm(self, **changes):
        """Queue the alarm, with any settings that differ. A setting of None is left out."""
        alarm = {name: value for name, value in dict(GOOD_ALARM, **changes).items() if value is not None}
        self.stubbed.answer("cloudwatch", "describe_alarms", {"MetricAlarms": [alarm]}, {"AlarmNames": [lab11.ALARM]})

    def answer_server(self, count=1):
        found = {"Reservations": [{"Instances": [{"InstanceId": SERVER}]}] * count}
        filters = [
            aws.tag_filter(lab11.SERVER_TAG),
            {"Name": "instance-state-name", "Values": aws.LIVE_STATES},
            aws.tag_filter(("Name", lab11.WEB_SERVER)),
        ]
        self.stubbed.answer("ec2", "describe_instances", found, {"Filters": filters})

    def answer_history(self, *entries):
        """Queue the alarm's history, newest first. Each entry is its kind and its details."""
        found = [{"HistoryItemType": kind, "HistoryData": json.dumps(details)} for kind, details in entries]
        params = {"AlarmName": lab11.ALARM, "ScanBy": "TimestampDescending"}
        self.stubbed.answer("cloudwatch", "describe_alarm_history", {"AlarmHistoryItems": found}, params)

    def answer_events(self, *records):
        """Queue the DescribeTags events. Each one is its CloudTrail record."""
        found = [{"EventName": "DescribeTags", "CloudTrailEvent": json.dumps(record)} for record in records]
        lookup = [{"AttributeKey": "EventName", "AttributeValue": "DescribeTags"}]
        self.stubbed.answer("cloudtrail", "lookup_events", {"Events": found}, {"LookupAttributes": lookup})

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

    # subscription_is_confirmed

    def test_subscription_passes(self):
        self.answer_topic()
        self.answer_subscriptions(("email", SUBSCRIPTION))
        self.assertTrue(lab11.subscription_is_confirmed(self.stubbed.aws))

    def test_subscription_passes_with_others_beside_it(self):
        self.answer_topic(OTHER_TOPIC, TOPIC)
        self.answer_subscriptions(("email", "PendingConfirmation"), ("sqs", SUBSCRIPTION), ("email", SUBSCRIPTION))
        self.assertTrue(lab11.subscription_is_confirmed(self.stubbed.aws))

    def test_subscription_fails_without_a_confirmed_email(self):
        cases = [
            [],
            [("email", "PendingConfirmation")],
            [("email", "Deleted")],
            [("email-json", SUBSCRIPTION)],
            [("sqs", SUBSCRIPTION)],
        ]
        for subscriptions in cases:
            with self.fresh(subscriptions):
                self.answer_topic()
                self.answer_subscriptions(*subscriptions)
                self.assert_problem(lab11.subscription_is_confirmed, messages.NO_SUBSCRIPTION.format(topic=lab11.TOPIC))

    def test_subscription_fails_without_the_topic(self):
        self.answer_topic(OTHER_TOPIC)
        self.assert_problem(lab11.subscription_is_confirmed, messages.NO_TOPIC.format(name=lab11.TOPIC))

    # Every criterion that reads the alarm

    def test_the_alarm_is_missing(self):
        checks = [
            lab11.alarm_watches_cpu, lab11.alarm_has_threshold, lab11.alarm_notifies_topic,
            lab11.alarm_went_off, lab11.alarm_sent_notification,
        ]
        for check in checks:
            with self.fresh(check.__name__):
                self.stubbed.answer("cloudwatch", "describe_alarms", {"MetricAlarms": []})
                self.assert_problem(check, messages.NO_ALARM.format(name=lab11.ALARM))

    # alarm_watches_cpu

    def test_metric_passes(self):
        self.answer_alarm()
        self.answer_server()
        self.assertTrue(lab11.alarm_watches_cpu(self.stubbed.aws))

    def test_metric_fails_with_another_setting(self):
        changes = [
            {"Namespace": "Example"},
            {"MetricName": "NetworkIn"},
            {"Dimensions": [{"Name": "InstanceId", "Value": "i-other"}]},
            {"Dimensions": []},
            {"Statistic": "Maximum"},
            {"Statistic": None, "ExtendedStatistic": "p90"},
            {"Period": 60},
        ]
        for change in changes:
            with self.fresh(change):
                self.answer_alarm(**change)
                self.answer_server()
                self.assert_problem(lab11.alarm_watches_cpu, messages.OTHER_METRIC.format(
                    alarm=lab11.ALARM, statistic=lab11.STATISTIC, metric=lab11.METRIC,
                    period=lab11.PERIOD, instance=SERVER))

    def test_metric_fails_without_the_server(self):
        self.answer_alarm()
        self.answer_server(count=0)
        key, value = lab11.SERVER_TAG
        kind = messages.NAMED.format(kind=messages.EC2_INSTANCE, name=lab11.WEB_SERVER)
        self.assert_problem(lab11.alarm_watches_cpu, messages.NONE_FOUND.format(kind=kind, key=key, value=value))

    # alarm_has_threshold

    def test_threshold_passes(self):
        for change in ({}, {"DatapointsToAlarm": None}):
            with self.fresh(change):
                self.answer_alarm(**change)
                self.assertTrue(lab11.alarm_has_threshold(self.stubbed.aws))

    def test_threshold_fails_with_another_setting(self):
        changes = [
            {"Threshold": 80.0},
            {"ComparisonOperator": "GreaterThanOrEqualToThreshold"},
            {"ComparisonOperator": "LessThanThreshold"},
            {"EvaluationPeriods": 3, "DatapointsToAlarm": 1},
            {"EvaluationPeriods": 3, "DatapointsToAlarm": None},
        ]
        for change in changes:
            with self.fresh(change):
                self.answer_alarm(**change)
                self.assert_problem(lab11.alarm_has_threshold, messages.OTHER_THRESHOLD.format(
                    alarm=lab11.ALARM, threshold=lab11.THRESHOLD))

    # alarm_notifies_topic

    def test_notify_passes(self):
        self.answer_alarm(AlarmActions=[OTHER_TOPIC, TOPIC])
        self.answer_topic()
        self.assertTrue(lab11.alarm_notifies_topic(self.stubbed.aws))

    def test_notify_fails_with_another_action(self):
        for actions in ([], [OTHER_TOPIC]):
            with self.fresh(actions):
                self.answer_alarm(AlarmActions=actions, OKActions=[TOPIC])
                self.answer_topic()
                self.assert_problem(lab11.alarm_notifies_topic, messages.NOT_NOTIFYING.format(
                    alarm=lab11.ALARM, topic=lab11.TOPIC))

    def test_notify_fails_with_actions_turned_off(self):
        self.answer_alarm(ActionsEnabled=False)
        self.assert_problem(lab11.alarm_notifies_topic, messages.NOT_NOTIFYING.format(
            alarm=lab11.ALARM, topic=lab11.TOPIC))

    # alarm_went_off

    def test_went_off_passes(self):
        for history in ([WENT_OFF, CREATED], [WENT_OK, NOTIFIED, WENT_OFF, CREATED], [WENT_OFF, CREATED, DELETED]):
            with self.fresh(history):
                self.answer_alarm()
                self.answer_history(*history)
                self.assertTrue(lab11.alarm_went_off(self.stubbed.aws))

    def test_went_off_fails_when_it_never_did(self):
        # In the last one, an earlier alarm of the same name went off before it was deleted.
        for history in ([], [CREATED], [WENT_OK, CREATED], [WENT_OK, CREATED, DELETED, WENT_OFF]):
            with self.fresh(history):
                self.answer_alarm()
                self.answer_history(*history)
                self.assert_problem(lab11.alarm_went_off, messages.NO_ALARM_STATE.format(alarm=lab11.ALARM))

    # alarm_sent_notification

    def test_notification_passes(self):
        self.answer_alarm()
        self.answer_history(WENT_OK, NOTIFIED, WENT_OFF, CREATED)
        self.answer_topic()
        self.assertTrue(lab11.alarm_sent_notification(self.stubbed.aws))

    def test_notification_fails_when_none_was_sent(self):
        cases = [
            [WENT_OFF],
            [NOT_SENT, WENT_OFF],
            [NOTIFIED_OTHER, WENT_OFF],
            [OTHER_ACTION, WENT_OFF],
            [WENT_OFF, CREATED, DELETED, NOTIFIED],
        ]
        for history in cases:
            with self.fresh(history):
                self.answer_alarm()
                self.answer_history(*history)
                self.answer_topic()
                self.assert_problem(lab11.alarm_sent_notification, messages.NO_NOTIFICATION.format(
                    alarm=lab11.ALARM, topic=lab11.TOPIC))

    # tags_were_listed

    def test_tags_passes(self):
        requests = [
            {"filterSet": {"items": [LAB_FILTER]}},
            {"filterSet": {"items": [RESOURCE_FILTER, LAB_FILTER]}},
            {"filterSet": {}},
            None,
        ]
        for request in requests:
            with self.fresh(request):
                self.answer_events(
                    {"userAgent": "Example Browser"}, {"userAgent": CLI, "requestParameters": request})
                self.assertTrue(lab11.tags_were_listed(self.stubbed.aws))

    def test_tags_fails_without_the_cli(self):
        request = {"filterSet": {"items": [LAB_FILTER]}}
        cases = [
            [],
            [{"userAgent": "Example Browser", "requestParameters": request}],
            [{"userAgent": f"Example not {CLI}", "requestParameters": request}],
            [{"userAgent": CLI, "requestParameters": request, "errorCode": "Example"}],
            [{"userAgent": CLI, "requestParameters": {"filterSet": {"items": [OTHER_KEY_FILTER]}}}],
            [{"userAgent": CLI, "requestParameters": {"filterSet": {"items": [RESOURCE_FILTER]}}}],
        ]
        for records in cases:
            with self.fresh(records):
                self.answer_events(*records)
                self.assert_problem(lab11.tags_were_listed, messages.NO_TAG_LIST_YET.format(key="lab"))

    # The commands the report shows

    def test_the_commands(self):
        self.answer_alarm()
        self.answer_history(WENT_OFF)
        lab11.alarm_went_off(self.stubbed.aws)
        self.assertEqual([call.cli for call in self.stubbed.aws.calls], [
            f"aws cloudwatch describe-alarms --alarm-names {lab11.ALARM}",
            f"aws cloudwatch describe-alarm-history --alarm-name {lab11.ALARM} --scan-by TimestampDescending",
        ])

    def test_only_the_cli_events_are_kept(self):
        self.answer_events({"userAgent": "Example Browser"}, {"userAgent": CLI})
        lab11.tags_were_listed(self.stubbed.aws)
        call = self.stubbed.aws.calls[0]
        self.assertEqual(
            call.cli,
            "aws cloudtrail lookup-events --lookup-attributes AttributeKey=EventName,AttributeValue=DescribeTags"
            """ --query 'Events[?contains(CloudTrailEvent, `"aws-cli/"`)]'""")
        self.assertEqual([json.loads(event["CloudTrailEvent"]) for event in call.output], [{"userAgent": CLI}])


if __name__ == "__main__":
    unittest.main()
