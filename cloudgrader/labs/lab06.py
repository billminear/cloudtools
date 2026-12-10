"""Lab 6: Writing a Least-Privilege IAM Policy (CLOUD-06).

Each criterion's text matches the CLOUD-06 ticket word for word.
When the ticket changes, this file changes in the same pass.
"""

import messages
from aws import Problem, allow_statements, criterion, denied_to_anyone, only_reads, public_read

TICKETS = "CLOUD-06"
BUCKET_TAG = ("lab", "05")  # the bucket comes from Lab 5
POLICY_NAME = "read-page"  # an IAM policy cannot be tagged here, so it is found by name
PAGE_FILE = "index.html"


@criterion("The customer managed policy read-page allows reading only the page file.")
def policy_reads_only_the_page(aws):
    page = page_arn(aws.bucket(tag=BUCKET_TAG))
    allowed = allow_statements(aws.customer_policy(POLICY_NAME))
    if allowed and all(only_reads(statement, page) for statement in allowed):
        return True
    raise Problem(messages.NOT_ONLY_READ.format(name=POLICY_NAME, resource=page))


@criterion("The bucket policy lets the public read only the page file.")
def public_reads_only_the_page(aws):
    bucket = aws.bucket(tag=BUCKET_TAG)
    page = page_arn(bucket)
    statements = aws.bucket_policy(bucket)
    allowed = allow_statements(statements)
    only_the_page = allowed and all(public_read(statement, page) for statement in allowed)
    # A Deny beats an Allow, so a Deny on reading the page would close it.
    if only_the_page and not denied_to_anyone(statements, "s3:GetObject", page):
        return True
    raise Problem(messages.NOT_ONLY_PUBLIC_FILE.format(bucket=bucket, resource=page))


@criterion("The bucket policy has a Deny statement that blocks deletes.")
def deletes_are_denied(aws):
    bucket = aws.bucket(tag=BUCKET_TAG)
    every_object = f"arn:aws:s3:::{bucket}/*"
    if denied_to_anyone(aws.bucket_policy(bucket), "s3:DeleteObject", every_object):
        return True
    raise Problem(messages.NO_DELETE_DENY.format(bucket=bucket, resource=every_object))


def page_arn(bucket):
    """Return the ARN of the page file in an S3 bucket."""
    return f"arn:aws:s3:::{bucket}/{PAGE_FILE}"
