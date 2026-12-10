"""Lab 5: Hosting a Static Website on Amazon S3 (CLOUD-05).

Each criterion's text matches the CLOUD-05 ticket word for word.
When the ticket changes, this file changes in the same pass.
"""

import messages
from aws import Problem, criterion, public_read

TICKETS = "CLOUD-05"
TAG = ("lab", "05")
PAGE_FILE = "index.html"
PAGE_TEXT = "Public Information"  # the heading of the information page


@criterion("The information page's file, index.html, is in the bucket.")
def page_file_is_in_bucket(aws):
    return aws.holds_file(aws.bucket(tag=TAG), PAGE_FILE)


@criterion("Anyone can open the information page from the bucket's website endpoint with no sign-in.")
def page_opens(aws):
    # cg loads the page without signing in to AWS, as any visitor does.
    host = aws.website_host(aws.bucket(tag=TAG))
    return aws.page_shows(host, PAGE_TEXT)


@criterion("The bucket policy allows only public reads of the bucket's objects.")
def policy_allows_only_public_reads(aws):
    bucket = aws.bucket(tag=TAG)
    every_object = f"arn:aws:s3:::{bucket}/*"
    statements = aws.bucket_policy(bucket)
    if all(public_read(statement, every_object) for statement in statements):
        return True
    raise Problem(messages.NOT_ONLY_PUBLIC_READ.format(bucket=bucket, resource=every_object))
