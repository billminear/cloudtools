"""Lab 3: Configuring a Security Group (CLOUD-30).

Each criterion's text matches the CLOUD-30 ticket word for word.
When the ticket changes, this file changes in the same pass.
"""

from aws import criterion

TICKETS = "CLOUD-30"
TAG = ("lab", "03")


@criterion("Customers can reach the web server over HTTP from any address.")
def http_from_anywhere(aws):
    group = aws.security_group(tag=TAG)
    return aws.allows(group, port=80, cidr="0.0.0.0/0")


@criterion("Only EC2 Instance Connect can reach the web server over SSH.")
def ssh_only_from_instance_connect(aws):
    group = aws.security_group(tag=TAG)
    prefix_list = aws.instance_connect_prefix_list()
    return aws.only_from(group, port=22, prefix_list=prefix_list)
