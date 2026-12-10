"""Tests for labs/lab03.py: a passing and a failing test for every criterion.

Every AWS answer here is made up.
"""

import unittest

from helpers import StubbedAws  # first: it sets the import path

import aws
from labs import lab03

TAG_FILTER = aws.tag_filter(lab03.TAG)
STATE_FILTER = {"Name": "instance-state-name", "Values": aws.LIVE_STATES}
ANYWHERE = {"CidrIp": "0.0.0.0/0"}
ONE_RANGE = {"CidrIp": "203.0.113.0/24"}  # a range reserved for examples


def rule(port, ranges=(), prefix_lists=()):
    """Make an inbound rule that opens one TCP port."""
    return {
        "IpProtocol": "tcp",
        "FromPort": port,
        "ToPort": port,
        "IpRanges": list(ranges),
        "PrefixListIds": [{"PrefixListId": name} for name in prefix_lists],
    }


class Lab03Test(unittest.TestCase):
    def setUp(self):
        self.stubbed = StubbedAws()

    def tearDown(self):
        self.stubbed.check_all_used()

    # Made-up answers for each call

    def answer_groups(self, *groups):
        """Queue the security groups found. Each one is a list of inbound rules."""
        found = [{"GroupId": f"sg-{number}", "IpPermissions": rules} for number, rules in enumerate(groups)]
        self.stubbed.answer("ec2", "describe_security_groups", {"SecurityGroups": found}, {"Filters": [TAG_FILTER]})

    def answer_instances(self, *states):
        """Queue the EC2 instances found. Each one is its state."""
        found = [{"InstanceId": "i-example", "State": {"Name": state}} for state in states]
        filters = {"Filters": [TAG_FILTER, STATE_FILTER]}
        self.stubbed.answer("ec2", "describe_instances", {"Reservations": [{"Instances": found}]}, filters)

    def answer_prefix_list(self):
        name = f"com.amazonaws.{aws.DEFAULT_REGION}.ec2-instance-connect"
        found = {"PrefixLists": [{"PrefixListId": "pl-example", "PrefixListName": name}]}
        filters = {"Filters": [{"Name": "prefix-list-name", "Values": [name]}]}
        self.stubbed.answer("ec2", "describe_managed_prefix_lists", found, filters)

    def answer_events(self, *names):
        """Queue the CloudTrail events found for the EC2 instance. Each one is its name."""
        found = {"Events": [{"EventName": name} for name in names]}
        lookup = {"LookupAttributes": [{"AttributeKey": "ResourceName", "AttributeValue": "i-example"}]}
        self.stubbed.answer("cloudtrail", "lookup_events", found, lookup)

    # http_from_anywhere

    def test_http_passes(self):
        self.answer_groups([rule(80, [ANYWHERE])])
        self.assertTrue(lab03.http_from_anywhere(self.stubbed.aws))

    def test_http_fails_when_open_to_one_range_only(self):
        self.answer_groups([rule(80, [ONE_RANGE])])
        self.assertFalse(lab03.http_from_anywhere(self.stubbed.aws))

    def test_http_fails_without_a_rule_for_port_80(self):
        self.answer_groups([rule(22, [ANYWHERE])])
        self.assertFalse(lab03.http_from_anywhere(self.stubbed.aws))

    def test_http_fails_without_a_tagged_group(self):
        self.answer_groups()
        with self.assertRaises(aws.Problem):
            lab03.http_from_anywhere(self.stubbed.aws)

    def test_http_fails_with_two_tagged_groups(self):
        self.answer_groups([rule(80, [ANYWHERE])], [rule(80, [ANYWHERE])])
        with self.assertRaises(aws.Problem):
            lab03.http_from_anywhere(self.stubbed.aws)

    # connected_through_instance_connect

    def test_connected_passes(self):
        self.answer_instances("stopped")
        self.answer_events("SendSSHPublicKey", "RunInstances")
        self.assertTrue(lab03.connected_through_instance_connect(self.stubbed.aws))

    def test_connected_fails_with_only_another_event(self):
        self.answer_instances("stopped")
        self.answer_events("RunInstances")
        with self.assertRaises(aws.Problem):
            lab03.connected_through_instance_connect(self.stubbed.aws)

    def test_connected_fails_without_any_event(self):
        self.answer_instances("stopped")
        self.answer_events()
        with self.assertRaises(aws.Problem):
            lab03.connected_through_instance_connect(self.stubbed.aws)

    # ssh_only_from_instance_connect

    def test_ssh_passes(self):
        self.answer_groups([rule(22, prefix_lists=["pl-example"])])
        self.answer_prefix_list()
        self.assertTrue(lab03.ssh_only_from_instance_connect(self.stubbed.aws))

    def test_ssh_fails_when_also_open_to_anywhere(self):
        self.answer_groups([rule(22, [ANYWHERE], ["pl-example"])])
        self.answer_prefix_list()
        self.assertFalse(lab03.ssh_only_from_instance_connect(self.stubbed.aws))

    def test_ssh_fails_with_an_all_traffic_rule(self):
        all_traffic = {"IpProtocol": "-1", "IpRanges": [ANYWHERE]}
        self.answer_groups([rule(22, prefix_lists=["pl-example"]), all_traffic])
        self.answer_prefix_list()
        self.assertFalse(lab03.ssh_only_from_instance_connect(self.stubbed.aws))

    def test_ssh_fails_without_an_ssh_rule(self):
        self.answer_groups([rule(80, [ANYWHERE])])
        self.answer_prefix_list()
        self.assertFalse(lab03.ssh_only_from_instance_connect(self.stubbed.aws))

    def test_ssh_fails_with_another_prefix_list(self):
        self.answer_groups([rule(22, prefix_lists=["pl-other"])])
        self.answer_prefix_list()
        self.assertFalse(lab03.ssh_only_from_instance_connect(self.stubbed.aws))

    # left_stopped

    def test_stopped_passes(self):
        self.answer_instances("stopped")
        self.assertTrue(lab03.left_stopped(self.stubbed.aws))

    def test_stopping_passes(self):
        self.answer_instances("stopping")
        self.assertTrue(lab03.left_stopped(self.stubbed.aws))

    def test_running_fails(self):
        self.answer_instances("running")
        self.assertFalse(lab03.left_stopped(self.stubbed.aws))

    def test_stopped_fails_without_a_tagged_instance(self):
        self.answer_instances()
        with self.assertRaises(aws.Problem):
            lab03.left_stopped(self.stubbed.aws)


if __name__ == "__main__":
    unittest.main()
