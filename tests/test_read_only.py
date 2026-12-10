"""Every tool only reads. These tests hold cloudgrader to that.

1. Aws.call refuses any operation that is not a Describe, List, Get, or Lookup.
2. Every AWS call written in the code names a read-only operation.
3. Only aws.py makes boto3 clients, so no call can go around Aws.call.
4. Only aws.py opens web connections, and each one only sends a GET.
"""

import re
import unittest

from helpers import CLOUDGRADER, StubbedAws  # first: it sets the import path

import aws

# Matches a call such as: self.call("ec2", "DescribeInstances", ...)
CALL = re.compile(r"""\.call\(\s*["']([\w-]+)["']\s*,\s*["'](\w+)["']""")


def source_files():
    """Every Python file cg runs."""
    return list(CLOUDGRADER.rglob("*.py"))


class ReadOnlyTest(unittest.TestCase):
    def test_call_refuses_operations_that_change_the_account(self):
        stubbed = StubbedAws()
        for operation in ["RunInstances", "CreateTags", "AuthorizeSecurityGroupIngress", "StopInstances"]:
            with self.subTest(operation=operation):
                with self.assertRaises(ValueError):
                    stubbed.aws.call("ec2", operation)
        self.assertEqual(stubbed.aws.calls, [])

    def test_every_call_in_the_code_only_reads(self):
        found = []
        for path in source_files():
            for service, operation in CALL.findall(path.read_text(encoding="utf-8")):
                found.append(operation)
                with self.subTest(file=path.name, operation=operation):
                    self.assertTrue(operation.startswith(aws.READ_ONLY_PREFIXES))
        self.assertGreater(len(found), 0, "the scan found no calls, so it is not working")

    def test_only_aws_py_makes_clients(self):
        for path in source_files():
            if path.name == "aws.py":
                continue
            text = path.read_text(encoding="utf-8")
            with self.subTest(file=path.name):
                self.assertNotIn("boto3", text)
                self.assertNotIn(".client(", text)
                self.assertNotIn(".resource(", text)

    def test_only_aws_py_opens_web_connections(self):
        for path in source_files():
            text = path.read_text(encoding="utf-8")
            with self.subTest(file=path.name):
                self.assertNotIn("urllib", text)
                if path.name != "aws.py":
                    self.assertNotIn("http.client", text)

    def test_web_connections_only_send_get(self):
        text = (CLOUDGRADER / "aws.py").read_text(encoding="utf-8")
        methods = re.findall(r"""\.request\(\s*["'](\w+)["']""", text)
        self.assertEqual(methods, ["GET"])
        self.assertEqual(text.count(".request("), len(methods))


if __name__ == "__main__":
    unittest.main()
