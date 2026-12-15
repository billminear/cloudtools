"""Lab 9: Building a Custom VPC (CLOUD-90, CLOUD-91).

Each criterion's text matches the CLOUD-90 and CLOUD-91 tickets word for word.
When the ticket changes, this file changes in the same pass.
"""

from ipaddress import ip_network

import messages
from aws import Problem, criterion, only_local_routes, routes_to_internet

TICKETS = "CLOUD-90, CLOUD-91"
TAG = ("lab", "09")
VPC_BLOCK = "10.20.0.0/16"
SUBNET_COUNT = 3
PUBLIC_SUBNET_1 = "public-subnet-1"
PUBLIC_SUBNET_2 = "public-subnet-2"
PRIVATE_SUBNET = "private-subnet-1"
ZONE_1 = "us-east-1a"
ZONE_2 = "us-east-1b"
WEB_GROUP = "web-sg"
PRIVATE_GROUP = "private-sg"


@criterion("main-vpc has the block 10.20.0.0/16.")
def vpc_has_the_block(aws):
    return aws.vpc(tag=TAG)["CidrBlock"] == VPC_BLOCK


@criterion("The three subnets of main-vpc use separate /24 blocks inside 10.20.0.0/16.")
def subnets_use_separate_blocks(aws):
    # AWS refuses a subnet that overlaps another one, so the blocks are always separate.
    vpc = aws.vpc(tag=TAG)
    blocks = [ip_network(subnet["CidrBlock"]) for subnet in aws.subnets(vpc)]
    inside = [block for block in blocks if block.prefixlen == 24 and block.subnet_of(ip_network(VPC_BLOCK))]
    if len(blocks) == len(inside) == SUBNET_COUNT:
        return True
    raise Problem(messages.OTHER_SUBNETS.format(vpc=vpc["VpcId"], count=SUBNET_COUNT, block=VPC_BLOCK))


@criterion("public-subnet-1 is in us-east-1a and public-subnet-2 is in us-east-1b.")
def public_subnets_are_in_two_zones(aws):
    return in_zone(aws, PUBLIC_SUBNET_1, ZONE_1) and in_zone(aws, PUBLIC_SUBNET_2, ZONE_2)


@criterion("Each public subnet routes 0.0.0.0/0 to the internet gateway.")
def public_subnets_route_to_internet(aws):
    for name in (PUBLIC_SUBNET_1, PUBLIC_SUBNET_2):
        if not routes_to_internet(aws.route_table(find_subnet(aws, name))):
            raise Problem(messages.NO_INTERNET_ROUTE.format(subnet=name))
    return True


@criterion("Each public subnet gives new servers a public IPv4 address.")
def public_subnets_give_public_addresses(aws):
    for name in (PUBLIC_SUBNET_1, PUBLIC_SUBNET_2):
        if not find_subnet(aws, name)["MapPublicIpOnLaunch"]:
            raise Problem(messages.NO_AUTO_ASSIGN.format(subnet=name))
    return True


@criterion("The private subnet is in us-east-1a.")
def private_subnet_is_in_zone(aws):
    return in_zone(aws, PRIVATE_SUBNET, ZONE_1)


@criterion("The private subnet's own route table holds only the local route.")
def private_subnet_routes_locally(aws):
    route_table = aws.own_route_table(find_subnet(aws, PRIVATE_SUBNET))
    if not route_table:
        raise Problem(messages.NO_ROUTE_TABLE.format(subnet=PRIVATE_SUBNET))
    if not only_local_routes(route_table):
        raise Problem(messages.OTHER_ROUTES.format(subnet=PRIVATE_SUBNET))
    return True


@criterion("web-sg allows HTTP from any address.")
def web_group_allows_http(aws):
    return aws.allows(find_group(aws, WEB_GROUP), port=80, cidr="0.0.0.0/0")


@criterion("web-sg allows SSH only from EC2 Instance Connect.")
def web_group_limits_ssh(aws):
    group = find_group(aws, WEB_GROUP)
    return aws.only_from(group, port=22, prefix_list=aws.instance_connect_prefix_list())


@criterion("private-sg allows no inbound traffic.")
def private_group_allows_nothing(aws):
    return not find_group(aws, PRIVATE_GROUP)["IpPermissions"]


# Lookups the criteria share. Every subnet and security group must be in the VPC.


def find_subnet(aws, name):
    return aws.subnet_in(aws.vpc(tag=TAG), tag=TAG, name=name)


def find_group(aws, name):
    return aws.security_group_in(aws.vpc(tag=TAG), tag=TAG, name=name)


def in_zone(aws, name, zone):
    """True if the subnet with this name is in this Availability Zone."""
    found = find_subnet(aws, name)["AvailabilityZone"]
    if found == zone:
        return True
    raise Problem(messages.OTHER_ZONE.format(subnet=name, found=found, wanted=zone))
