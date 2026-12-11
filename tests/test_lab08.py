"""Tests for labs/lab08.py: a passing and a failing test for every criterion.

Every AWS answer, event, and web page here is made up.
"""

import json
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from helpers import StubbedAws  # first: it sets the import path

import aws
import messages
from labs import lab08

TAG_FILTER = aws.tag_filter(lab08.TAG)
STATE_FILTER = {"Name": "instance-state-name", "Values": aws.LIVE_STATES}
ANYWHERE = {"CidrIp": "0.0.0.0/0"}
ONE_RANGE = {"CidrIp": "203.0.113.0/24"}  # a range reserved for examples
ADDRESS = "203.0.113.10"  # an address reserved for examples
START = datetime(2030, 1, 1, 12, 0, tzinfo=timezone.utc)

# The events of a finished drill, in order, as event_list takes them
REMOVED = ("RevokeSecurityGroupIngress", 1)
ADDED = ("AuthorizeSecurityGroupIngress", 2)
CONNECTED = ("SendSSHPublicKey", 3)
STOPPED = ("StopInstances", 4)
STARTED = ("StartInstances", 5)
RULE_EVENTS = [REMOVED, ADDED]
DRILL = [CONNECTED, STOPPED, STARTED]


def rule(port, ranges=(), prefix_lists=()):
    """Make an inbound rule that opens one TCP port."""
    return {
        "IpProtocol": "tcp",
        "FromPort": port,
        "ToPort": port,
        "IpRanges": list(ranges),
        "PrefixListIds": [{"PrefixListId": name} for name in prefix_lists],
    }


HTTP_RULE = rule(lab08.HTTP, [ANYWHERE])
SSH_RULE = rule(lab08.SSH, prefix_lists=["pl-example"])


def event_list(events, port=lab08.HTTP):
    """Make CloudTrail events, newest first. Each one is (name, minutes after START)."""
    record = {"requestParameters": {"ipPermissions": {"items": [{"fromPort": port, "toPort": port}]}}}
    made = [
        {"EventName": name, "EventTime": START + timedelta(minutes=minute), "CloudTrailEvent": json.dumps(record)}
        for name, minute in events
    ]
    return sorted(made, key=lambda event: event["EventTime"], reverse=True)


