"""Tests for aws.py: the CLI line builder, the call record, and the lookups."""

import unittest

from helpers import IDENTITY, StubbedAws  # first: it sets the import path

import aws
import messages

TAG = ("color", "blue")


class CliLineTest(unittest.TestCase):
    def test_no_parameters(self):
        self.assertEqual(aws.cli_line("sts", "GetCallerIdentity", {}), "aws sts get-caller-identity")

    def test_a_tag_filter(self):
        line = aws.cli_line("ec2", "DescribeSecurityGroups", {"Filters": [aws.tag_filter(TAG)]})
        self.assertEqual(line, "aws ec2 describe-security-groups --filters Name=tag:color,Values=blue")

    def test_two_filters_and_a_list_of_values(self):
        filters = [
            {"Name": "tag:color", "Values": ["blue"]},
            {"Name": "instance-state-name", "Values": ["pending", "running"]},
        ]
        line = aws.cli_line("ec2", "DescribeInstances", {"Filters": filters})
        self.assertEqual(
            line,
            "aws ec2 describe-instances --filters Name=tag:color,Values=blue "
            "Name=instance-state-name,Values=pending,running",
        )

    def test_lookup_attributes(self):
        lookup = [{"AttributeKey": "EventName", "AttributeValue": "ExampleEvent"}]
        line = aws.cli_line("cloudtrail", "LookupEvents", {"LookupAttributes": lookup})
        self.assertEqual(
            line,
            "aws cloudtrail lookup-events --lookup-attributes AttributeKey=EventName,AttributeValue=ExampleEvent",
        )

    def test_list_of_ids_and_a_number(self):
        line = aws.cli_line("ec2", "DescribeInstances", {"InstanceIds": ["i-1", "i-2"], "MaxResults": 5})
        self.assertEqual(line, "aws ec2 describe-instances --instance-ids i-1 i-2 --max-results 5")

    def test_true_and_false_print_as_flags(self):
        line = aws.cli_line("ec2", "DescribeImages", {"IncludeDeprecated": True, "IncludeDisabled": False})
        self.assertEqual(line, "aws ec2 describe-images --include-deprecated --no-include-disabled")

    def test_a_value_with_a_space_is_quoted(self):
        line = aws.cli_line("ec2", "DescribeSecurityGroups", {"GroupNames": ["two words"]})
        self.assertEqual(line, "aws ec2 describe-security-groups --group-names 'two words'")

    def test_s3_prints_as_s3api(self):
        line = aws.cli_line("s3", "GetBucketPolicy", {"Bucket": "example-bucket"})
        self.assertEqual(line, "aws s3api get-bucket-policy --bucket example-bucket")

    def test_region_is_added_when_given(self):
        line = aws.cli_line("sts", "GetCallerIdentity", {}, region="us-west-2")
        self.assertEqual(line, "aws sts get-caller-identity --region us-west-2")

    def test_shorthand_with_a_comma_cannot_print(self):
        with self.assertRaises(aws.CannotPrint):
            aws.cli_line("ec2", "DescribeInstances", {"Filters": [{"Name": "tag:a,b", "Values": ["x"]}]})

    def test_nested_structure_cannot_print(self):
        with self.assertRaises(aws.CannotPrint):
            aws.cli_line("ec2", "DescribeInstances", {"Filters": [{"Name": {"Deep": "x"}}]})


