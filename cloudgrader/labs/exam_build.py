"""What the two midterm check files share.

The Midterm Skills Exam and the Midterm Practice Scenario ask for the same
build from different sheets: a security group, a web server on EC2, and an S3
bucket. Each check file holds its sheet's names and its criteria. The lookups
and the longer checks are here, so neither file repeats the other.

This file holds no criteria, so cg never grades it.
"""

from dataclasses import dataclass

import messages
from aws import Problem, has_tag, is_named, only_one, public_read, tag_filter

HTTP_PORT = 80
SSH_PORT = 22


@dataclass
class Build:
    """What one sheet says to build, and how to find each piece of it.

    cg finds each piece by its tag. A piece that has no tag is found by the
    name the sheet gives. A piece cg finds whose name differs from the sheet
    costs nothing, so cg only says so in a remark.
    """

    tag: tuple  # such as ("team", "training")
    security_group: str  # the web server's security group name
    web_server: str  # the web server's name
    bucket_start: str  # what the bucket's name starts with
    bucket_name: str  # how the sheet writes the bucket's name, for the remark

    def find_group(self, aws):
        """Return the web server's security group: the one with the tag, or, when it has none, the one the sheet names."""
        found = describe_groups(aws, [tag_filter(self.tag)])
        if not found:
            found = describe_groups(aws, [{"Name": "group-name", "Values": [self.security_group]}])
        if not found:
            raise self.not_found(messages.SECURITY_GROUP, self.security_group)
        group = only_one(found, self.tag, messages.SECURITY_GROUP, messages.SECURITY_GROUPS)
        if group["GroupName"] != self.security_group:
            note_name(aws, messages.SECURITY_GROUP, group["GroupId"], self.security_group)
        return group

    def find_server(self, aws):
        """Return the web server: the EC2 instance with the tag, or, when it has none, the one the sheet names."""
        found = [instance for instance in aws.instances() if has_tag(instance, self.tag)]
        if not found:
            found = [instance for instance in aws.instances() if is_named(instance, self.web_server)]
            if not found:
                raise self.not_found(messages.EC2_INSTANCE, self.web_server)
            if len(found) > 1:
                raise Problem(messages.MORE_SERVERS.format(count=len(found), name=self.web_server))
        instance = only_one(found, self.tag, messages.EC2_INSTANCE, messages.EC2_INSTANCES)
        if not is_named(instance, self.web_server):
            note_name(aws, messages.EC2_INSTANCE, instance["InstanceId"], self.web_server)
        return instance

    def not_found(self, kind, name):
        """Return the Problem for a piece found by neither its tag nor its name."""
        key, value = self.tag
        return Problem(messages.NONE_FOUND_OR_NAMED.format(kind=kind, key=key, value=value, name=name))

    def find_bucket(self, aws):
        """Return the name of the S3 bucket with the tag or with a name that starts as the sheet's does."""
        bucket = aws.bucket_named(self.bucket_start, self.tag)
        if not bucket.startswith(self.bucket_start):
            note_name(aws, messages.S3_BUCKET, bucket, self.bucket_name)
        return bucket


def ssh_only_from_instance_connect(aws, group):
    """True if EC2 Instance Connect is the only way into this security group over SSH."""
    prefix_list = aws.instance_connect_prefix_list()
    return aws.only_from(group, port=SSH_PORT, prefix_list=prefix_list)


def connected_through_instance_connect(aws, instance):
    """True if CloudTrail shows an EC2 Instance Connect session to this EC2 instance."""
    # Each EC2 Instance Connect session sends the EC2 instance a key first.
    # CloudTrail records that as a SendSSHPublicKey event that names the
    # EC2 instance's ID.
    return aws.event_found("SendSSHPublicKey", instance["InstanceId"])


def policy_allows_only_public_reads(aws, bucket):
    """True if the bucket's policy lets anyone read its objects and does nothing else."""
    every_object = f"arn:aws:s3:::{bucket}/*"
    if all(public_read(statement, every_object) for statement in aws.bucket_policy(bucket)):
        return True
    raise Problem(messages.NOT_ONLY_PUBLIC_READ.format(bucket=bucket, resource=every_object))


def describe_groups(aws, filters):
    """Return every security group in the Region that matches these filters."""
    return aws.call("ec2", "DescribeSecurityGroups", Filters=filters)["SecurityGroups"]


def note_name(aws, kind, resource, name):
    """Add a remark that a resource's name differs from the sheet's.

    Several criteria look up the same resource, so add its remark only once.
    """
    remark = messages.OTHER_NAME.format(kind=kind, resource=resource, name=name)
    if remark not in aws.remarks:
        aws.remarks.append(remark)
