"""Tests for labs/lab10.py: a passing and a failing test for every criterion.

Every AWS answer and web page here is made up.
"""

import unittest
from unittest import mock

from helpers import StubbedAws  # first: it sets the import path

import aws
import messages
from labs import lab10

VPC = "vpc-example"
VPC_FILTER = {"Name": "vpc-id", "Values": [VPC]}
TAG_FILTER = aws.tag_filter(lab10.TAG)
VPC_TAG_FILTER = aws.tag_filter(lab10.VPC_TAG)
STATE_FILTER = {"Name": "instance-state-name", "Values": aws.LIVE_STATES}
NAT_STATE_FILTER = {"Name": "state", "Values": aws.LIVE_NAT_STATES}
ADDRESS = "203.0.113.10"  # an address reserved for examples

LOCAL_ROUTE = {"DestinationCidrBlock": "10.0.0.0/16", "GatewayId": "local", "State": "active"}
NAT_ROUTE = {"DestinationCidrBlock": "0.0.0.0/0", "NatGatewayId": "nat-example", "State": "active"}
DELETED_NAT_ROUTE = dict(NAT_ROUTE, State="blackhole")
OTHER_NAT_ROUTE = dict(NAT_ROUTE, NatGatewayId="nat-other")
NARROW_NAT_ROUTE = dict(NAT_ROUTE, DestinationCidrBlock="203.0.113.0/24")
INTERNET_ROUTE = {"DestinationCidrBlock": "0.0.0.0/0", "GatewayId": "igw-example", "State": "active"}