class CallTest(unittest.TestCase):
    def setUp(self):
        self.stubbed = StubbedAws()

    def tearDown(self):
        self.stubbed.check_all_used()

    def test_call_returns_output_without_response_metadata(self):
        self.stubbed.answer("sts", "get_caller_identity", dict(IDENTITY, ResponseMetadata={"RequestId": "x"}))
        output = self.stubbed.aws.call("sts", "GetCallerIdentity")
        self.assertEqual(output, IDENTITY)
        self.assertEqual(self.stubbed.aws.calls[0].cli, "aws sts get-caller-identity")
        self.assertEqual(self.stubbed.aws.calls[0].output, IDENTITY)

    def test_the_same_call_is_sent_once(self):
        self.stubbed.answer("sts", "get_caller_identity", dict(IDENTITY))
        first = self.stubbed.aws.call("sts", "GetCallerIdentity")
        second = self.stubbed.aws.call("sts", "GetCallerIdentity")
        self.assertEqual(first, second)
        self.assertEqual(len(self.stubbed.aws.calls), 1)

    def test_an_aws_error_is_kept_and_raised(self):
        self.stubbed.refuse("ec2", "describe_security_groups")
        with self.assertRaises(aws.AwsError):
            self.stubbed.aws.call("ec2", "DescribeSecurityGroups")
        self.assertIn("UnauthorizedOperation", self.stubbed.aws.calls[0].error)
        # Asking again raises again, without a second call.
        with self.assertRaises(aws.AwsError):
            self.stubbed.aws.call("ec2", "DescribeSecurityGroups")
        self.assertEqual(len(self.stubbed.aws.calls), 1)

    def test_a_hand_written_line_is_used_as_given(self):
        self.stubbed.answer("sts", "get_caller_identity", dict(IDENTITY))
        self.stubbed.aws.call("sts", "GetCallerIdentity", cli="aws sts get-caller-identity --output json")
        self.assertEqual(self.stubbed.aws.calls[0].cli, "aws sts get-caller-identity --output json")

    def test_every_page_is_read(self):
        page_one = {"Events": [{"EventId": "one"}], "NextToken": "more"}
        page_two = {"Events": [{"EventId": "two"}]}
        self.stubbed.answer("cloudtrail", "lookup_events", page_one)
        self.stubbed.answer("cloudtrail", "lookup_events", page_two)
        output = self.stubbed.aws.call("cloudtrail", "LookupEvents")
        self.assertEqual([event["EventId"] for event in output["Events"]], ["one", "two"])


class RegionFlagTest(unittest.TestCase):
    def test_no_flag_when_the_shell_uses_the_same_region(self):
        self.assertIsNone(StubbedAws(region=aws.DEFAULT_REGION).aws.region_flag())

    def test_flag_when_the_shell_uses_another_region(self):
        stubbed = StubbedAws(region="us-west-2")
        stubbed.answer("sts", "get_caller_identity", dict(IDENTITY))
        stubbed.aws.call("sts", "GetCallerIdentity")
        self.assertEqual(stubbed.aws.calls[0].cli, f"aws sts get-caller-identity --region {aws.DEFAULT_REGION}")


class OnlyOneTest(unittest.TestCase):
    def test_one_found(self):
        self.assertEqual(aws.only_one(["it"], TAG, "thing", "things"), "it")

    def test_none_found(self):
        with self.assertRaises(aws.Problem) as caught:
            aws.only_one([], TAG, "thing", "things")
        self.assertEqual(str(caught.exception), messages.NONE_FOUND.format(kind="thing", key="color", value="blue"))

    def test_two_found(self):
        with self.assertRaises(aws.Problem) as caught:
            aws.only_one(["one", "two"], TAG, "thing", "things")
        self.assertEqual(
            str(caught.exception),
            messages.MORE_THAN_ONE.format(count=2, kinds="things", key="color", value="blue"),
        )


class RuleHelperTest(unittest.TestCase):
    def test_a_tcp_range_covers_the_ports_inside_it(self):
        rule = {"IpProtocol": "tcp", "FromPort": 1000, "ToPort": 2000}
        self.assertTrue(aws.covers_port(rule, 1500))
        self.assertFalse(aws.covers_port(rule, 3000))

    def test_all_traffic_covers_every_port(self):
        self.assertTrue(aws.covers_port({"IpProtocol": "-1"}, 1500))

    def test_udp_does_not_cover_a_tcp_port(self):
        self.assertFalse(aws.covers_port({"IpProtocol": "udp", "FromPort": 1500, "ToPort": 1500}, 1500))

    def test_sources_lists_every_kind(self):
        rule = {
            "IpRanges": [{"CidrIp": "0.0.0.0/0"}],
            "Ipv6Ranges": [{"CidrIpv6": "::/0"}],
            "PrefixListIds": [{"PrefixListId": "pl-1"}],
            "UserIdGroupPairs": [{"GroupId": "sg-1"}],
        }
        self.assertEqual(
            aws.sources(rule),
            [("cidr", "0.0.0.0/0"), ("cidr", "::/0"), ("prefix-list", "pl-1"), ("security-group", "sg-1")],
        )


if __name__ == "__main__":
    unittest.main()
