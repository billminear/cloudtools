"""Tests the two midterm check files share.

midterm.py and practice.py hold the same eight criteria with different names,
so test_midterm.py and test_practice.py each run every test here against
their own check file. A test never writes a tag, a name, or a page's text.
It reads them from the check file.

Every AWS answer and web page here is made up.
"""

import json
from unittest import mock

from helpers import StubbedAws  # first: it sets the import path

import aws
import cg
import messages
from labs import exam_build

ADDRESS = "203.0.113.10"  # an address reserved for examples
ANYWHERE = {"CidrIp": "0.0.0.0/0"}
ONE_RANGE = {"CidrIp": "203.0.113.0/24"}  # a range reserved for examples
STATE_FILTER = {"Name": "instance-state-name", "Values": aws.LIVE_STATES}
CRITERIA = [
    "server_is_running",
    "http_from_anywhere",
    "web_page_opens",
    "ssh_only_from_instance_connect",
    "connected_through_instance_connect",
    "file_is_in_bucket",
    "website_page_opens",
    "policy_allows_only_public_reads",
]


def rule(port, ranges=(), prefix_lists=()):
    """Make an inbound rule that opens one TCP port."""
    return {
        "IpProtocol": "tcp",
        "FromPort": port,
        "ToPort": port,
        "IpRanges": list(ranges),
        "PrefixListIds": [{"PrefixListId": name} for name in prefix_lists],
    }


