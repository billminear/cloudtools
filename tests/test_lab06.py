"""Tests for labs/lab06.py: a passing and a failing test for every criterion.

Every AWS answer here is made up.
"""

import json
import unittest

from helpers import IDENTITY, StubbedAws  # first: it sets the import path

import aws
from labs import lab06

BUCKET = "example-bucket"
PAGE = f"arn:aws:s3:::{BUCKET}/{lab06.PAGE_FILE}"
POLICY_ARN = f"arn:aws:iam::{IDENTITY['Account']}:policy/{lab06.POLICY_NAME}"
READ = {"Effect": "Allow", "Action": "s3:GetObject", "Resource": PAGE}
PUBLIC_READ = dict(READ, Principal="*")
DENY = {
    "Effect": "Deny",
    "Principal": "*",
    "Action": "s3:DeleteObject",
    "Resource": f"arn:aws:s3:::{BUCKET}/*",
}


def document(statements):
    """A policy as AWS sends it: one string of JSON."""
    return json.dumps({"Version": "2012-10-17", "Statement": list(statements)})


class Lab06Test(unittest.TestCase):
    def setUp(self):
        self.stubbed = StubbedAws()

    def tearDown(self):
        self.stubbed.check_all_used()

    # Made-up answers for each call

    def answer_bucket(self):
        """Queue the one tagged S3 bucket."""
        key, value = lab06.BUCKET_TAG
        tags = {"TagSet": [{"Key": key, "Value": value}]}
        self.stubbed.answer("s3", "list_buckets", {"Buckets": [{"Name": BUCKET}]})
        self.stubbed.answer("s3", "get_bucket_tagging", tags, {"Bucket": BUCKET})

    def answer_customer_policy(self, *statements):
        """Queue the customer managed policy, whose second version is in effect."""
        self.stubbed.answer("sts", "get_caller_identity", dict(IDENTITY))
        policy = {"Policy": {"DefaultVersionId": "v2"}}
        self.stubbed.answer("iam", "get_policy", policy, {"PolicyArn": POLICY_ARN})
        version = {"PolicyVersion": {"Document": document(statements)}}
        self.stubbed.answer("iam", "get_policy_version", version, {"PolicyArn": POLICY_ARN, "VersionId": "v2"})

    def answer_bucket_policy(self, *statements):
        """Queue the bucket policy."""
        self.stubbed.answer("s3", "get_bucket_policy", {"Policy": document(statements)}, {"Bucket": BUCKET})

    # Shared by the failing tests

    def customer_policy_fails(self, *statements):
        self.stubbed = StubbedAws()
        self.answer_bucket()
        self.answer_customer_policy(*statements)
        with self.assertRaises(aws.Problem):
            lab06.policy_reads_only_the_page(self.stubbed.aws)
        self.stubbed.check_all_used()

    def bucket_policy_fails(self, check, *statements):
        self.stubbed = StubbedAws()
        self.answer_bucket()
        self.answer_bucket_policy(*statements)
        with self.assertRaises(aws.Problem):
            check(self.stubbed.aws)
        self.stubbed.check_all_used()

    # policy_reads_only_the_page

    def test_policy_passes(self):
        self.answer_bucket()
        self.answer_customer_policy(READ)
        self.assertTrue(lab06.policy_reads_only_the_page(self.stubbed.aws))

    def test_policy_passes_with_an_extra_deny(self):
        self.answer_bucket()
        self.answer_customer_policy(READ, {"Effect": "Deny", "Action": "s3:DeleteObject", "Resource": "*"})
        self.assertTrue(lab06.policy_reads_only_the_page(self.stubbed.aws))

    def test_policy_fails_when_there_is_none(self):
        self.answer_bucket()
        self.stubbed.answer("sts", "get_caller_identity", dict(IDENTITY))
        self.stubbed.refuse("iam", "get_policy", code="NoSuchEntity")
        with self.assertRaises(aws.Problem):
            lab06.policy_reads_only_the_page(self.stubbed.aws)

    def test_policy_that_cannot_be_read_is_an_error(self):
        self.answer_bucket()
        self.stubbed.answer("sts", "get_caller_identity", dict(IDENTITY))
        self.stubbed.refuse("iam", "get_policy", code="AccessDenied")
        with self.assertRaises(aws.AwsError):
            lab06.policy_reads_only_the_page(self.stubbed.aws)

    def test_policy_fails_when_it_allows_anything_else(self):
        changes = [
            {"Effect": "Deny"},
            {"Action": "s3:*"},
            {"Action": ["s3:GetObject", "s3:PutObject"]},
            {"Resource": f"arn:aws:s3:::{BUCKET}/*"},
            {"Resource": f"arn:aws:s3:::other-bucket/{lab06.PAGE_FILE}"},
            {"Condition": {"IpAddress": {"aws:SourceIp": "203.0.113.0/24"}}},
        ]
        for change in changes:
            with self.subTest(change=change):
                self.customer_policy_fails(dict(READ, **change))

    def test_policy_fails_with_a_second_allow(self):
        self.customer_policy_fails(READ, dict(READ, Action="s3:PutObject"))

    # public_reads_only_the_page

    def test_public_read_passes_beside_a_deny(self):
        self.answer_bucket()
        self.answer_bucket_policy(PUBLIC_READ, DENY)
        self.assertTrue(lab06.public_reads_only_the_page(self.stubbed.aws))

    def test_public_read_passes_without_a_deny(self):
        self.answer_bucket()
        self.answer_bucket_policy(PUBLIC_READ)
        self.assertTrue(lab06.public_reads_only_the_page(self.stubbed.aws))

    def test_public_read_fails_when_it_is_not_only_the_page(self):
        changes = [
            {"Resource": f"arn:aws:s3:::{BUCKET}/*"},
            {"Action": "s3:*"},
            {"Principal": {"AWS": "arn:aws:iam::123456789012:root"}},
        ]
        for change in changes:
            with self.subTest(change=change):
                self.bucket_policy_fails(lab06.public_reads_only_the_page, dict(PUBLIC_READ, **change), DENY)

    def test_public_read_fails_without_an_allow(self):
        self.bucket_policy_fails(lab06.public_reads_only_the_page, DENY)

    def test_public_read_fails_when_a_deny_closes_the_page(self):
        self.bucket_policy_fails(lab06.public_reads_only_the_page, PUBLIC_READ, dict(DENY, Action="s3:*"))

    def test_public_read_fails_without_a_policy(self):
        self.answer_bucket()
        self.stubbed.refuse("s3", "get_bucket_policy", code="NoSuchBucketPolicy")
        with self.assertRaises(aws.Problem):
            lab06.public_reads_only_the_page(self.stubbed.aws)

    # deletes_are_denied

    def test_deny_passes(self):
        self.answer_bucket()
        self.answer_bucket_policy(PUBLIC_READ, DENY)
        self.assertTrue(lab06.deletes_are_denied(self.stubbed.aws))

    def test_deny_passes_when_written_another_way(self):
        changes = [
            {"Principal": {"AWS": "*"}},
            {"Action": ["s3:DeleteObject"]},
            {"Action": "s3:deleteobject"},
            {"Action": "s3:Delete*"},
            {"Resource": ["arn:aws:s3:::other-bucket/*", DENY["Resource"]]},
        ]
        for change in changes:
            with self.subTest(change=change):
                self.stubbed = StubbedAws()
                self.answer_bucket()
                self.answer_bucket_policy(dict(DENY, **change))
                self.assertTrue(lab06.deletes_are_denied(self.stubbed.aws))

    def test_deny_fails_when_it_does_not_block_every_delete(self):
        changes = [
            {"Effect": "Allow"},
            {"Principal": {"AWS": "arn:aws:iam::123456789012:root"}},
            {"Action": "s3:PutObject"},
            {"Resource": PAGE},
            {"Condition": {"IpAddress": {"aws:SourceIp": "203.0.113.0/24"}}},
        ]
        for change in changes:
            with self.subTest(change=change):
                self.bucket_policy_fails(lab06.deletes_are_denied, dict(DENY, **change))

    def test_deny_fails_when_it_names_no_action(self):
        deny = {key: value for key, value in DENY.items() if key != "Action"}
        self.bucket_policy_fails(lab06.deletes_are_denied, dict(deny, NotAction="s3:GetObject"))

    def test_deny_fails_when_there_is_none(self):
        self.bucket_policy_fails(lab06.deletes_are_denied, PUBLIC_READ)


if __name__ == "__main__":
    unittest.main()
