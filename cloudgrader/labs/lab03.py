"""Lab 3: Configuring a Security Group (CLOUD-03).

Each criterion's text matches the CLOUD-03 ticket word for word.
When the ticket changes, this file changes in the same pass.
"""

from aws import criterion

TICKETS = "CLOUD-03"
TAG = ("lab", "03")


@criterion("Customers can reach the web server over HTTP from any address.")
def http_from_anywhere(aws):
    group = aws.security_group(tag=TAG)
    return aws.allows(group, port=80, cidr="0.0.0.0/0")


@criterion("An administrator has connected through EC2 Instance Connect.")
def connected_through_instance_connect(aws):
    # Each EC2 Instance Connect session sends the EC2 instance a key first.
    # CloudTrail records that as a SendSSHPublicKey event that names the
    # EC2 instance's ID.
    instance = aws.instance(tag=TAG)
    return aws.event_found("SendSSHPublicKey", instance["InstanceId"])


@criterion("Only EC2 Instance Connect can reach the web server over SSH.")
def ssh_only_from_instance_connect(aws):
    group = aws.security_group(tag=TAG)
    prefix_list = aws.instance_connect_prefix_list()
    return aws.only_from(group, port=22, prefix_list=prefix_list)


@criterion("The web server is left stopped until the portal is ready.")
def left_stopped(aws):
    instance = aws.instance(tag=TAG)
    return instance["State"]["Name"] in ("stopping", "stopped")
