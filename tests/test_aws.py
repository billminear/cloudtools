"""Tests for aws.py: the CLI line builder, the call record, and the lookups."""

import http.server
import threading
import unittest
from unittest import mock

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


class ExampleSite(http.server.BaseHTTPRequestHandler):
    """A small web server on this computer. It answers with its status and page."""

    status = 200
    page = "<h1>Example</h1>"

    def do_GET(self):
        self.send_response(self.status)
        self.end_headers()
        self.wfile.write(self.page.encode("utf-8"))

    def log_message(self, *args):
        pass  # keep the test output quiet


class PageTest(unittest.TestCase):
    def setUp(self):
        self.aws = StubbedAws().aws

    def start_site(self, status=200):
        """Start the web server on any free port. Returns its host and port."""
        handler = type("Handler", (ExampleSite,), {"status": status})
        site = http.server.HTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=site.serve_forever, daemon=True).start()
        self.addCleanup(site.server_close)
        self.addCleanup(site.shutdown)
        return f"127.0.0.1:{site.server_port}"

    def test_a_page_with_the_text(self):
        host = self.start_site()
        self.assertTrue(self.aws.page_shows(host, "Example"))
        self.assertEqual(self.aws.calls[0].cli, f"curl http://{host}/")
        self.assertEqual(self.aws.calls[0].output, ExampleSite.page)

    def test_a_page_without_the_text(self):
        host = self.start_site()
        with self.assertRaises(aws.Problem) as caught:
            self.aws.page_shows(host, "Other")
        self.assertEqual(
            str(caught.exception),
            messages.PAGE_TEXT_MISSING.format(url=f"http://{host}/", text="Other"),
        )

    def test_an_error_page_does_not_count(self):
        host = self.start_site(status=404)
        with self.assertRaises(aws.Problem) as caught:
            self.aws.page_shows(host, "Example")
        self.assertEqual(str(caught.exception), messages.PAGE_DID_NOT_LOAD.format(url=f"http://{host}/"))
        self.assertEqual(self.aws.calls[0].error, "HTTP 404 Not Found")

    def test_no_answer_is_kept_for_the_report(self):
        with mock.patch.object(aws, "get_page", side_effect=TimeoutError("timed out")):
            with self.assertRaises(aws.Problem):
                self.aws.page_shows("203.0.113.10", "Example")
        self.assertEqual(self.aws.calls[0].error, "timed out")

    def test_the_same_page_is_loaded_once(self):
        with mock.patch.object(aws, "get_page", return_value="Example") as get_page:
            self.aws.page_shows("203.0.113.10", "Example")
            self.aws.page_shows("203.0.113.10", "Example")
        get_page.assert_called_once()
        self.assertEqual(len(self.aws.calls), 1)


class PublicAddressTest(unittest.TestCase):
    def test_an_address(self):
        instance = {"InstanceId": "i-example", "PublicIpAddress": "203.0.113.10"}
        self.assertEqual(StubbedAws().aws.public_address(instance), "203.0.113.10")

    def test_no_address(self):
        with self.assertRaises(aws.Problem) as caught:
            StubbedAws().aws.public_address({"InstanceId": "i-example"})
        self.assertEqual(str(caught.exception), messages.NO_PUBLIC_ADDRESS.format(instance="i-example"))


class BucketTest(unittest.TestCase):
    def setUp(self):
        self.stubbed = StubbedAws()

    def tearDown(self):
        self.stubbed.check_all_used()

    def answer_buckets(self, *names):
        self.stubbed.answer("s3", "list_buckets", {"Buckets": [{"Name": name} for name in names]})

    def answer_tags(self, bucket, tag):
        key, value = tag
        tags = {"TagSet": [{"Key": key, "Value": value}]}
        self.stubbed.answer("s3", "get_bucket_tagging", tags, {"Bucket": bucket})

    def test_the_tagged_bucket_is_found_among_others(self):
        self.answer_buckets("example-one", "example-two", "example-three")
        self.answer_tags("example-one", ("color", "red"))
        self.answer_tags("example-two", TAG)
        self.stubbed.refuse("s3", "get_bucket_tagging", code="NoSuchTagSet")
        self.assertEqual(self.stubbed.aws.bucket(TAG), "example-two")

    def test_no_tagged_bucket(self):
        self.answer_buckets()
        with self.assertRaises(aws.Problem):
            self.stubbed.aws.bucket(TAG)

    def test_two_tagged_buckets(self):
        self.answer_buckets("example-one", "example-two")
        self.answer_tags("example-one", TAG)
        self.answer_tags("example-two", TAG)
        with self.assertRaises(aws.Problem):
            self.stubbed.aws.bucket(TAG)

    def test_tags_that_cannot_be_read_are_an_error(self):
        self.answer_buckets("example-one")
        self.stubbed.refuse("s3", "get_bucket_tagging", code="AccessDenied")
        with self.assertRaises(aws.AwsError):
            self.stubbed.aws.bucket(TAG)

    def test_a_policy_that_cannot_be_read_is_an_error(self):
        self.stubbed.refuse("s3", "get_bucket_policy", code="AccessDenied")
        with self.assertRaises(aws.AwsError):
            self.stubbed.aws.bucket_policy("example-bucket")

    def test_a_policy_with_one_statement_outside_a_list(self):
        policy = {"Policy": '{"Statement": {"Effect": "Allow"}}'}
        self.stubbed.answer("s3", "get_bucket_policy", policy, {"Bucket": "example-bucket"})
        self.assertEqual(self.stubbed.aws.bucket_policy("example-bucket"), [{"Effect": "Allow"}])

    def test_the_command_for_a_list_of_files(self):
        line = aws.cli_line("s3", "ListObjectsV2", {"Bucket": "example-bucket", "Prefix": "page.html"})
        self.assertEqual(line, "aws s3api list-objects-v2 --bucket example-bucket --prefix page.html")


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

    def test_a_port_is_found_anywhere_in_an_event_record(self):
        for part in ["requestParameters", "responseElements"]:
            record = {part: {"rules": {"items": [{"fromPort": 80, "toPort": 80}]}}}
            self.assertTrue(aws.shows_port(record, 80))
            self.assertFalse(aws.shows_port(record, 22))

    def test_an_event_record_without_a_port(self):
        self.assertFalse(aws.shows_port({"requestParameters": None, "responseElements": {"items": []}}, 80))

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
