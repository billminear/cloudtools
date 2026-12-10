"""Lab 7: Backing Up and Restoring EC2 and S3 Data (CLOUD-07).

Each criterion's text matches the CLOUD-07 ticket word for word.
When the ticket changes, this file changes in the same pass.
"""

import messages
from aws import Problem, criterion

TICKETS = "CLOUD-07"
TAG = ("lab", "07")  # the image and the server launched from it
SNAPSHOT_TAG = ("lab", "04")  # the snapshot comes from Lab 4
BUCKET_TAG = ("lab", "05")  # the bucket comes from Lab 5
SERVER_PAGE_TEXT = "Support Portal"  # the heading of the support portal page
PAGE_FILE = "index.html"
PAGE_TEXT = "Page version 1"  # the footer of the original information page


@criterion("A volume was created from the CLOUD-04 snapshot.")
def volume_was_restored(aws):
    # The new EC2 instance's root volume has the lab tag too, so the tag
    # would find two volumes. The snapshot's ID finds the right one.
    snapshot = aws.snapshot(tag=SNAPSHOT_TAG)["SnapshotId"]
    if aws.volumes_from(snapshot):
        return True
    raise Problem(messages.NO_VOLUME_FROM.format(snapshot=snapshot))


@criterion("A server launched from the new image serves the support portal page.")
def server_was_restored(aws):
    image = aws.image(tag=TAG)["ImageId"]
    server = aws.instance(tag=TAG)
    if server["ImageId"] != image:
        raise Problem(messages.OTHER_IMAGE.format(instance=server["InstanceId"], found=server["ImageId"], wanted=image))
    return aws.page_shows(aws.public_address(server), SERVER_PAGE_TEXT)


@criterion("The original information page loads and is the only version left.")
def page_was_restored(aws):
    bucket = aws.bucket(tag=BUCKET_TAG)
    versions, delete_markers = aws.file_versions(bucket, PAGE_FILE)
    if len(versions) > 1 or delete_markers:
        raise Problem(messages.NOT_ONE_VERSION.format(
            bucket=bucket, file=PAGE_FILE, versions=len(versions), markers=len(delete_markers)))
    return aws.page_shows(aws.website_host(bucket), PAGE_TEXT)


@criterion("The image of the support portal's web server is kept.")
def image_is_kept(aws):
    image = aws.image(tag=TAG)
    if image["State"] != "available":
        raise Problem(messages.NOT_AVAILABLE.format(image=image["ImageId"], state=image["State"]))
    return True


@criterion("Versioning stays on for the information page's bucket.")
def versioning_is_on(aws):
    bucket = aws.bucket(tag=BUCKET_TAG)
    if aws.versioning_is_on(bucket):
        return True
    raise Problem(messages.VERSIONING_OFF.format(bucket=bucket))
