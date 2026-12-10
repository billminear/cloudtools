"""Tests for labs/lab07.py: a passing and a failing test for every criterion.

Every AWS answer and web page here is made up.
"""

import unittest
from unittest import mock

from helpers import StubbedAws  # first: it sets the import path

import aws
from labs import lab07

BUCKET = "example-bucket"
ADDRESS = "203.0.113.10"


class Lab07Test(unittest.TestCase):
    def setUp(self):
        self.stubbed = StubbedAws()

    def tearDown(self):
        self.stubbed.check_all_used()

    # Made-up answers for each call

    def answer_snapshots(self, count=1):
        """Queue the EBS snapshots found."""
        found = [{"SnapshotId": "snap-example"}] * count
        params = {"OwnerIds": ["self"], "Filters": [aws.tag_filter(lab07.SNAPSHOT_TAG)]}
        self.stubbed.answer("ec2", "describe_snapshots", {"Snapshots": found}, params)

    def answer_volumes(self, count=1):
        """Queue the EBS volumes made from the snapshot."""
        found = [{"VolumeId": "vol-example"}] * count
        filters = {"Filters": [{"Name": "snapshot-id", "Values": ["snap-example"]}]}
        self.stubbed.answer("ec2", "describe_volumes", {"Volumes": found}, filters)

    def answer_images(self, *states):
        """Queue the AMIs found. Each one is its state."""
        found = [{"ImageId": "ami-example", "State": state} for state in states]
        params = {"Owners": ["self"], "Filters": [aws.tag_filter(lab07.TAG)]}
        self.stubbed.answer("ec2", "describe_images", {"Images": found}, params)

    def answer_instance(self, image="ami-example", count=1, **details):
        """Queue the EC2 instances found."""
        instance = {"InstanceId": "i-example", "ImageId": image, **details}
        found = {"Reservations": [{"Instances": [instance] * count}]}
        filters = [
            aws.tag_filter(lab07.TAG),
            {"Name": "instance-state-name", "Values": aws.LIVE_STATES},
        ]
        self.stubbed.answer("ec2", "describe_instances", found, {"Filters": filters})

    def answer_bucket(self):
        """Queue the one tagged S3 bucket."""
        key, value = lab07.BUCKET_TAG
        tags = {"TagSet": [{"Key": key, "Value": value}]}
        self.stubbed.answer("s3", "list_buckets", {"Buckets": [{"Name": BUCKET}]})
        self.stubbed.answer("s3", "get_bucket_tagging", tags, {"Bucket": BUCKET})

    def answer_versions(self, versions=(), delete_markers=()):
        """Queue the versions and delete markers found. Each one is a file's name."""
        found = {}
        if versions:
            found["Versions"] = [{"Key": name, "VersionId": f"example-{n}"} for n, name in enumerate(versions)]
        if delete_markers:
            found["DeleteMarkers"] = [{"Key": name, "VersionId": "example-marker"} for name in delete_markers]
        params = {"Bucket": BUCKET, "Prefix": lab07.PAGE_FILE}
        self.stubbed.answer("s3", "list_object_versions", found, params)

    def answer_versioning(self, **status):
        """Queue the S3 bucket's versioning setting."""
        self.stubbed.answer("s3", "get_bucket_versioning", status, {"Bucket": BUCKET})

    def answer_page(self, **answer):
        """Stand in for a website: return_value is its page, side_effect an error."""
        patch = mock.patch.object(aws, "get_page", **answer)
        self.addCleanup(patch.stop)
        return patch.start()

    # volume_was_restored

    def test_volume_passes(self):
        self.answer_snapshots()
        self.answer_volumes()
        self.assertTrue(lab07.volume_was_restored(self.stubbed.aws))

    def test_volume_passes_with_two_volumes(self):
        self.answer_snapshots()
        self.answer_volumes(count=2)
        self.assertTrue(lab07.volume_was_restored(self.stubbed.aws))

    def test_volume_fails_when_there_is_none(self):
        self.answer_snapshots()
        self.answer_volumes(count=0)
        with self.assertRaises(aws.Problem):
            lab07.volume_was_restored(self.stubbed.aws)

    def test_volume_fails_without_a_tagged_snapshot(self):
        self.answer_snapshots(count=0)
        with self.assertRaises(aws.Problem):
            lab07.volume_was_restored(self.stubbed.aws)

    # server_was_restored

    def test_server_passes(self):
        self.answer_images("available")
        self.answer_instance(PublicIpAddress=ADDRESS)
        get_page = self.answer_page(return_value=f"<h1>{lab07.SERVER_PAGE_TEXT}</h1>")
        self.assertTrue(lab07.server_was_restored(self.stubbed.aws))
        get_page.assert_called_once_with(ADDRESS)

    def test_server_fails_with_another_image(self):
        self.answer_images("available")
        self.answer_instance(image="ami-other", PublicIpAddress=ADDRESS)
        with self.assertRaises(aws.Problem):
            lab07.server_was_restored(self.stubbed.aws)

    def test_server_fails_with_another_page(self):
        self.answer_images("available")
        self.answer_instance(PublicIpAddress=ADDRESS)
        self.answer_page(return_value="<h1>Example</h1>")
        with self.assertRaises(aws.Problem):
            lab07.server_was_restored(self.stubbed.aws)

    def test_server_fails_without_a_public_address(self):
        self.answer_images("available")
        self.answer_instance()
        with self.assertRaises(aws.Problem):
            lab07.server_was_restored(self.stubbed.aws)

    def test_server_fails_without_a_tagged_instance(self):
        self.answer_images("available")
        self.answer_instance(count=0)
        with self.assertRaises(aws.Problem):
            lab07.server_was_restored(self.stubbed.aws)

    def test_server_fails_without_a_tagged_image(self):
        self.answer_images()
        with self.assertRaises(aws.Problem):
            lab07.server_was_restored(self.stubbed.aws)

    # page_was_restored

    def test_page_passes(self):
        self.answer_bucket()
        self.answer_versions([lab07.PAGE_FILE])
        get_page = self.answer_page(return_value=f"<p>{lab07.PAGE_TEXT}</p>")
        self.assertTrue(lab07.page_was_restored(self.stubbed.aws))
        get_page.assert_called_once_with(f"{BUCKET}.s3-website-{aws.DEFAULT_REGION}.amazonaws.com")

    def test_page_passes_beside_a_longer_name(self):
        longer = lab07.PAGE_FILE + ".txt"
        self.answer_bucket()
        self.answer_versions([lab07.PAGE_FILE, longer], [longer])
        self.answer_page(return_value=f"<p>{lab07.PAGE_TEXT}</p>")
        self.assertTrue(lab07.page_was_restored(self.stubbed.aws))

    def test_page_fails_with_two_versions(self):
        self.answer_bucket()
        self.answer_versions([lab07.PAGE_FILE, lab07.PAGE_FILE])
        with self.assertRaises(aws.Problem):
            lab07.page_was_restored(self.stubbed.aws)

    def test_page_fails_with_a_delete_marker(self):
        self.answer_bucket()
        self.answer_versions([lab07.PAGE_FILE], [lab07.PAGE_FILE])
        with self.assertRaises(aws.Problem):
            lab07.page_was_restored(self.stubbed.aws)

    def test_page_fails_with_another_page(self):
        self.answer_bucket()
        self.answer_versions([lab07.PAGE_FILE])
        self.answer_page(return_value="<p>Example</p>")
        with self.assertRaises(aws.Problem):
            lab07.page_was_restored(self.stubbed.aws)

    def test_page_fails_in_an_empty_bucket(self):
        self.answer_bucket()
        self.answer_versions()
        self.answer_page(side_effect=TimeoutError("timed out"))
        with self.assertRaises(aws.Problem):
            lab07.page_was_restored(self.stubbed.aws)

    # image_is_kept

    def test_image_passes(self):
        self.answer_images("available")
        self.assertTrue(lab07.image_is_kept(self.stubbed.aws))

    def test_image_fails_while_pending(self):
        self.answer_images("pending")
        with self.assertRaises(aws.Problem):
            lab07.image_is_kept(self.stubbed.aws)

    def test_image_fails_without_a_tagged_image(self):
        self.answer_images()
        with self.assertRaises(aws.Problem):
            lab07.image_is_kept(self.stubbed.aws)

    def test_image_fails_with_two_tagged_images(self):
        self.answer_images("available", "available")
        with self.assertRaises(aws.Problem):
            lab07.image_is_kept(self.stubbed.aws)

    # versioning_is_on

    def test_versioning_passes(self):
        self.answer_bucket()
        self.answer_versioning(Status="Enabled")
        self.assertTrue(lab07.versioning_is_on(self.stubbed.aws))

    def test_versioning_fails_when_suspended(self):
        self.answer_bucket()
        self.answer_versioning(Status="Suspended")
        with self.assertRaises(aws.Problem):
            lab07.versioning_is_on(self.stubbed.aws)

    def test_versioning_fails_when_never_turned_on(self):
        self.answer_bucket()
        self.answer_versioning()
        with self.assertRaises(aws.Problem):
            lab07.versioning_is_on(self.stubbed.aws)


if __name__ == "__main__":
    unittest.main()
