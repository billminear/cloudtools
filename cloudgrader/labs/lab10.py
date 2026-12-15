"""Lab 10: Launching the Web Server and Adding a NAT Gateway (CLOUD-100, CLOUD-101).

Each criterion's text matches its ticket word for word.
When a ticket changes, this file changes in the same pass.
"""

import messages
from aws import Problem, criterion, routes_to_nat

TICKETS = "CLOUD-100, CLOUD-101"
TAG = ("lab", "10")  # both servers and the NAT gateway
VPC_TAG = ("lab", "09")  # the VPC, its subnets, and its route tables come from Lab 9
WEB_SERVER = "portal-web-02"
TEST_SERVER = "nat-test-01"
PUBLIC_SUBNET = "public-subnet-1"
PRIVATE_SUBNET = "private-subnet-1"
PRIVATE_TABLE = "private-rt"
NAT_GATEWAY = "main-nat"
PAGE_TEXT = "Support Portal"  # the heading of the support portal page


# CLOUD-100


@criterion("portal-web-02 runs in public-subnet-1 of main-vpc.")
def web_server_runs(aws):
    return runs_in(aws, WEB_SERVER, PUBLIC_SUBNET)


@criterion("Anyone can open the Support Portal page over HTTP at portal-web-02's public address.")
def page_opens(aws):
    # cg loads the page from CloudShell, which is outside the web server's network.
    server = aws.instance(tag=TAG, name=WEB_SERVER)
    return aws.page_shows(aws.public_address(server), PAGE_TEXT)


# CLOUD-101


@criterion("nat-test-01 runs in private-subnet-1.")
def test_server_runs(aws):
    return runs_in(aws, TEST_SERVER, PRIVATE_SUBNET)


@criterion("nat-test-01 has no public IPv4 address.")
def test_server_has_no_public_address(aws):
    server = aws.instance(tag=TAG, name=TEST_SERVER)
    address = server.get("PublicIpAddress")
    if not address:
        return True
    raise Problem(messages.HAS_PUBLIC_ADDRESS.format(instance=server["InstanceId"], address=address))


@criterion("private-rt routes 0.0.0.0/0 to the NAT gateway main-nat.")
def private_table_routes_to_nat(aws):
    route_table = aws.route_table_in(aws.vpc(tag=VPC_TAG), tag=VPC_TAG, name=PRIVATE_TABLE)
    nat_gateway = aws.nat_gateway(tag=TAG, name=NAT_GATEWAY)
    if routes_to_nat(route_table, nat_gateway):
        return True
    raise Problem(messages.NO_NAT_ROUTE.format(route_table=PRIVATE_TABLE, nat_gateway=NAT_GATEWAY))


@criterion("An administrator has connected to nat-test-01 through Session Manager.")
def connected_through_session_manager(aws):
    # Session Manager keeps its own list of sessions. CloudTrail also records
    # each try that did not connect, so cg does not read it here.
    return aws.session_found(aws.instance(tag=TAG, name=TEST_SERVER))


# A check two criteria share


def runs_in(aws, server_name, subnet_name):
    """True if the EC2 instance with this name is running in the subnet with this name."""
    server = aws.instance(tag=TAG, name=server_name)
    state = server["State"]["Name"]
    if state != "running":
        raise Problem(messages.NOT_RUNNING.format(instance=server_name, state=state))
    subnet = aws.subnet_in(aws.vpc(tag=VPC_TAG), tag=VPC_TAG, name=subnet_name)
    if server["SubnetId"] != subnet["SubnetId"]:
        raise Problem(messages.OTHER_SUBNET.format(
            instance=server_name, found=server["SubnetId"], name=subnet_name, wanted=subnet["SubnetId"]))
    return True
