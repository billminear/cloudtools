"""Tests for labs/lab05.py: a passing and a failing test for every criterion.

Every AWS answer and web page here is made up.
"""

import json
import unittest
from unittest import mock

from helpers import StubbedAws  # first: it sets the import path

import aws
from labs import lab05

BUCKET = "example-bucket"
PUBLIC_READ = {
    "Effect": "Allow",
    "Principal": "*",
    "Action": "s3:GetObject",
    "Resource": f"arn:aws:s3:::{BUCKET}/*",
}


class Lab05Test(unittest.TestCase):
    def setUp(self):
        self.stubbed = StubbedAws()

    def tearDown(self):
        self.stubbed.check_all_used()

    # Made-up answers for each call

    def answer_bucket(self):
        """Queue the one tagged S3 bucket."""
        key, value = lab05.TAG
        tags = {"TagSet": [{"Key": key, "Value": value}]}
        self.stubbed.answer("s3", "list_buckets", {"Buckets": [{"Name": BUCKET}]})
        self.stubbed.answer("s3", "get_bucket_tagging", tags, {"Bucket": BUCKET})

    def answer_files(self, *names):
        """Queue the files found in the S3 bucket. Each one is its name."""
        found = {"Contents": [{"Key": name} for name in names]} if names else {}
        self.stubbed.answer("s3", "list_objects_v2", found, {"Bucket": BUCKET, "Prefix": lab05.PAGE_FILE})

    def answer_policy(self, *statements):
        """Queue the bucket policy."""
        policy = json.dumps({"Version": "2012-10-17", "Statement": list(statements)})
        self.stubbed.answer("s3", "get_bucket_policy", {"Policy": policy}, {"Bucket": BUCKET})

    def answer_page(self, **answer):
        """Stand in for the website: return_value is its page, side_effect an error."""
        patch = mock.patch.object(aws, "get_page", **answer)
        self.addCleanup(patch.stop)
        return patch.start()

    # page_file_is_in_bucket

    def test_file_passes(self):
        self.answer_bucket()
        self.answer_files(lab05.PAGE_FILE)
        self.assertTrue(lab05.page_file_is_in_bucket(self.stubbed.aws))

    def test_file_fails_in_an_empty_bucket(self):
        self.answer_bucket()
        self.answer_files()
        with self.assertRaises(aws.Problem):
            lab05.page_file_is_in_bucket(self.stubbed.aws)

    def test_file_fails_with_a_longer_name(self):
        self.answer_bucket()
        self.answer_files(lab05.PAGE_FILE + ".txt")
        with self.assertRaises(aws.Problem):
            lab05.page_file_is_in_bucket(self.stubbed.aws)

    def test_file_fails_without_a_tagged_bucket(self):
        self.stubbed.answer("s3", "list_buckets", {"Buckets": []})
        with self.assertRaises(aws.Problem):
            lab05.page_file_is_in_bucket(self.stubbed.aws)

    # page_opens

    def test_page_passes(self):
        self.answer_bucket()
        get_page = self.answer_page(return_value=f"<h1>{lab05.PAGE_TEXT}</h1>")
        self.assertTrue(lab05.page_opens(self.stubbed.aws))
        get_page.assert_called_once_with(f"{BUCKET}.s3-website-{aws.DEFAULT_REGION}.amazonaws.com")

    def test_page_fails_with_another_page(self):
        self.answer_bucket()
        self.answer_page(return_value="<h1>Example</h1>")
        with self.assertRaises(aws.Problem):
            lab05.page_opens(self.stubbed.aws)

    def test_page_fails_when_it_does_not_load(self):
        self.answer_bucket()
        self.answer_page(side_effect=TimeoutError("timed out"))
        with self.assertRaises(aws.Problem):
            lab05.page_opens(self.stubbed.aws)

    # policy_allows_only_public_reads

    def test_policy_passes(self):
        self.answer_bucket()
        self.answer_policy(PUBLIC_READ)
        self.assertTrue(lab05.policy_allows_only_public_reads(self.stubbed.aws))

    def test_policy_passes_when_written_another_way(self):
        same = dict(PUBLIC_READ, Principal={"AWS": "*"}, Action=["s3:GetObject"], Resource=[PUBLIC_READ["Resource"]])
        self.answer_bucket()
        self.answer_policy(same)
        self.assertTrue(lab05.policy_allows_only_public_reads(self.stubbed.aws))

    def test_policy_fails_when_there_is_none(self):
        self.answer_bucket()
        self.stubbed.refuse("s3", "get_bucket_policy", code="NoSuchBucketPolicy")
        with self.assertRaises(aws.Problem):
            lab05.policy_allows_only_public_reads(self.stubbed.aws)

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
            with self.subTest(change=change):
                self.stubbed = StubbedAws()
                self.answer_bucket()
                self.answer_policy(dict(PUBLIC_READ, **change))
                with self.assertRaises(aws.Problem):
                    lab05.policy_allows_only_public_reads(self.stubbed.aws)

    def test_policy_fails_with_a_second_statement(self):
        self.answer_bucket()
        self.answer_policy(PUBLIC_READ, dict(PUBLIC_READ, Action="s3:PutObject"))
        with self.assertRaises(aws.Problem):
            lab05.policy_allows_only_public_reads(self.stubbed.aws)


if __name__ == "__main__":
    unittest.main()
