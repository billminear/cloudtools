"""Tests for labs/lab01.py: a passing and a failing test for every criterion.

Every AWS answer here is made up.
"""

import json
import unittest

from helpers import StubbedAws  # first: it sets the import path

import aws
import messages
from labs import lab01

CLI = "aws-cli/2.0.0 example"
QUERY = 'Events[?contains(CloudTrailEvent, `"aws-cli/"`)]'

# Each check and the CloudTrail event name it looks for
CHECKS = [
    (lab01.identity_returned, "GetCallerIdentity"),
    (lab01.zones_listed, "DescribeAvailabilityZones"),
]


class Lab01Test(unittest.TestCase):
    def setUp(self):
        self.stubbed = StubbedAws()

    def tearDown(self):
        self.stubbed.check_all_used()

    def answer_events(self, event_name, *records):
        """Queue CloudTrail's events with this name. Each record is a CloudTrailEvent's contents."""
        found = [{"EventName": event_name, "CloudTrailEvent": json.dumps(record)} for record in records]
        lookup = [{"AttributeKey": "EventName", "AttributeValue": event_name}]
        self.stubbed.answer("cloudtrail", "lookup_events", {"Events": found}, {"LookupAttributes": lookup})

    def fresh(self, case):
        """Start one of several cases in a test, with a fresh Stubber."""
        self.stubbed.check_all_used()
        self.stubbed = StubbedAws()
        return self.subTest(case=case)

    def test_each_check_passes_with_a_cli_call(self):
        for check, event_name in CHECKS:
            with self.fresh(event_name):
                self.answer_events(event_name, {"userAgent": "Example Browser"}, {"userAgent": CLI})
                self.assertTrue(check(self.stubbed.aws))

    def test_each_check_fails_without_a_cli_call_that_worked(self):
        cases = [
            [],
            [{"userAgent": "Example Browser"}],
            [{"userAgent": "Boto3/1.0.0 example"}],
            [{"userAgent": f"Example not {CLI}"}],
            [{"userAgent": CLI, "errorCode": "Example"}],
        ]
        for check, event_name in CHECKS:
            for records in cases:
                with self.fresh((event_name, records)):
                    self.answer_events(event_name, *records)
                    with self.assertRaises(aws.Problem) as raised:
                        check(self.stubbed.aws)
                    self.assertEqual(str(raised.exception), messages.NO_CLI_CALL_YET.format(event=event_name))

    def test_the_commands(self):
        self.answer_events("GetCallerIdentity", {"userAgent": "Example Browser"}, {"userAgent": CLI})
        lab01.identity_returned(self.stubbed.aws)
        call = self.stubbed.aws.calls[0]
        self.assertEqual(
            call.cli,
            "aws cloudtrail lookup-events --lookup-attributes AttributeKey=EventName,AttributeValue=GetCallerIdentity"
            f" --query '{QUERY}'")
        self.assertEqual([json.loads(event["CloudTrailEvent"]) for event in call.output], [{"userAgent": CLI}])


if __name__ == "__main__":
    unittest.main()
