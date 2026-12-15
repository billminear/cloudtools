"""Lab 1: Account Access and the AWS CLI (CLOUD-01).

Each criterion's text matches the CLOUD-01 ticket word for word.
When the ticket changes, this file changes in the same pass.
"""

from aws import criterion

TICKETS = "CLOUD-01"


@criterion("The AWS CLI returned your account identity.")
def identity_returned(aws):
    return aws.called_with_cli("GetCallerIdentity")


@criterion("The AWS CLI listed the Availability Zones in us-east-1.")
def zones_listed(aws):
    # cg reads CloudTrail in us-east-1, so a call found there was made in us-east-1.
    return aws.called_with_cli("DescribeAvailabilityZones")
