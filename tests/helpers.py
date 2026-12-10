"""Shared test helpers.

Importing this module puts the cloudgrader folder on the import path, so
the tests import aws, cg, messages, and labs the way cg.py does.

No test contacts AWS. Every answer a test uses is made up.

Run every test from the cloudtools folder:
    python -m unittest discover -s tests
"""

import sys
from pathlib import Path

import boto3
from botocore.stub import Stubber

CLOUDGRADER = Path(__file__).resolve().parent.parent / "cloudgrader"
sys.path.insert(0, str(CLOUDGRADER))

import aws  # noqa: E402  (needs the path above)

# A made-up answer to "who is signed in?"
IDENTITY = {
    "UserId": "example",
    "Account": "123456789012",
    "Arn": "arn:aws:iam::123456789012:user/example",
}


def fake_session(region=aws.DEFAULT_REGION):
    """A boto3 session with made-up credentials. The Stubber answers every call."""
    return boto3.Session(
        aws_access_key_id="testing",
        aws_secret_access_key="testing",
        region_name=region,
    )


class StubbedAws:
    """An Aws object whose calls are answered by botocore's Stubber, never by AWS."""

    def __init__(self, region=aws.DEFAULT_REGION):
        self.aws = aws.Aws(session=fake_session(region))
        self._stubbers = {}

    def stubber(self, service):
        """Return the Stubber for a service's client, made once."""
        if service not in self._stubbers:
            stubber = Stubber(self.aws.client(service))
            stubber.activate()
            self._stubbers[service] = stubber
        return self._stubbers[service]

    def answer(self, service, method, response, params=None):
        """Queue the answer for the next call. params are the parameters it must send."""
        self.stubber(service).add_response(method, response, params)

    def refuse(self, service, method, code="UnauthorizedOperation"):
        """Queue an AWS error for the next call."""
        self.stubber(service).add_client_error(method, service_error_code=code, service_message="Denied.")

    def check_all_used(self):
        """Fail the test if a queued answer was never asked for."""
        for stubber in self._stubbers.values():
            stubber.assert_no_pending_responses()