class Lab08Test(unittest.TestCase):
    def setUp(self):
        self.stubbed = StubbedAws()

    def tearDown(self):
        self.stubbed.check_all_used()

    # Made-up answers for each call

    def answer_group(self, *rules):
        """Queue the security group found, with these inbound rules."""
        found = {"SecurityGroups": [{"GroupId": "sg-example", "IpPermissions": list(rules)}]}
        self.stubbed.answer("ec2", "describe_security_groups", found, {"Filters": [TAG_FILTER]})

    def answer_instance(self, address=ADDRESS):
        instance = {"InstanceId": "i-example", "State": {"Name": "running"}}
        if address:
            instance["PublicIpAddress"] = address
        found = {"Reservations": [{"Instances": [instance]}]}
        self.stubbed.answer("ec2", "describe_instances", found, {"Filters": [TAG_FILTER, STATE_FILTER]})

    def answer_prefix_list(self):
        name = f"com.amazonaws.{aws.DEFAULT_REGION}.ec2-instance-connect"
        found = {"PrefixLists": [{"PrefixListId": "pl-example", "PrefixListName": name}]}
        filters = {"Filters": [{"Name": "prefix-list-name", "Values": [name]}]}
        self.stubbed.answer("ec2", "describe_managed_prefix_lists", found, filters)

    def answer_events(self, resource, events, **options):
        """Queue the CloudTrail events found for a resource."""
        lookup = {"LookupAttributes": [{"AttributeKey": "ResourceName", "AttributeValue": resource}]}
        self.stubbed.answer("cloudtrail", "lookup_events", {"Events": event_list(events, **options)}, lookup)

    def answer_drill(self, rule_events, server_events):
        """Queue the events of a drill, in the order a check asks for them."""
        self.answer_instance()
        self.answer_group()
        self.answer_events("sg-example", rule_events)
        self.answer_events("i-example", server_events)

    def answer_page(self, **answer):
        """Stand in for the web server: return_value is its page, side_effect an error."""
        patch = mock.patch.object(aws, "get_page", **answer)
        self.addCleanup(patch.stop)
        return patch.start()

    # http_rule_was_restored

    def check_rule_events(self, events, **options):
        self.answer_group()
        self.answer_events("sg-example", events, **options)
        return lab08.http_rule_was_restored(self.stubbed.aws)

    def test_rule_passes(self):
        self.assertTrue(self.check_rule_events(RULE_EVENTS))

    def test_rule_fails_when_never_removed(self):
        with self.assertRaises(aws.Problem):
            self.check_rule_events([("AuthorizeSecurityGroupIngress", 0)])

    def test_rule_fails_when_not_added_back(self):
        # The rule was added once, before it was removed.
        with self.assertRaises(aws.Problem):
            self.check_rule_events([("AuthorizeSecurityGroupIngress", 0), REMOVED])

    def test_rule_fails_when_another_port_changed(self):
        with self.assertRaises(aws.Problem):
            self.check_rule_events(RULE_EVENTS, port=lab08.SSH)

    # connected_during_drill

    def check_connection(self, server_events):
        self.answer_drill(RULE_EVENTS, server_events)
        return lab08.connected_during_drill(self.stubbed.aws)

    def test_connected_passes(self):
        self.assertTrue(self.check_connection(DRILL))

    def test_connected_fails_when_only_before_the_drill(self):
        with self.assertRaises(aws.Problem):
            self.check_connection([("SendSSHPublicKey", 0), STOPPED, STARTED])

    # server_was_restarted

    def check_restart(self, server_events):
        self.answer_drill(RULE_EVENTS, server_events)
        return lab08.server_was_restarted(self.stubbed.aws)

    def test_restart_passes(self):
        self.assertTrue(self.check_restart(DRILL))

    def test_restart_fails_when_only_before_the_drill(self):
        with self.assertRaises(aws.Problem):
            self.check_restart([("StopInstances", -2), ("StartInstances", -1), CONNECTED])

    def test_restart_fails_when_not_started_again(self):
        with self.assertRaises(aws.Problem):
            self.check_restart([("StartInstances", 0), CONNECTED, STOPPED])

    # page_opens

    def test_page_passes(self):
        self.answer_instance()
        get_page = self.answer_page(return_value=f"<h1>{lab08.PAGE_TEXT}</h1>")
        self.assertTrue(lab08.page_opens(self.stubbed.aws))
        get_page.assert_called_once_with(ADDRESS)

    def test_page_fails_when_it_does_not_load(self):
        self.answer_instance()
        self.answer_page(side_effect=TimeoutError("timed out"))
        with self.assertRaises(aws.Problem):
            lab08.page_opens(self.stubbed.aws)

    def test_page_fails_without_a_public_address(self):
        self.answer_instance(address=None)
        with self.assertRaises(aws.Problem):
            lab08.page_opens(self.stubbed.aws)

    # no_connection_after_restart

    def check_no_connection(self, server_events):
        self.answer_drill(RULE_EVENTS, server_events)
        return lab08.no_connection_after_restart(self.stubbed.aws)

    def test_no_connection_passes(self):
        self.assertTrue(self.check_no_connection(DRILL))

    def test_no_connection_fails_after_the_start(self):
        with self.assertRaises(aws.Problem) as raised:
            self.check_no_connection(DRILL + [("SendSSHPublicKey", 6)])
        self.assertEqual(str(raised.exception), messages.CONNECTED_AFTER_START.format(instance="i-example"))

    def test_no_connection_passes_after_one_more_stop_and_start(self):
        more = [("SendSSHPublicKey", 6), ("StopInstances", 7), ("StartInstances", 8)]
        self.assertTrue(self.check_no_connection(DRILL + more))

    def test_no_connection_fails_without_a_stop_and_start(self):
        with self.assertRaises(aws.Problem):
            self.check_no_connection([("StartInstances", 0)])

    # rules_are_restored

    def check_rules(self, *rules):
        self.answer_group(*rules)
        self.answer_prefix_list()
        return lab08.rules_are_restored(self.stubbed.aws)

    def test_rules_pass(self):
        self.assertTrue(self.check_rules(HTTP_RULE, SSH_RULE))

    def test_rules_fail_without_http(self):
        with self.assertRaises(aws.Problem):
            self.check_rules(SSH_RULE)

    def test_rules_fail_with_another_http_source(self):
        with self.assertRaises(aws.Problem):
            self.check_rules(rule(lab08.HTTP, [ONE_RANGE]), SSH_RULE)

    def test_rules_fail_with_an_extra_rule(self):
        with self.assertRaises(aws.Problem):
            self.check_rules(HTTP_RULE, SSH_RULE, rule(443, [ANYWHERE]))

    def test_rules_fail_with_an_extra_source(self):
        with self.assertRaises(aws.Problem):
            self.check_rules(HTTP_RULE, rule(lab08.SSH, [ANYWHERE], ["pl-example"]))

    def test_rules_fail_with_an_all_traffic_rule(self):
        with self.assertRaises(aws.Problem):
            self.check_rules(HTTP_RULE, SSH_RULE, {"IpProtocol": "-1", "IpRanges": [ANYWHERE]})


if __name__ == "__main__":
    unittest.main()
