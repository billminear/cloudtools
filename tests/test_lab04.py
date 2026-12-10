"""Tests for labs/lab04.py: a passing and a failing test for every criterion.

Every AWS answer here is made up.
"""

import unittest

from helpers import StubbedAws  # first: it sets the import path

import aws
from labs import lab04


class Lab04Test(unittest.TestCase):
    def setUp(self):
        self.stubbed = StubbedAws()

    def tearDown(self):
        self.stubbed.check_all_used()

    # Made-up answers for each call

    def answer_volumes(self, *attachments, count=1):
        """Queue the EBS volumes found. Each attachment is an EC2 instance's ID and a state."""
        attached = [{"InstanceId": instance, "State": state} for instance, state in attachments]
        found = [{"VolumeId": "vol-example", "Attachments": attached}] * count
        filters = {"Filters": [aws.tag_filter(lab04.TAG)]}
        self.stubbed.answer("ec2", "describe_volumes", {"Volumes": found}, filters)

    def answer_instance(self):
        """Queue the one EC2 instance."""
        found = {"Reservations": [{"Instances": [{"InstanceId": "i-example"}]}]}
        filters = [
            aws.tag_filter(lab04.WEB_SERVER_TAG),
            {"Name": "instance-state-name", "Values": aws.LIVE_STATES},
        ]
        self.stubbed.answer("ec2", "describe_instances", found, {"Filters": filters})

    def answer_snapshots(self, *states, volume="vol-example"):
        """Queue the EBS snapshots found. Each one is its state."""
        found = [{"SnapshotId": "snap-example", "VolumeId": volume, "State": state} for state in states]
        params = {"OwnerIds": ["self"], "Filters": [aws.tag_filter(lab04.TAG)]}
        self.stubbed.answer("ec2", "describe_snapshots", {"Snapshots": found}, params)

    # volume_is_attached

    def test_attached_passes(self):
        self.answer_volumes(("i-example", "attached"))
        self.answer_instance()
        self.assertTrue(lab04.volume_is_attached(self.stubbed.aws))

    def test_attached_fails_when_not_attached(self):
        self.answer_volumes()
        self.answer_instance()
        with self.assertRaises(aws.Problem):
            lab04.volume_is_attached(self.stubbed.aws)

    def test_attached_fails_while_attaching(self):
        self.answer_volumes(("i-example", "attaching"))
        self.answer_instance()
        with self.assertRaises(aws.Problem):
            lab04.volume_is_attached(self.stubbed.aws)

    def test_attached_fails_on_another_instance(self):
        self.answer_volumes(("i-other", "attached"))
        self.answer_instance()
        with self.assertRaises(aws.Problem):
            lab04.volume_is_attached(self.stubbed.aws)

    def test_attached_fails_without_a_tagged_volume(self):
        self.answer_volumes(count=0)
        with self.assertRaises(aws.Problem):
            lab04.volume_is_attached(self.stubbed.aws)

    def test_attached_fails_with_two_tagged_volumes(self):
        self.answer_volumes(("i-example", "attached"), count=2)
        with self.assertRaises(aws.Problem):
            lab04.volume_is_attached(self.stubbed.aws)

    # snapshot_is_kept

    def test_snapshot_passes(self):
        self.answer_volumes()
        self.answer_snapshots("completed")
        self.assertTrue(lab04.snapshot_is_kept(self.stubbed.aws))

    def test_snapshot_fails_while_pending(self):
        self.answer_volumes()
        self.answer_snapshots("pending")
        with self.assertRaises(aws.Problem):
            lab04.snapshot_is_kept(self.stubbed.aws)

    def test_snapshot_fails_for_another_volume(self):
        self.answer_volumes()
        self.answer_snapshots("completed", volume="vol-other")
        with self.assertRaises(aws.Problem):
            lab04.snapshot_is_kept(self.stubbed.aws)

    def test_snapshot_fails_without_a_tagged_snapshot(self):
        self.answer_volumes()
        self.answer_snapshots()
        with self.assertRaises(aws.Problem):
            lab04.snapshot_is_kept(self.stubbed.aws)

    def test_snapshot_fails_with_two_tagged_snapshots(self):
        self.answer_volumes()
        self.answer_snapshots("completed", "completed")
        with self.assertRaises(aws.Problem):
            lab04.snapshot_is_kept(self.stubbed.aws)


if __name__ == "__main__":
    unittest.main()
