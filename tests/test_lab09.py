"""Tests for labs/lab09.py: a passing and a failing test for every criterion.

Every AWS answer here is made up.
"""

import unittest

from helpers import StubbedAws  # first: it sets the import path

import aws
import messages
from labs import lab09

VPC = "vpc-example"
VPC_FILTER = {"Name": "vpc-id", "Values": [VPC]}
TAG_FILTER = aws.tag_filter(lab09.TAG)
BLOCKS = ["10.20.10.0/24", "10.20.20.0/24", "10.20.30.0/24"]
ANYWHERE = {"CidrIp": "0.0.0.0/0"}
ONE_RANGE = {"CidrIp": "203.0.113.0/24"}  # a range reserved for examples

LOCAL_ROUTE = {"DestinationCidrBlock": lab09.VPC_BLOCK, "GatewayId": "local", "State": "active"}
INTERNET_ROUTE = {"DestinationCidrBlock": "0.0.0.0/0", "GatewayId": "igw-example", "State": "active"}
DETACHED_ROUTE = dict(INTERNET_ROUTE, State="blackhole")
NAT_ROUTE = {"DestinationCidrBlock": "0.0.0.0/0", "NatGatewayId": "nat-example", "State": "active"}


def rule(port, ranges=(), prefix_lists=()):
    """Make an inbound rule that opens one TCP port."""
    return {
        "IpProtocol": "tcp",
        "FromPort": port,
        "ToPort": port,
        "IpRanges": list(ranges),
        "PrefixListIds": [{"PrefixListId": name} for name in prefix_lists],
    }


HTTP_RULE = rule(80, [ANYWHERE])
SSH_RULE = rule(22, prefix_lists=["pl-example"])


