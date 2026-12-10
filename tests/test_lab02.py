"""Tests for labs/lab02.py: a passing and a failing test for every criterion.

Every AWS answer and web page here is made up.
"""

import unittest
from unittest import mock

from helpers import StubbedAws  # first: it sets the import path

import aws
from labs import lab02

FILTERS = [
    aws.tag_filter(lab02.TAG),
    {"Name": "instance-state-name", "Values": aws.LIVE_STATES},
]
ADDRESS = "203.0.113.10"  # an address reserved for examples


class Lab02Test(unittest.TestCase):
    def setUp(self):
        self.stubbed = StubbedAws()

    def tearDown(self):
        self.stubbed.check_all_used()

    # Made-up answers for each call

    def answer_instances(self, *states, address=ADDRESS):
        """Queue the EC2 instances found. Each one is its state."""
        found = [{"InstanceId": "i-example", "State": {"Name": state}} for state in states]
        if address:
            for instance in found:
                instance["PublicIpAddress"] = address
        self.stubbed.answer("ec2", "describe_instances", {"Reservations": [{"Instances": found}]}, {"Filters": FILTERS})

    def answer_events(self, *names):
        """Queue the CloudTrail events found for the EC2 instance. Each one is its name."""
        found = {"Events": [{"EventName": name} for name in names]}
        lookup = {"LookupAttributes": [{"AttributeKey": "ResourceName", "AttributeValue": "i-example"}]}
        self.stubbed.answer("cloudtrail", "lookup_events", found, lookup)

    def answer_page(self, **answer):
        """Stand in for the web server: return_value is its page, side_effect an error."""
        patch = mock.patch.object(aws, "get_page", **answer)
        self.addCleanup(patch.stop)
        return patch.start()

    # server_is_running

    def test_running_passes(self):
        self.answer_instances("running")
        self.assertTrue(lab02.server_is_running(self.stubbed.aws))

    def test_running_fails_when_stopped(self):
        self.answer_instances("stopped")
        self.assertFalse(lab02.server_is_running(self.stubbed.aws))

    def test_running_fails_without_a_tagged_instance(self):
        self.answer_instances()
        with self.assertRaises(aws.Problem):
            lab02.server_is_running(self.stubbed.aws)

    def test_running_fails_with_two_tagged_instances(self):
        self.answer_instances("running", "running")
        with self.assertRaises(aws.Problem):
            lab02.server_is_running(self.stubbed.aws)

    # page_opens

    def test_page_passes(self):
        self.answer_instances("running")
        get_page = self.answer_page(return_value=f"<h1>{lab02.PAGE_TEXT}</h1>")
        self.assertTrue(lab02.page_opens(self.stubbed.aws))
        get_page.assert_called_once_with(ADDRESS)

    def test_page_fails_with_another_page(self):
        self.answer_instances("running")
        self.answer_page(return_value="<h1>Example</h1>")
        with self.assertRaises(aws.Problem):
            lab02.page_opens(self.stubbed.aws)

    def test_page_fails_when_it_does_not_load(self):
        self.answer_instances("running")
        self.answer_page(side_effect=TimeoutError("timed out"))
        with self.assertRaises(aws.Problem):
            lab02.page_opens(self.stubbed.aws)

    def test_page_fails_without_a_public_address(self):
        self.answer_instances("stopped", address=None)
        get_page = self.answer_page(return_value=lab02.PAGE_TEXT)
        with self.assertRaises(aws.Problem):
            lab02.page_opens(self.stubbed.aws)
        get_page.assert_not_called()

    # connected_through_instance_connect

    def test_connected_passes(self):
        self.answer_instances("running")
        self.answer_events("SendSSHPublicKey", "RunInstances")
        self.assertTrue(lab02.connected_through_instance_connect(self.stubbed.aws))

    def test_connected_fails_without_the_event(self):
        self.answer_instances("running")
        self.answer_events("RunInstances")
        with self.assertRaises(aws.Problem):
            lab02.connected_through_instance_connect(self.stubbed.aws)


if __name__ == "__main__":
    unittest.main()