class Lab10Test(unittest.TestCase):
    def setUp(self):
        self.stubbed = StubbedAws()

    def tearDown(self):
        self.stubbed.check_all_used()

    # Made-up answers for each call

    def answer_server(self, name, count=1, state="running", subnet="subnet-example", address=None):
        """Queue the EC2 instances found by name."""
        server = {"InstanceId": "i-example", "State": {"Name": state}, "SubnetId": subnet}
        if address:
            server["PublicIpAddress"] = address
        found = {"Reservations": [{"Instances": [server]}] * count}
        filters = [TAG_FILTER, STATE_FILTER, aws.tag_filter(("Name", name))]
        self.stubbed.answer("ec2", "describe_instances", found, {"Filters": filters})

    def answer_vpc(self):
        self.stubbed.answer("ec2", "describe_vpcs", {"Vpcs": [{"VpcId": VPC}]}, {"Filters": [VPC_TAG_FILTER]})

    def answer_subnet(self, name):
        found = {"Subnets": [{"SubnetId": "subnet-example", "VpcId": VPC}]}
        filters = [VPC_FILTER, VPC_TAG_FILTER, aws.tag_filter(("Name", name))]
        self.stubbed.answer("ec2", "describe_subnets", found, {"Filters": filters})

    def answer_route_table(self, *routes, count=1):
        found = {"RouteTables": [{"RouteTableId": "rtb-example", "Routes": list(routes)}] * count}
        filters = [VPC_FILTER, VPC_TAG_FILTER, aws.tag_filter(("Name", lab10.PRIVATE_TABLE))]
        self.stubbed.answer("ec2", "describe_route_tables", found, {"Filters": filters})

    def answer_nat_gateway(self, count=1):
        found = {"NatGateways": [{"NatGatewayId": "nat-example", "State": "available"}] * count}
        filters = [TAG_FILTER, aws.tag_filter(("Name", lab10.NAT_GATEWAY)), NAT_STATE_FILTER]
        self.stubbed.answer("ec2", "describe_nat_gateways", found, {"Filter": filters})

    def answer_sessions(self, state, *statuses):
        """Queue the Session Manager sessions found, open or ended. Each one is its status."""
        found = {"Sessions": [{"SessionId": "example", "Status": status} for status in statuses]}
        params = {"State": state, "Filters": [{"key": "Target", "value": "i-example"}]}
        self.stubbed.answer("ssm", "describe_sessions", found, params)

    def answer_page(self, **answer):
        """Stand in for the web server: return_value is its page, side_effect an error."""
        patch = mock.patch.object(aws, "get_page", **answer)
        self.addCleanup(patch.stop)
        return patch.start()

    def assert_problem(self, check, message):
        """Run a check that must fail with exactly this note."""
        with self.assertRaises(aws.Problem) as raised:
            check(self.stubbed.aws)
        self.assertEqual(str(raised.exception), message)

    # web_server_runs and test_server_runs

    SERVERS = [
        (lab10.web_server_runs, lab10.WEB_SERVER, lab10.PUBLIC_SUBNET),
        (lab10.test_server_runs, lab10.TEST_SERVER, lab10.PRIVATE_SUBNET),
    ]

    def each_server(self):
        """Go through both servers, with a fresh Stubber for each."""
        for check, server, subnet in self.SERVERS:
            with self.subTest(server=server):
                self.stubbed = StubbedAws()
                yield check, server, subnet
                self.stubbed.check_all_used()

    def test_runs_passes(self):
        for check, server, subnet in self.each_server():
            self.answer_server(server)
            self.answer_vpc()
            self.answer_subnet(subnet)
            self.assertTrue(check(self.stubbed.aws))

    def test_runs_fails_in_another_subnet(self):
        for check, server, subnet in self.each_server():
            self.answer_server(server, subnet="subnet-other")
            self.answer_vpc()
            self.answer_subnet(subnet)
            self.assert_problem(check, messages.OTHER_SUBNET.format(
                instance=server, found="subnet-other", name=subnet, wanted="subnet-example"))

    def test_runs_fails_when_stopped(self):
        for check, server, subnet in self.each_server():
            self.answer_server(server, state="stopped")
            self.assert_problem(check, messages.NOT_RUNNING.format(instance=server, state="stopped"))

    def test_runs_fails_without_the_server(self):
        for check, server, subnet in self.each_server():
            self.answer_server(server, count=0)
            kind = messages.NAMED.format(kind=messages.EC2_INSTANCE, name=server)
            key, value = lab10.TAG
            self.assert_problem(check, messages.NONE_FOUND.format(kind=kind, key=key, value=value))

    def test_runs_fails_with_two_servers_of_one_name(self):
        for check, server, subnet in self.each_server():
            self.answer_server(server, count=2)
            kinds = messages.NAMED.format(kind=messages.EC2_INSTANCES, name=server)
            key, value = lab10.TAG
            self.assert_problem(check, messages.MORE_THAN_ONE.format(count=2, kinds=kinds, key=key, value=value))

    # page_opens

    def test_page_passes(self):
        self.answer_server(lab10.WEB_SERVER, address=ADDRESS)
        get_page = self.answer_page(return_value=f"<h1>{lab10.PAGE_TEXT}</h1>")
        self.assertTrue(lab10.page_opens(self.stubbed.aws))
        get_page.assert_called_once_with(ADDRESS)

    def test_page_fails_with_other_text(self):
        self.answer_server(lab10.WEB_SERVER, address=ADDRESS)
        self.answer_page(return_value="<h1>Example</h1>")
        self.assert_problem(lab10.page_opens, messages.PAGE_TEXT_MISSING.format(
            url=f"http://{ADDRESS}/", text=lab10.PAGE_TEXT))

    def test_page_fails_when_it_does_not_load(self):
        self.answer_server(lab10.WEB_SERVER, address=ADDRESS)
        self.answer_page(side_effect=TimeoutError("timed out"))
        self.assert_problem(lab10.page_opens, messages.PAGE_DID_NOT_LOAD.format(url=f"http://{ADDRESS}/"))

    def test_page_fails_without_a_public_address(self):
        self.answer_server(lab10.WEB_SERVER)
        self.assert_problem(lab10.page_opens, messages.NO_PUBLIC_ADDRESS.format(instance="i-example"))

    # test_server_has_no_public_address

    def test_no_address_passes(self):
        self.answer_server(lab10.TEST_SERVER)
        self.assertTrue(lab10.test_server_has_no_public_address(self.stubbed.aws))

    def test_no_address_fails_with_an_address(self):
        self.answer_server(lab10.TEST_SERVER, address=ADDRESS)
        self.assert_problem(lab10.test_server_has_no_public_address,
                            messages.HAS_PUBLIC_ADDRESS.format(instance="i-example", address=ADDRESS))

    # private_table_routes_to_nat

    def answer_routes(self, *routes):
        self.answer_vpc()
        self.answer_route_table(*routes)
        self.answer_nat_gateway()

    def test_route_passes(self):
        self.answer_routes(LOCAL_ROUTE, NAT_ROUTE)
        self.assertTrue(lab10.private_table_routes_to_nat(self.stubbed.aws))

    def test_route_fails_with_any_other_route(self):
        for route in (LOCAL_ROUTE, DELETED_NAT_ROUTE, OTHER_NAT_ROUTE, NARROW_NAT_ROUTE, INTERNET_ROUTE):
            with self.subTest(route=route):
                self.stubbed = StubbedAws()
                self.answer_routes(LOCAL_ROUTE, route)
                self.assert_problem(lab10.private_table_routes_to_nat, messages.NO_NAT_ROUTE.format(
                    route_table=lab10.PRIVATE_TABLE, nat_gateway=lab10.NAT_GATEWAY))

    def test_route_fails_without_the_route_table(self):
        self.answer_vpc()
        self.answer_route_table(count=0)
        kind = messages.NAMED_IN_VPC.format(kind=messages.ROUTE_TABLE, name=lab10.PRIVATE_TABLE, vpc=VPC)
        key, value = lab10.VPC_TAG
        self.assert_problem(
            lab10.private_table_routes_to_nat, messages.NONE_FOUND.format(kind=kind, key=key, value=value))

    def test_route_fails_without_the_nat_gateway(self):
        self.answer_vpc()
        self.answer_route_table(LOCAL_ROUTE, NAT_ROUTE)
        self.answer_nat_gateway(count=0)
        kind = messages.NAMED.format(kind=messages.NAT_GATEWAY, name=lab10.NAT_GATEWAY)
        key, value = lab10.TAG
        self.assert_problem(
            lab10.private_table_routes_to_nat, messages.NONE_FOUND.format(kind=kind, key=key, value=value))

    # connected_through_session_manager

    def test_session_passes_while_it_is_open(self):
        self.answer_server(lab10.TEST_SERVER)
        self.answer_sessions("Active", "Connected")
        self.assertTrue(lab10.connected_through_session_manager(self.stubbed.aws))

    def test_session_passes_after_it_ends(self):
        self.answer_server(lab10.TEST_SERVER)
        self.answer_sessions("Active")
        self.answer_sessions("History", "Failed", "Terminated")
        self.assertTrue(lab10.connected_through_session_manager(self.stubbed.aws))

    def test_session_fails_when_it_never_connected(self):
        self.answer_server(lab10.TEST_SERVER)
        self.answer_sessions("Active", "Connecting")
        self.answer_sessions("History", "Failed")
        self.assert_problem(lab10.connected_through_session_manager, messages.NO_SESSION.format(instance="i-example"))

    def test_session_fails_without_one(self):
        self.answer_server(lab10.TEST_SERVER)
        self.answer_sessions("Active")
        self.answer_sessions("History")
        self.assert_problem(lab10.connected_through_session_manager, messages.NO_SESSION.format(instance="i-example"))

    # The commands the report shows

    def test_the_command_for_sessions(self):
        self.answer_server(lab10.TEST_SERVER)
        self.answer_sessions("Active", "Connected")
        lab10.connected_through_session_manager(self.stubbed.aws)
        self.assertEqual(self.stubbed.aws.calls[-1].cli,
                         "aws ssm describe-sessions --state Active --filters key=Target,value=i-example")


if __name__ == "__main__":
    unittest.main()