class Lab09Test(unittest.TestCase):
    def setUp(self):
        self.stubbed = StubbedAws()

    def tearDown(self):
        self.stubbed.check_all_used()

    # Made-up answers for each call

    def answer_vpcs(self, *blocks):
        """Queue the VPCs found. Each one is its block."""
        found = [{"VpcId": VPC, "CidrBlock": block} for block in blocks]
        self.stubbed.answer("ec2", "describe_vpcs", {"Vpcs": found}, {"Filters": [TAG_FILTER]})

    def answer_vpc(self):
        self.answer_vpcs(lab09.VPC_BLOCK)

    def answer_blocks(self, *blocks):
        """Queue every subnet in the VPC. Each one is its block."""
        found = [{"CidrBlock": block} for block in blocks]
        self.stubbed.answer("ec2", "describe_subnets", {"Subnets": found}, {"Filters": [VPC_FILTER]})

    def answer_subnet(self, name, count=1, **details):
        """Queue the subnets found by name. A subnet's ID is its name, to keep the tests short."""
        found = [{"SubnetId": name, "VpcId": VPC, **details}] * count
        filters = [VPC_FILTER, TAG_FILTER, aws.tag_filter(("Name", name))]
        self.stubbed.answer("ec2", "describe_subnets", {"Subnets": found}, {"Filters": filters})

    def answer_own_table(self, name, *routes):
        """Queue the route table a subnet is associated with. With no routes, there is none."""
        found = [{"RouteTableId": "rtb-example", "Routes": list(routes)}] if routes else []
        filters = [{"Name": "association.subnet-id", "Values": [name]}]
        self.stubbed.answer("ec2", "describe_route_tables", {"RouteTables": found}, {"Filters": filters})

    def answer_main_table(self, *routes):
        """Queue the VPC's main route table."""
        found = [{"RouteTableId": "rtb-main", "Routes": list(routes)}]
        filters = [VPC_FILTER, {"Name": "association.main", "Values": ["true"]}]
        self.stubbed.answer("ec2", "describe_route_tables", {"RouteTables": found}, {"Filters": filters})

    def answer_groups(self, name, *groups):
        """Queue the security groups found by name. Each one is a list of inbound rules."""
        found = [{"GroupId": "sg-example", "IpPermissions": rules} for rules in groups]
        filters = [VPC_FILTER, TAG_FILTER, {"Name": "group-name", "Values": [name]}]
        self.stubbed.answer("ec2", "describe_security_groups", {"SecurityGroups": found}, {"Filters": filters})

    def answer_prefix_list(self):
        name = f"com.amazonaws.{aws.DEFAULT_REGION}.ec2-instance-connect"
        found = {"PrefixLists": [{"PrefixListId": "pl-example", "PrefixListName": name}]}
        filters = {"Filters": [{"Name": "prefix-list-name", "Values": [name]}]}
        self.stubbed.answer("ec2", "describe_managed_prefix_lists", found, filters)

    def assert_problem(self, check, message):
        """Run a check that must fail with exactly this note."""
        with self.assertRaises(aws.Problem) as raised:
            check(self.stubbed.aws)
        self.assertEqual(str(raised.exception), message)

    # vpc_has_the_block

    def test_vpc_passes(self):
        self.answer_vpc()
        self.assertTrue(lab09.vpc_has_the_block(self.stubbed.aws))

    def test_vpc_fails_with_another_block(self):
        self.answer_vpcs("192.168.0.0/16")
        self.assertFalse(lab09.vpc_has_the_block(self.stubbed.aws))

    def test_vpc_fails_without_a_tagged_vpc(self):
        self.answer_vpcs()
        with self.assertRaises(aws.Problem):
            lab09.vpc_has_the_block(self.stubbed.aws)

    def test_vpc_fails_with_two_tagged_vpcs(self):
        self.answer_vpcs(lab09.VPC_BLOCK, lab09.VPC_BLOCK)
        with self.assertRaises(aws.Problem):
            lab09.vpc_has_the_block(self.stubbed.aws)

    # subnets_use_separate_blocks

    def check_blocks(self, *blocks):
        self.answer_vpc()
        self.answer_blocks(*blocks)
        return lab09.subnets_use_separate_blocks(self.stubbed.aws)

    def test_blocks_pass(self):
        self.assertTrue(self.check_blocks(*BLOCKS))

    def test_blocks_fail_with_a_smaller_block(self):
        with self.assertRaises(aws.Problem):
            self.check_blocks(*BLOCKS[:2], "10.20.30.0/25")

    def test_blocks_fail_with_a_larger_block(self):
        with self.assertRaises(aws.Problem):
            self.check_blocks(*BLOCKS[:2], "10.20.32.0/20")

    def test_blocks_fail_outside_the_range(self):
        with self.assertRaises(aws.Problem):
            self.check_blocks(*BLOCKS[:2], "192.168.30.0/24")

    def test_blocks_fail_with_too_few_subnets(self):
        with self.assertRaises(aws.Problem):
            self.check_blocks(*BLOCKS[:2])

    def test_blocks_fail_with_too_many_subnets(self):
        with self.assertRaises(aws.Problem):
            self.check_blocks(*BLOCKS, "10.20.40.0/24")

    # public_subnets_are_in_two_zones

    def test_zones_pass(self):
        self.answer_vpc()
        self.answer_subnet(lab09.PUBLIC_SUBNET_1, AvailabilityZone=lab09.ZONE_1)
        self.answer_subnet(lab09.PUBLIC_SUBNET_2, AvailabilityZone=lab09.ZONE_2)
        self.assertTrue(lab09.public_subnets_are_in_two_zones(self.stubbed.aws))

    def test_zones_fail_when_both_are_in_one(self):
        self.answer_vpc()
        self.answer_subnet(lab09.PUBLIC_SUBNET_1, AvailabilityZone=lab09.ZONE_1)
        self.answer_subnet(lab09.PUBLIC_SUBNET_2, AvailabilityZone=lab09.ZONE_1)
        self.assert_problem(lab09.public_subnets_are_in_two_zones, messages.OTHER_ZONE.format(
            subnet=lab09.PUBLIC_SUBNET_2, found=lab09.ZONE_1, wanted=lab09.ZONE_2))

    def test_zones_fail_without_a_subnet(self):
        self.answer_vpc()
        self.answer_subnet(lab09.PUBLIC_SUBNET_1, count=0)
        kind = messages.NAMED_IN_VPC.format(kind=messages.SUBNET, name=lab09.PUBLIC_SUBNET_1, vpc=VPC)
        key, value = lab09.TAG
        self.assert_problem(
            lab09.public_subnets_are_in_two_zones, messages.NONE_FOUND.format(kind=kind, key=key, value=value))

    # public_subnets_route_to_internet

    def check_routes(self, *second_routes):
        """Give the first public subnet a right route table, and the second one these routes."""
        self.answer_vpc()
        self.answer_subnet(lab09.PUBLIC_SUBNET_1)
        self.answer_own_table(lab09.PUBLIC_SUBNET_1, LOCAL_ROUTE, INTERNET_ROUTE)
        self.answer_subnet(lab09.PUBLIC_SUBNET_2)
        self.answer_own_table(lab09.PUBLIC_SUBNET_2, *second_routes)

    def test_routes_pass(self):
        self.check_routes(LOCAL_ROUTE, INTERNET_ROUTE)
        self.assertTrue(lab09.public_subnets_route_to_internet(self.stubbed.aws))

    def test_routes_pass_on_the_main_route_table(self):
        self.check_routes()
        self.answer_main_table(LOCAL_ROUTE, INTERNET_ROUTE)
        self.assertTrue(lab09.public_subnets_route_to_internet(self.stubbed.aws))

    def check_routes_fail(self):
        self.assert_problem(lab09.public_subnets_route_to_internet,
                            messages.NO_INTERNET_ROUTE.format(subnet=lab09.PUBLIC_SUBNET_2))

    def test_routes_fail_when_one_subnet_is_left_on_the_main_route_table(self):
        self.check_routes()
        self.answer_main_table(LOCAL_ROUTE)
        self.check_routes_fail()

    def test_routes_fail_with_only_the_local_route(self):
        self.check_routes(LOCAL_ROUTE)
        self.check_routes_fail()

    def test_routes_fail_when_the_gateway_is_detached(self):
        self.check_routes(LOCAL_ROUTE, DETACHED_ROUTE)
        self.check_routes_fail()

    def test_routes_fail_with_a_nat_gateway(self):
        self.check_routes(LOCAL_ROUTE, NAT_ROUTE)
        self.check_routes_fail()

    # public_subnets_give_public_addresses

    def test_addresses_pass(self):
        self.answer_vpc()
        self.answer_subnet(lab09.PUBLIC_SUBNET_1, MapPublicIpOnLaunch=True)
        self.answer_subnet(lab09.PUBLIC_SUBNET_2, MapPublicIpOnLaunch=True)
        self.assertTrue(lab09.public_subnets_give_public_addresses(self.stubbed.aws))

    def test_addresses_fail_when_one_is_off(self):
        self.answer_vpc()
        self.answer_subnet(lab09.PUBLIC_SUBNET_1, MapPublicIpOnLaunch=True)
        self.answer_subnet(lab09.PUBLIC_SUBNET_2, MapPublicIpOnLaunch=False)
        self.assert_problem(lab09.public_subnets_give_public_addresses,
                            messages.NO_AUTO_ASSIGN.format(subnet=lab09.PUBLIC_SUBNET_2))

    # private_subnet_is_in_zone

    def test_private_zone_passes(self):
        self.answer_vpc()
        self.answer_subnet(lab09.PRIVATE_SUBNET, AvailabilityZone=lab09.ZONE_1)
        self.assertTrue(lab09.private_subnet_is_in_zone(self.stubbed.aws))

    def test_private_zone_fails_in_another(self):
        self.answer_vpc()
        self.answer_subnet(lab09.PRIVATE_SUBNET, AvailabilityZone=lab09.ZONE_2)
        with self.assertRaises(aws.Problem):
            lab09.private_subnet_is_in_zone(self.stubbed.aws)

    def test_private_zone_fails_with_two_subnets_of_one_name(self):
        self.answer_vpc()
        self.answer_subnet(lab09.PRIVATE_SUBNET, count=2, AvailabilityZone=lab09.ZONE_1)
        with self.assertRaises(aws.Problem):
            lab09.private_subnet_is_in_zone(self.stubbed.aws)

    # private_subnet_routes_locally

    def answer_private_routes(self, *routes):
        self.answer_vpc()
        self.answer_subnet(lab09.PRIVATE_SUBNET)
        self.answer_own_table(lab09.PRIVATE_SUBNET, *routes)

    def test_private_routes_pass(self):
        self.answer_private_routes(LOCAL_ROUTE)
        self.assertTrue(lab09.private_subnet_routes_locally(self.stubbed.aws))

    def test_private_routes_fail_without_a_route_table_of_its_own(self):
        self.answer_private_routes()
        self.assert_problem(lab09.private_subnet_routes_locally,
                            messages.NO_ROUTE_TABLE.format(subnet=lab09.PRIVATE_SUBNET))

    def test_private_routes_fail_with_one_more_route(self):
        for route in (INTERNET_ROUTE, DETACHED_ROUTE, NAT_ROUTE):
            with self.subTest(route=route):
                self.stubbed = StubbedAws()
                self.answer_private_routes(LOCAL_ROUTE, route)
                self.assert_problem(lab09.private_subnet_routes_locally,
                                    messages.OTHER_ROUTES.format(subnet=lab09.PRIVATE_SUBNET))

    # web_group_allows_http

    def check_http(self, *groups):
        self.answer_vpc()
        self.answer_groups(lab09.WEB_GROUP, *groups)
        return lab09.web_group_allows_http(self.stubbed.aws)

    def test_http_passes(self):
        self.assertTrue(self.check_http([HTTP_RULE, SSH_RULE]))

    def test_http_fails_when_open_to_one_range_only(self):
        self.assertFalse(self.check_http([rule(80, [ONE_RANGE]), SSH_RULE]))

    def test_http_fails_without_a_rule_for_port_80(self):
        self.assertFalse(self.check_http([SSH_RULE]))

    def test_http_fails_without_the_group_in_the_vpc(self):
        with self.assertRaises(aws.Problem):
            self.check_http()

    # web_group_limits_ssh

    def check_ssh(self, *rules):
        self.answer_vpc()
        self.answer_groups(lab09.WEB_GROUP, list(rules))
        self.answer_prefix_list()
        return lab09.web_group_limits_ssh(self.stubbed.aws)

    def test_ssh_passes(self):
        self.assertTrue(self.check_ssh(HTTP_RULE, SSH_RULE))

    def test_ssh_fails_when_also_open_to_anywhere(self):
        self.assertFalse(self.check_ssh(rule(22, [ANYWHERE], ["pl-example"])))

    def test_ssh_fails_with_another_prefix_list(self):
        self.assertFalse(self.check_ssh(rule(22, prefix_lists=["pl-other"])))

    def test_ssh_fails_without_an_ssh_rule(self):
        self.assertFalse(self.check_ssh(HTTP_RULE))

    # private_group_allows_nothing

    def check_private_group(self, *rules):
        self.answer_vpc()
        self.answer_groups(lab09.PRIVATE_GROUP, list(rules))
        return lab09.private_group_allows_nothing(self.stubbed.aws)

    def test_private_group_passes(self):
        self.assertTrue(self.check_private_group())

    def test_private_group_fails_with_a_rule(self):
        self.assertFalse(self.check_private_group(HTTP_RULE))


if __name__ == "__main__":
    unittest.main()