class ExamTests:
    """The shared tests. A subclass also inherits unittest.TestCase and sets exam to a check file."""

    exam = None

    def setUp(self):
        self.stubbed = StubbedAws()
        key, value = self.exam.TAG
        self.tag = {"Key": key, "Value": value}
        self.wrong_tag = {"Key": key, "Value": "example"}
        self.bucket = f"{self.exam.BUCKET_START}example"
        self.public_read = {
            "Effect": "Allow",
            "Principal": "*",
            "Action": "s3:GetObject",
            "Resource": f"arn:aws:s3:::{self.bucket}/*",
        }

    def tearDown(self):
        self.stubbed.check_all_used()

    # Made-up resources

    def named(self, name, *tags):
        """Make a resource's tags: its name, then any others."""
        return [{"Key": "Name", "Value": name}, *tags]

    def server(self, instance_id="i-web", state="running", address=ADDRESS, tags=None):
        """Make an EC2 instance. Unless tags are given, it has the sheet's name and the tag."""
        tags = self.named(self.exam.WEB_SERVER, self.tag) if tags is None else tags
        found = {"InstanceId": instance_id, "State": {"Name": state}, "Tags": tags}
        if address:
            found["PublicIpAddress"] = address
        return found

    def group(self, group_id="sg-web", name=None, rules=()):
        """Make a security group. Unless a name is given, it has the sheet's name."""
        name = name or self.exam.SECURITY_GROUP
        return {"GroupId": group_id, "GroupName": name, "IpPermissions": list(rules)}

    # Made-up answers for each call

    def answer_servers(self, *servers):
        """Queue every EC2 instance in the account. With none given, the right one."""
        servers = servers or (self.server(),)
        found = {"Reservations": [{"Instances": [server]} for server in servers]}
        self.stubbed.answer("ec2", "describe_instances", found, {"Filters": [STATE_FILTER]})

    def answer_groups(self, *groups, by_name=False):
        """Queue the security groups found, by the tag or, with by_name, by the sheet's name."""
        if by_name:
            wanted = {"Name": "group-name", "Values": [self.exam.SECURITY_GROUP]}
        else:
            wanted = aws.tag_filter(self.exam.TAG)
        self.stubbed.answer("ec2", "describe_security_groups", {"SecurityGroups": list(groups)}, {"Filters": [wanted]})

    def answer_prefix_list(self):
        name = f"com.amazonaws.{aws.DEFAULT_REGION}.ec2-instance-connect"
        found = {"PrefixLists": [{"PrefixListId": "pl-example", "PrefixListName": name}]}
        filters = {"Filters": [{"Name": "prefix-list-name", "Values": [name]}]}
        self.stubbed.answer("ec2", "describe_managed_prefix_lists", found, filters)

    def answer_events(self, *names):
        """Queue the CloudTrail events found for the web server. Each one is its name."""
        found = {"Events": [{"EventName": name} for name in names]}
        lookup = {"LookupAttributes": [{"AttributeKey": "ResourceName", "AttributeValue": "i-web"}]}
        self.stubbed.answer("cloudtrail", "lookup_events", found, lookup)

    def answer_buckets(self, *names):
        """Queue every S3 bucket in the account."""
        self.stubbed.answer("s3", "list_buckets", {"Buckets": [{"Name": name} for name in names]})

    def answer_bucket_tags(self, bucket, *tags):
        self.stubbed.answer("s3", "get_bucket_tagging", {"TagSet": list(tags)}, {"Bucket": bucket})

    def answer_the_bucket(self):
        """Queue the right bucket. Its name starts as the sheet's does, so cg reads no tags."""
        self.answer_buckets(self.bucket)

    def answer_files(self, *names):
        """Queue the files found in the S3 bucket. Each one is its name."""
        found = {"Contents": [{"Key": name} for name in names]} if names else {}
        self.stubbed.answer("s3", "list_objects_v2", found, {"Bucket": self.bucket, "Prefix": self.exam.WEBSITE_FILE})

    def answer_policy(self, *statements):
        """Queue the bucket policy."""
        policy = json.dumps({"Version": "2012-10-17", "Statement": list(statements)})
        self.stubbed.answer("s3", "get_bucket_policy", {"Policy": policy}, {"Bucket": self.bucket})

    def answer_page(self, **answer):
        """Stand in for the web page: return_value is its text, side_effect an error."""
        patch = mock.patch.object(aws, "get_page", **answer)
        self.addCleanup(patch.stop)
        return patch.start()

    # Shared by the tests

    def fresh(self, case):
        """Start one of several cases in a test, with a fresh Stubber."""
        self.stubbed.check_all_used()
        self.stubbed = StubbedAws()
        return self.subTest(case=case)

    def assert_problem(self, criterion, message, **details):
        """Run a check that must fail with exactly this note."""
        with self.assertRaises(aws.Problem) as raised:
            criterion(self.stubbed.aws)
        self.assertEqual(str(raised.exception), message.format(**details))

    def remark(self, kind, resource, name):
        return messages.OTHER_NAME.format(kind=kind, resource=resource, name=name)

    # The check file

    def test_the_criteria_are_the_eight_in_order(self):
        found = [check.__name__ for check in cg.criteria(self.exam)]
        self.assertEqual(found, CRITERIA)

    def test_the_criteria_name_the_pages_and_the_file(self):
        found = {check.__name__: check.criterion for check in cg.criteria(self.exam)}
        self.assertIn(self.exam.PAGE_TEXT, found["web_page_opens"])
        self.assertIn(self.exam.WEBSITE_FILE, found["file_is_in_bucket"])
        self.assertIn(self.exam.WEBSITE_TEXT, found["file_is_in_bucket"])
        self.assertIn(self.exam.WEBSITE_TEXT, found["website_page_opens"])

    def test_the_shared_module_holds_no_criteria(self):
        self.assertEqual(cg.criteria(exam_build), [])

    # server_is_running

    def test_running_passes(self):
        self.answer_servers()
        self.assertTrue(self.exam.server_is_running(self.stubbed.aws))

    def test_running_fails_when_stopped(self):
        self.answer_servers(self.server(state="stopped"))
        self.assertFalse(self.exam.server_is_running(self.stubbed.aws))

    # http_from_anywhere

    def test_http_passes(self):
        self.answer_groups(self.group(rules=[rule(80, [ANYWHERE])]))
        self.assertTrue(self.exam.http_from_anywhere(self.stubbed.aws))

    def test_http_fails_when_open_to_one_range_only(self):
        self.answer_groups(self.group(rules=[rule(80, [ONE_RANGE])]))
        self.assertFalse(self.exam.http_from_anywhere(self.stubbed.aws))

    def test_http_fails_without_a_rule_for_port_80(self):
        self.answer_groups(self.group(rules=[rule(22, [ANYWHERE])]))
        self.assertFalse(self.exam.http_from_anywhere(self.stubbed.aws))

    # web_page_opens

    def test_web_page_passes(self):
        self.answer_servers()
        get_page = self.answer_page(return_value=f"<h1>{self.exam.PAGE_TEXT}</h1>")
        self.assertTrue(self.exam.web_page_opens(self.stubbed.aws))
        get_page.assert_called_once_with(ADDRESS)

    def test_web_page_fails_with_another_page(self):
        self.answer_servers()
        self.answer_page(return_value="<h1>Example</h1>")
        with self.assertRaises(aws.Problem):
            self.exam.web_page_opens(self.stubbed.aws)

    def test_web_page_fails_when_it_does_not_load(self):
        self.answer_servers()
        self.answer_page(side_effect=TimeoutError("timed out"))
        with self.assertRaises(aws.Problem):
            self.exam.web_page_opens(self.stubbed.aws)

    def test_web_page_fails_without_a_public_address(self):
        self.answer_servers(self.server(state="stopped", address=None))
        get_page = self.answer_page(return_value=self.exam.PAGE_TEXT)
        with self.assertRaises(aws.Problem):
            self.exam.web_page_opens(self.stubbed.aws)
        get_page.assert_not_called()

    # ssh_only_from_instance_connect

    def test_ssh_passes(self):
        self.answer_groups(self.group(rules=[rule(22, prefix_lists=["pl-example"])]))
        self.answer_prefix_list()
        self.assertTrue(self.exam.ssh_only_from_instance_connect(self.stubbed.aws))

    def test_ssh_fails_when_also_open_to_anywhere(self):
        self.answer_groups(self.group(rules=[rule(22, [ANYWHERE], ["pl-example"])]))
        self.answer_prefix_list()
        self.assertFalse(self.exam.ssh_only_from_instance_connect(self.stubbed.aws))

    def test_ssh_fails_without_an_ssh_rule(self):
        self.answer_groups(self.group(rules=[rule(80, [ANYWHERE])]))
        self.answer_prefix_list()
        self.assertFalse(self.exam.ssh_only_from_instance_connect(self.stubbed.aws))

    def test_ssh_fails_with_another_prefix_list(self):
        self.answer_groups(self.group(rules=[rule(22, prefix_lists=["pl-other"])]))
        self.answer_prefix_list()
        self.assertFalse(self.exam.ssh_only_from_instance_connect(self.stubbed.aws))

    # connected_through_instance_connect

    def test_connected_passes(self):
        self.answer_servers()
        self.answer_events("SendSSHPublicKey", "RunInstances")
        self.assertTrue(self.exam.connected_through_instance_connect(self.stubbed.aws))

    def test_connected_fails_with_only_another_event(self):
        self.answer_servers()
        self.answer_events("RunInstances")
        with self.assertRaises(aws.Problem):
            self.exam.connected_through_instance_connect(self.stubbed.aws)

    # file_is_in_bucket

    def test_file_passes(self):
        self.answer_the_bucket()
        self.answer_files(self.exam.WEBSITE_FILE)
        self.assertTrue(self.exam.file_is_in_bucket(self.stubbed.aws))

    def test_file_fails_in_an_empty_bucket(self):
        self.answer_the_bucket()
        self.answer_files()
        with self.assertRaises(aws.Problem):
            self.exam.file_is_in_bucket(self.stubbed.aws)

    def test_file_fails_with_a_longer_name(self):
        self.answer_the_bucket()
        self.answer_files(self.exam.WEBSITE_FILE + ".txt")
        with self.assertRaises(aws.Problem):
            self.exam.file_is_in_bucket(self.stubbed.aws)

    # website_page_opens

    def test_website_page_passes(self):
        self.answer_the_bucket()
        get_page = self.answer_page(return_value=f"<h1>{self.exam.WEBSITE_TEXT}</h1>")
        self.assertTrue(self.exam.website_page_opens(self.stubbed.aws))
        get_page.assert_called_once_with(f"{self.bucket}.s3-website-{aws.DEFAULT_REGION}.amazonaws.com")

    def test_website_page_fails_with_another_page(self):
        self.answer_the_bucket()
        self.answer_page(return_value="<h1>Example</h1>")
        with self.assertRaises(aws.Problem):
            self.exam.website_page_opens(self.stubbed.aws)

    def test_website_page_fails_when_it_does_not_load(self):
        self.answer_the_bucket()
        self.answer_page(side_effect=TimeoutError("timed out"))
        with self.assertRaises(aws.Problem):
            self.exam.website_page_opens(self.stubbed.aws)

    # policy_allows_only_public_reads

    def test_policy_passes(self):
        self.answer_the_bucket()
        self.answer_policy(self.public_read)
        self.assertTrue(self.exam.policy_allows_only_public_reads(self.stubbed.aws))

    def test_policy_fails_when_there_is_none(self):
        self.answer_the_bucket()
        self.stubbed.refuse("s3", "get_bucket_policy", code="NoSuchBucketPolicy")
        with self.assertRaises(aws.Problem):
            self.exam.policy_allows_only_public_reads(self.stubbed.aws)

    def test_policy_fails_when_it_is_not_only_public_read(self):
        changes = [
            {"Effect": "Deny"},
            {"Principal": {"AWS": "arn:aws:iam::123456789012:root"}},
            {"Action": "s3:*"},
            {"Action": ["s3:GetObject", "s3:PutObject"]},
            {"Resource": "arn:aws:s3:::other-bucket/*"},
            {"Condition": {"IpAddress": {"aws:SourceIp": "203.0.113.0/24"}}},
        ]
        for change in changes:
            with self.fresh(change):
                self.answer_the_bucket()
                self.answer_policy(dict(self.public_read, **change))
                with self.assertRaises(aws.Problem):
                    self.exam.policy_allows_only_public_reads(self.stubbed.aws)

    def test_policy_fails_with_a_second_statement(self):
        self.answer_the_bucket()
        self.answer_policy(self.public_read, dict(self.public_read, Action="s3:PutObject"))
        with self.assertRaises(aws.Problem):
            self.exam.policy_allows_only_public_reads(self.stubbed.aws)

    # Finding the web server

    def found_server(self):
        return self.exam.BUILD.find_server(self.stubbed.aws)["InstanceId"]

    def test_server_is_found_by_the_tag(self):
        self.answer_servers(self.server(), self.server("i-other", tags=self.named("example")))
        self.assertEqual(self.found_server(), "i-web")
        self.assertEqual(self.stubbed.aws.remarks, [])

    def test_server_is_found_by_the_name_without_the_tag(self):
        self.answer_servers(self.server(tags=self.named(self.exam.WEB_SERVER)))
        self.assertEqual(self.found_server(), "i-web")
        self.assertEqual(self.stubbed.aws.remarks, [])

    def test_server_with_the_wrong_tag_is_found_by_the_name(self):
        self.answer_servers(self.server(tags=self.named(self.exam.WEB_SERVER, self.wrong_tag)))
        self.assertEqual(self.found_server(), "i-web")
        self.assertEqual(self.stubbed.aws.remarks, [])

    def test_server_with_the_wrong_name_is_found_by_the_tag_with_a_remark(self):
        self.answer_servers(self.server(tags=self.named("example", self.tag)))
        self.assertEqual(self.found_server(), "i-web")
        remark = self.remark(messages.EC2_INSTANCE, "i-web", self.exam.WEB_SERVER)
        self.assertEqual(self.stubbed.aws.remarks, [remark])

    def test_the_tag_comes_before_the_name(self):
        by_name = self.server("i-named", tags=self.named(self.exam.WEB_SERVER))
        by_tag = self.server("i-tagged", tags=self.named("example", self.tag))
        self.answer_servers(by_name, by_tag)
        self.assertEqual(self.found_server(), "i-tagged")

    def test_server_remark_is_added_once(self):
        self.answer_servers(self.server(tags=self.named("example", self.tag)))
        self.answer_page(return_value=self.exam.PAGE_TEXT)
        self.exam.server_is_running(self.stubbed.aws)
        self.exam.web_page_opens(self.stubbed.aws)
        self.assertEqual(len(self.stubbed.aws.remarks), 1)

    def test_two_servers_with_the_tag_are_not_found(self):
        self.answer_servers(self.server("i-one"), self.server("i-two"))
        key, value = self.exam.TAG
        self.assert_problem(
            self.exam.server_is_running, messages.MORE_THAN_ONE,
            count=2, kinds=messages.EC2_INSTANCES, key=key, value=value)

    def test_two_servers_with_the_name_are_not_found(self):
        two = self.named(self.exam.WEB_SERVER)
        self.answer_servers(self.server("i-one", tags=two), self.server("i-two", tags=two))
        self.assert_problem(self.exam.server_is_running, messages.MORE_SERVERS, count=2, name=self.exam.WEB_SERVER)

    def test_no_server_is_not_found(self):
        self.answer_servers(self.server(tags=self.named("example", self.wrong_tag)))
        key, value = self.exam.TAG
        self.assert_problem(
            self.exam.server_is_running, messages.NONE_FOUND_OR_NAMED,
            kind=messages.EC2_INSTANCE, key=key, value=value, name=self.exam.WEB_SERVER)

    # Finding the security group

    def found_group(self):
        return self.exam.BUILD.find_group(self.stubbed.aws)["GroupId"]

    def test_group_is_found_by_the_tag(self):
        self.answer_groups(self.group())
        self.assertEqual(self.found_group(), "sg-web")
        self.assertEqual(self.stubbed.aws.remarks, [])

    def test_group_is_found_by_the_name_without_the_tag(self):
        self.answer_groups()
        self.answer_groups(self.group(), by_name=True)
        self.assertEqual(self.found_group(), "sg-web")
        self.assertEqual(self.stubbed.aws.remarks, [])

    def test_group_with_the_wrong_name_is_found_by_the_tag_with_a_remark(self):
        self.answer_groups(self.group(name="example"))
        self.assertEqual(self.found_group(), "sg-web")
        remark = self.remark(messages.SECURITY_GROUP, "sg-web", self.exam.SECURITY_GROUP)
        self.assertEqual(self.stubbed.aws.remarks, [remark])

    def test_group_remark_is_added_once(self):
        self.answer_groups(self.group(name="example", rules=[rule(22, prefix_lists=["pl-example"])]))
        self.answer_prefix_list()
        self.exam.http_from_anywhere(self.stubbed.aws)
        self.exam.ssh_only_from_instance_connect(self.stubbed.aws)
        self.assertEqual(len(self.stubbed.aws.remarks), 1)

    def test_two_groups_with_the_tag_are_not_found(self):
        self.answer_groups(self.group("sg-one"), self.group("sg-two"))
        key, value = self.exam.TAG
        self.assert_problem(
            self.exam.http_from_anywhere, messages.MORE_THAN_ONE,
            count=2, kinds=messages.SECURITY_GROUPS, key=key, value=value)

    def test_no_group_is_not_found(self):
        self.answer_groups()
        self.answer_groups(by_name=True)
        key, value = self.exam.TAG
        self.assert_problem(
            self.exam.http_from_anywhere, messages.NONE_FOUND_OR_NAMED,
            kind=messages.SECURITY_GROUP, key=key, value=value, name=self.exam.SECURITY_GROUP)

    # Finding the bucket

    def found_bucket(self):
        return self.exam.BUILD.find_bucket(self.stubbed.aws)

    def test_bucket_is_found_by_the_name(self):
        self.answer_the_bucket()
        self.assertEqual(self.found_bucket(), self.bucket)
        self.assertEqual(self.stubbed.aws.remarks, [])

    def test_bucket_with_the_wrong_name_is_found_by_the_tag_with_a_remark(self):
        self.answer_buckets("example-bucket")
        self.answer_bucket_tags("example-bucket", self.tag)
        self.assertEqual(self.found_bucket(), "example-bucket")
        remark = self.remark(messages.S3_BUCKET, "example-bucket", self.exam.BUCKET_NAME)
        self.assertEqual(self.stubbed.aws.remarks, [remark])

    def test_bucket_remark_is_added_once(self):
        self.answer_buckets("example-bucket")
        self.answer_bucket_tags("example-bucket", self.tag)
        self.answer_page(return_value=self.exam.WEBSITE_TEXT)
        self.stubbed.answer(
            "s3", "list_objects_v2", {"Contents": [{"Key": self.exam.WEBSITE_FILE}]},
            {"Bucket": "example-bucket", "Prefix": self.exam.WEBSITE_FILE})
        self.exam.file_is_in_bucket(self.stubbed.aws)
        self.exam.website_page_opens(self.stubbed.aws)
        self.assertEqual(len(self.stubbed.aws.remarks), 1)

    def test_two_buckets_are_not_found(self):
        self.answer_buckets(self.bucket, "example-bucket")
        self.answer_bucket_tags("example-bucket", self.tag)
        key, value = self.exam.TAG
        self.assert_problem(
            self.exam.file_is_in_bucket, messages.MORE_BUCKETS,
            count=2, start=self.exam.BUCKET_START, key=key, value=value)

    def test_no_bucket_is_not_found(self):
        self.answer_buckets("example-bucket")
        self.answer_bucket_tags("example-bucket", self.wrong_tag)
        key, value = self.exam.TAG
        self.assert_problem(
            self.exam.file_is_in_bucket, messages.NO_BUCKET, start=self.exam.BUCKET_START, key=key, value=value)
