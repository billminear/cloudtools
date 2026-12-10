"""Lab 4: Adding and Backing Up an EBS Volume (CLOUD-04).

Each criterion's text matches the CLOUD-04 ticket word for word.
When the ticket changes, this file changes in the same pass.
"""

import messages
from aws import Problem, criterion

TICKETS = "CLOUD-04"
TAG = ("lab", "04")  # the test volume and its snapshot
WEB_SERVER_TAG = ("lab", "03")  # the web server comes from Lab 3


@criterion("The test volume was attached to the support portal's web server.")
def volume_is_attached(aws):
    volume = aws.volume(tag=TAG)
    server = aws.instance(tag=WEB_SERVER_TAG)
    for attachment in volume["Attachments"]:
        if attachment["InstanceId"] == server["InstanceId"] and attachment["State"] == "attached":
            return True
    raise Problem(messages.NOT_ATTACHED.format(volume=volume["VolumeId"], instance=server["InstanceId"]))


@criterion("A completed snapshot of the test volume is kept.")
def snapshot_is_kept(aws):
    volume = aws.volume(tag=TAG)["VolumeId"]
    snapshot = aws.snapshot(tag=TAG)
    name = snapshot["SnapshotId"]
    if snapshot["VolumeId"] != volume:
        raise Problem(messages.OTHER_VOLUME.format(snapshot=name, found=snapshot["VolumeId"], wanted=volume))
    if snapshot["State"] != "completed":
        raise Problem(messages.NOT_COMPLETED.format(snapshot=name, state=snapshot["State"]))
    return True
