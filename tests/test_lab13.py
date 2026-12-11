"""Tests for labs/lab13.py: a passing and a failing test for every criterion.

Every AWS answer and web page here is made up.
"""

import unittest
from unittest import mock

from helpers import StubbedAws  # first: it sets the import path

import aws
import messages
from labs import lab13

VPC = "vpc-example"
OTHER_VPC = "vpc-other"
PUBLIC_SUBNET = "subnet-public"
PRIVATE_SUBNET = "subnet-private"
WEB_GROUP = "sg-web"
DATABASE_GROUP = "sg-database"
NAT_GATEWAY = "nat-example"
BUCKET = f"{lab13.BUCKET_START}example"
ADDRESS = "203.0.113.10"  # an address reserved for examples

KEY, VALUE = lab13.TAG
TAG = {"Key": KEY, "Value": VALUE}
WRONG_TAG = {"Key": KEY, "Value": "example"}

ANYWHERE = {"IpRanges": [{"CidrIp": "0.0.0.0/0"}]}
ONE_RANGE = {"IpRanges": [{"CidrIp": "203.0.113.0/24"}]}  # a range reserved for examples
ALL_TRAFFIC = {"IpProtocol": "-1", **ANYWHERE}

LOCAL_ROUTE = {"DestinationCidrBlock": "10.0.0.0/16", "GatewayId": "local", "State": "active"}
INTERNET_ROUTE = {"DestinationCidrBlock": "0.0.0.0/0", "GatewayId": "igw-example", "State": "active"}
NAT_ROUTE = {"DestinationCidrBlock": "0.0.0.0/0", "NatGatewayId": NAT_GATEWAY, "State": "active"}


def filter_for(name, *values):
    return {"Name": name, "Values": list(values)}


def rule(port, source):
    """Make an inbound rule that opens one TCP port."""
    return {"IpProtocol": "tcp", "FromPort": port, "ToPort": port, **source}


def from_group(*groups):
    """Make a rule's source: security groups."""
    return {"UserIdGroupPairs": [{"GroupId": group} for group in groups]}


HTTP_RULE = rule(lab13.HTTP, ANYWHERE)
DATABASE_RULE = rule(lab13.DATABASE_PORT, from_group(WEB_GROUP))


def named(name, tag=TAG):
    """Make a resource's tags: its name, and the ticket's tag unless it is None."""
    return [{"Key": "Name", "Value": name}] + ([tag] if tag else [])


def web_server(**changes):
    """Make the right web server, with any settings that differ. A setting of None is left out."""
    server = {
        "InstanceId": "i-web",
        "State": {"Name": "running"},
        "VpcId": VPC,
        "SubnetId": PUBLIC_SUBNET,
        "PublicIpAddress": ADDRESS,
        "SecurityGroups": [{"GroupId": WEB_GROUP}],
        "Tags": named(lab13.WEB_SERVER),
    }
    return {name: value for name, value in dict(server, **changes).items() if value is not None}


def database_host(**changes):
    """Make the right database host, with any settings that differ."""
    server = {
        "InstanceId": "i-database",
        "State": {"Name": "running"},
        "VpcId": VPC,
        "SubnetId": PRIVATE_SUBNET,
        "SecurityGroups": [{"GroupId": DATABASE_GROUP}],
        "Tags": named(lab13.DATABASE_HOST),
    }
    return dict(server, **changes)


class Lab13Test(unittest.TestCase):
    def setUp(self):
        self.stubbed = StubbedAws()

    def tearDown(self):
        self.stubbed.check_all_used()

    # Made-up answers for each call

    def answer_servers(self, *servers):
        """Queue every EC2 instance in the account. With none given, both right servers."""
        servers = servers or (web_server(), database_host())
        found = {"Reservations": [{"Instances": [server]} for server in servers]}
        params = {"Filters": [filter_for("instance-state-name", *aws.LIVE_STATES)]}
        self.stubbed.answer("ec2", "describe_instances", found, params)

    def answer_vpcs(self, *vpcs):
        """Queue every VPC in the account. With none given, the default VPC and the right one."""
        default = {"VpcId": "vpc-default"}  # it has no tags
        vpcs = vpcs or (default, {"VpcId": VPC, "Tags": named(lab13.VPC)})
        self.stubbed.answer("ec2", "describe_vpcs", {"Vpcs": list(vpcs)}, {})

    def answer_own_table(self, subnet, *routes):
        """Queue the route table a subnet is associated with. With no routes, there is none."""
        found = [{"RouteTableId": "rtb-example", "Routes": list(routes)}] if routes else []
        params = {"Filters": [filter_for("association.subnet-id", subnet)]}
        self.stubbed.answer("ec2", "describe_route_tables", {"RouteTables": found}, params)

    def answer_main_table(self, *routes):
        """Queue the VPC's main route table."""
        found = [{"RouteTableId": "rtb-main", "Routes": list(routes)}]
        params = {"Filters": [filter_for("vpc-id", VPC), filter_for("association.main", "true")]}
        self.stubbed.answer("ec2", "describe_route_tables", {"RouteTables": found}, params)

    def answer_groups(self, *groups):
        """Queue the security groups on a server. Each one is its ID and its inbound rules."""
        found = [{"GroupId": group, "IpPermissions": rules} for group, rules in groups]
        params = {"GroupIds": [group for group, rules in groups]}
        self.stubbed.answer("ec2", "describe_security_groups", {"SecurityGroups": found}, params)

    def answer_nat_gateway(self, **changes):
        """Queue the NAT gateway, with any settings that differ. A setting of None is left out."""
        found = {"NatGatewayId": NAT_GATEWAY, "State": "available", "SubnetId": PUBLIC_SUBNET,
                 "AvailabilityMode": "zonal"}
        found = {name: value for name, value in dict(found, **changes).items() if value is not None}
        self.stubbed.answer(
            "ec2", "describe_nat_gateways", {"NatGateways": [found]}, {"NatGatewayIds": [NAT_GATEWAY]})

    def answer_status(self, *statuses):
        """Queue what Session Manager lists for the database host."""
        found = [{"InstanceId": "i-database", "PingStatus": status} for status in statuses]
        params = {"Filters": [{"Key": "InstanceIds", "Values": ["i-database"]}]}
        self.stubbed.answer(
            "ssm", "describe_instance_information", {"InstanceInformationList": found}, params)

    def answer_page(self, **answer):
        """Stand in for the web server: return_value is its page, side_effect an error."""
        patch = mock.patch.object(aws, "get_page", **answer)
        self.addCleanup(patch.stop)
        return patch.start()

    def answer_buckets(self, *names):
        self.stubbed.answer("s3", "list_buckets", {"Buckets": [{"Name": name} for name in names]})

    def answer_bucket_tags(self, bucket, *tags):
        self.stubbed.answer("s3", "get_bucket_tagging", {"TagSet": list(tags)}, {"Bucket": bucket})

    def answer_block(self, **changes):
        """Queue the bucket's Block Public Access settings, with any that differ."""
        settings = dict.fromkeys(
            ["BlockPublicAcls", "IgnorePublicAcls", "BlockPublicPolicy", "RestrictPublicBuckets"], True)
        answer = {"PublicAccessBlockConfiguration": dict(settings, **changes)}
        self.stubbed.answer("s3", "get_public_access_block", answer, {"Bucket": BUCKET})

    # Shared by the tests

    def fresh(self, case):
        """Start one of several cases in a test, with a fresh Stubber."""
        self.stubbed.check_all_used()
        self.stubbed = StubbedAws()
        return self.subTest(case=case)

    def check(self, criterion):
        return criterion(self.stubbed.aws)

    def assert_problem(self, criterion, message, **details):
        """Run a check that must fail with exactly this note."""
        with self.assertRaises(aws.Problem) as raised:
            self.check(criterion)
        self.assertEqual(str(raised.exception), message.format(**details))

    # The needs

    def test_every_criterion_has_a_need(self):
        found = {}
        for value in vars(lab13).values():
            if hasattr(value, "criterion"):
                found[value.need] = found.get(value.need, 0) + 1
        self.assertEqual(found, {lab13.PAGE: 5, lab13.DATABASE: 6, lab13.STORAGE: 2, lab13.TAGS: 1})

    # find_server: telling the two servers apart

    def found_server(self, name):
        return lab13.find_server(self.stubbed.aws, name)["InstanceId"]

    def check_both_are_found(self):
        self.assertEqual(self.found_server(lab13.WEB_SERVER), "i-web")
        self.assertEqual(self.found_server(lab13.DATABASE_HOST), "i-database")

    def test_servers_are_found_by_name_beside_another(self):
        untagged = {"InstanceId": "i-other"}
        tagged = {"InstanceId": "i-other", "Tags": named("example")}
        for other in (untagged, tagged):
            with self.fresh(other):
                self.answer_servers(other, web_server(), database_host())
                self.check_both_are_found()

    def test_servers_are_found_by_name_without_the_tag(self):
        self.answer_servers(
            web_server(Tags=named(lab13.WEB_SERVER, tag=None)),
            database_host(Tags=named(lab13.DATABASE_HOST, tag=None)))
        self.check_both_are_found()

    def test_one_wrong_name_costs_nothing(self):
        cases = [
            (web_server(Tags=named("example")), database_host()),
            (web_server(), database_host(Tags=named("example"))),
            (web_server(), database_host(Tags=[TAG])),
        ]
        for servers in cases:
            with self.fresh(servers):
                self.answer_servers(*servers)
                self.check_both_are_found()

    def check_server_problem(self, name, message, **details):
        with self.assertRaises(aws.Problem) as raised:
            self.found_server(name)
        self.assertEqual(str(raised.exception), message.format(name=name, **details))

    def test_two_wrong_names_cannot_be_told_apart(self):
        self.answer_servers(web_server(Tags=named("one")), database_host(Tags=named("two")))
        for name in (lab13.WEB_SERVER, lab13.DATABASE_HOST):
            self.check_server_problem(name, messages.WHICH_SERVER)

    def test_one_server_with_a_wrong_name_could_be_either(self):
        self.answer_servers(web_server(Tags=named("example")))
        self.check_server_problem(lab13.WEB_SERVER, messages.WHICH_SERVER)

    def test_two_servers_left_could_each_be_the_other(self):
        self.answer_servers(web_server(), database_host(Tags=[TAG]), database_host(Tags=[TAG]))
        self.check_server_problem(lab13.DATABASE_HOST, messages.WHICH_SERVER)

    def test_a_missing_server(self):
        self.answer_servers(web_server())
        self.check_server_problem(lab13.DATABASE_HOST, messages.NO_SERVER)

    def test_two_servers_of_one_name(self):
        self.answer_servers(web_server(), web_server(), database_host())
        self.check_server_problem(lab13.WEB_SERVER, messages.MORE_SERVERS, count=2)

    # web_server_runs and database_host_runs

    RUNS = [(lab13.web_server_runs, "i-web"), (lab13.database_host_runs, "i-database")]

    def test_servers_run(self):
        for check, instance in self.RUNS:
            with self.fresh(instance):
                self.answer_servers()
                self.answer_vpcs()
                self.assertTrue(self.check(check))

    def test_servers_fail_when_stopped(self):
        stopped = {"State": {"Name": "stopped"}}
        for check, instance in self.RUNS:
            with self.fresh(instance):
                self.answer_servers(web_server(**stopped), database_host(**stopped))
                self.assert_problem(check, messages.NOT_RUNNING, instance=instance, state="stopped")

    def test_servers_fail_in_another_vpc(self):
        for check, instance in self.RUNS:
            with self.fresh(instance):
                self.answer_servers(web_server(VpcId=OTHER_VPC), database_host(VpcId=OTHER_VPC))
                self.answer_vpcs()
                self.assert_problem(
                    check, messages.OTHER_VPC, instance=instance, found=OTHER_VPC, name=lab13.VPC, wanted=VPC)

    def test_the_vpc_is_found_by_its_name_or_its_tag(self):
        for tags in (named(lab13.VPC, tag=None), named("example")):
            with self.fresh(tags):
                self.answer_servers()
                self.answer_vpcs({"VpcId": VPC, "Tags": tags})
                self.assertTrue(self.check(lab13.web_server_runs))

    def test_servers_fail_without_the_vpc(self):
        self.answer_servers()
        self.answer_vpcs({"VpcId": VPC, "Tags": named("example", tag=None)})
        self.assert_problem(lab13.web_server_runs, messages.NO_VPC, name=lab13.VPC, key=KEY, value=VALUE)

    def test_servers_fail_with_two_vpcs(self):
        self.answer_servers()
        self.answer_vpcs({"VpcId": VPC, "Tags": [TAG]}, {"VpcId": OTHER_VPC, "Tags": named(lab13.VPC, tag=None)})
        self.assert_problem(
            lab13.web_server_runs, messages.MORE_VPCS, count=2, name=lab13.VPC, key=KEY, value=VALUE)

    # web_server_has_public_address

    def test_web_address_passes(self):
        self.answer_servers()
        self.assertTrue(self.check(lab13.web_server_has_public_address))

    def test_web_address_fails_without_one(self):
        self.answer_servers(web_server(PublicIpAddress=None), database_host())
        self.assert_problem(lab13.web_server_has_public_address, messages.NO_PUBLIC_ADDRESS, instance="i-web")

    # web_subnet_routes_to_internet

    def test_internet_route_passes(self):
        self.answer_servers()
        self.answer_vpcs()
        self.answer_own_table(PUBLIC_SUBNET, LOCAL_ROUTE, INTERNET_ROUTE)
        self.assertTrue(self.check(lab13.web_subnet_routes_to_internet))

    def test_internet_route_passes_on_the_main_route_table(self):
        self.answer_servers()
        self.answer_vpcs()
        self.answer_own_table(PUBLIC_SUBNET)
        self.answer_main_table(LOCAL_ROUTE, INTERNET_ROUTE)
        self.assertTrue(self.check(lab13.web_subnet_routes_to_internet))

    def test_internet_route_fails_with_any_other_route(self):
        for route in (LOCAL_ROUTE, NAT_ROUTE, dict(INTERNET_ROUTE, State="blackhole")):
            with self.fresh(route):
                self.answer_servers()
                self.answer_vpcs()
                self.answer_own_table(PUBLIC_SUBNET, LOCAL_ROUTE, route)
                self.assert_problem(
                    lab13.web_subnet_routes_to_internet, messages.NO_INTERNET_ROUTE, subnet=PUBLIC_SUBNET)

    def test_internet_route_fails_in_another_vpc(self):
        self.answer_servers(web_server(VpcId=OTHER_VPC), database_host())
        self.answer_vpcs()
        self.assert_problem(lab13.web_subnet_routes_to_internet, messages.OTHER_VPC,
                            instance="i-web", found=OTHER_VPC, name=lab13.VPC, wanted=VPC)

    # web_server_allows_http

    def check_http(self, *rules):
        self.answer_servers()
        self.answer_groups((WEB_GROUP, list(rules)))
        return self.check(lab13.web_server_allows_http)

    def test_http_passes_with_nothing_to_remark_on(self):
        self.assertTrue(self.check_http(HTTP_RULE))
        self.assertEqual(self.stubbed.aws.remarks, [])

    def test_http_passes_with_a_remark_about_other_rules(self):
        wide = dict(rule(5000, from_group("sg-other")), ToPort=5010)
        self.assertTrue(self.check_http(HTTP_RULE, rule(22, ANYWHERE), wide))
        rules = "TCP 22 from 0.0.0.0/0, TCP 5000-5010 from sg-other"
        self.assertEqual(self.stubbed.aws.remarks, [messages.OTHER_WEB_RULES.format(rules=rules)])

    def test_http_passes_with_all_traffic(self):
        self.assertTrue(self.check_http(ALL_TRAFFIC))
        rules = messages.ALL_TRAFFIC_FROM.format(source="0.0.0.0/0")
        self.assertEqual(self.stubbed.aws.remarks, [messages.OTHER_WEB_RULES.format(rules=rules)])

    def test_http_passes_on_the_second_group(self):
        self.answer_servers(
            web_server(SecurityGroups=[{"GroupId": "sg-other"}, {"GroupId": WEB_GROUP}]), database_host())
        self.answer_groups(("sg-other", []), (WEB_GROUP, [HTTP_RULE]))
        self.assertTrue(self.check(lab13.web_server_allows_http))

    def test_http_fails_with_no_rule_for_everyone(self):
        for rules in ([], [rule(lab13.HTTP, ONE_RANGE)], [rule(443, ANYWHERE)]):
            with self.fresh(rules):
                self.assertFalse(self.check_http(*rules))

    # page_opens

    def test_page_passes(self):
        self.answer_servers()
        get_page = self.answer_page(return_value=f"<h1>{lab13.PAGE_TEXT}</h1>")
        self.assertTrue(self.check(lab13.page_opens))
        get_page.assert_called_once_with(ADDRESS)

    def test_page_fails_with_other_text(self):
        self.answer_servers()
        self.answer_page(return_value="<h1>Example</h1>")
        self.assert_problem(
            lab13.page_opens, messages.PAGE_TEXT_MISSING, url=f"http://{ADDRESS}/", text=lab13.PAGE_TEXT)

    def test_page_fails_when_it_does_not_load(self):
        self.answer_servers()
        self.answer_page(side_effect=TimeoutError("timed out"))
        self.assert_problem(lab13.page_opens, messages.PAGE_DID_NOT_LOAD, url=f"http://{ADDRESS}/")

    # database_host_has_no_public_address

    def test_no_address_passes(self):
        self.answer_servers()
        self.assertTrue(self.check(lab13.database_host_has_no_public_address))

    def test_no_address_fails_with_one(self):
        self.answer_servers(web_server(), database_host(PublicIpAddress=ADDRESS))
        self.assert_problem(lab13.database_host_has_no_public_address, messages.HAS_PUBLIC_ADDRESS,
                            instance="i-database", address=ADDRESS)

    # database_host_allows_only_web_server

    def answer_database_rules(self, *rules):
        self.answer_servers()
        self.answer_groups((DATABASE_GROUP, list(rules)))

    def test_database_rule_passes(self):
        self.answer_database_rules(DATABASE_RULE)
        self.assertTrue(self.check(lab13.database_host_allows_only_web_server))

    def test_database_rule_fails_with_any_other_rules(self):
        port = lab13.DATABASE_PORT
        cases = [
            [],
            [DATABASE_RULE, rule(22, ANYWHERE)],
            [rule(port, from_group(WEB_GROUP, "sg-other"))],
            [rule(port, from_group(DATABASE_GROUP))],
            [rule(port, ANYWHERE)],
            [rule(port + 1, from_group(WEB_GROUP))],
            [dict(DATABASE_RULE, IpProtocol="udp")],
            [dict(DATABASE_RULE, FromPort=0)],
            [{"IpProtocol": "-1", **from_group(WEB_GROUP)}],
        ]
        for rules in cases:
            with self.fresh(rules):
                self.answer_database_rules(*rules)
                self.assert_problem(
                    lab13.database_host_allows_only_web_server, messages.NOT_ONLY_DATABASE_RULE, port=port)

    def test_database_rule_fails_with_a_second_group(self):
        self.answer_servers(
            web_server(), database_host(SecurityGroups=[{"GroupId": DATABASE_GROUP}, {"GroupId": "sg-other"}]))
        self.answer_groups((DATABASE_GROUP, [DATABASE_RULE]), ("sg-other", [HTTP_RULE]))
        self.assert_problem(lab13.database_host_allows_only_web_server, messages.NOT_ONLY_DATABASE_RULE,
                            port=lab13.DATABASE_PORT)

    # database_host_is_online

    def test_online_passes(self):
        self.answer_servers()
        self.answer_status("Online")
        self.assertTrue(self.check(lab13.database_host_is_online))

    def test_online_fails_otherwise(self):
        for statuses in ([], ["ConnectionLost"]):
            with self.fresh(statuses):
                self.answer_servers()
                self.answer_status(*statuses)
                self.assert_problem(lab13.database_host_is_online, messages.NOT_ONLINE, instance="i-database")

    # database_subnet_routes_to_nat

    def test_nat_route_passes(self):
        self.answer_servers()
        self.answer_own_table(PRIVATE_SUBNET, LOCAL_ROUTE, NAT_ROUTE)
        self.assertTrue(self.check(lab13.database_subnet_routes_to_nat))

    def test_nat_route_fails_with_any_other_route(self):
        narrow = dict(NAT_ROUTE, DestinationCidrBlock="203.0.113.0/24")
        for route in (LOCAL_ROUTE, INTERNET_ROUTE, narrow, dict(NAT_ROUTE, State="blackhole")):
            with self.fresh(route):
                self.answer_servers()
                self.answer_own_table(PRIVATE_SUBNET, LOCAL_ROUTE, route)
                self.assert_problem(
                    lab13.database_subnet_routes_to_nat, messages.NO_WAY_OUT, subnet=PRIVATE_SUBNET)

    # nat_gateway_is_public

    def answer_nat(self, **changes):
        self.answer_servers()
        self.answer_own_table(PRIVATE_SUBNET, LOCAL_ROUTE, NAT_ROUTE)
        self.answer_nat_gateway(**changes)

    def test_nat_gateway_passes(self):
        self.answer_nat()
        self.assertTrue(self.check(lab13.nat_gateway_is_public))

    def test_nat_gateway_fails_with_any_other_setting(self):
        cases = [
            {"State": "pending"},
            {"SubnetId": PRIVATE_SUBNET},
            {"AvailabilityMode": "regional", "SubnetId": None},
        ]
        for changes in cases:
            with self.fresh(changes):
                self.answer_nat(**changes)
                self.assert_problem(lab13.nat_gateway_is_public, messages.OTHER_NAT_GATEWAY,
                                    nat_gateway=NAT_GATEWAY, subnet=PUBLIC_SUBNET)

    def test_nat_gateway_fails_without_a_route_to_it(self):
        self.answer_servers()
        self.answer_own_table(PRIVATE_SUBNET, LOCAL_ROUTE)
        self.assert_problem(lab13.nat_gateway_is_public, messages.NO_WAY_OUT, subnet=PRIVATE_SUBNET)

    # bucket_exists

    def test_bucket_passes_by_its_name(self):
        self.answer_buckets("example", BUCKET)
        self.answer_bucket_tags("example", WRONG_TAG)
        self.assertTrue(self.check(lab13.bucket_exists))

    def test_bucket_passes_by_its_tag(self):
        self.answer_buckets("example")
        self.answer_bucket_tags("example", TAG)
        self.assertTrue(self.check(lab13.bucket_exists))

    def test_bucket_fails_without_one(self):
        self.answer_buckets("example")
        self.stubbed.refuse("s3", "get_bucket_tagging", code="NoSuchTagSet")
        self.assert_problem(
            lab13.bucket_exists, messages.NO_BUCKET, start=lab13.BUCKET_START, key=KEY, value=VALUE)

    def test_bucket_fails_with_two(self):
        self.answer_buckets(BUCKET, "example")
        self.answer_bucket_tags("example", TAG)
        self.assert_problem(
            lab13.bucket_exists, messages.MORE_BUCKETS, count=2, start=lab13.BUCKET_START, key=KEY, value=VALUE)

    # bucket_is_private

    def test_private_passes(self):
        self.answer_buckets(BUCKET)
        self.answer_block()
        self.assertTrue(self.check(lab13.bucket_is_private))

    def test_private_fails_with_one_setting_off(self):
        for setting in ("BlockPublicAcls", "IgnorePublicAcls", "BlockPublicPolicy", "RestrictPublicBuckets"):
            with self.fresh(setting):
                self.answer_buckets(BUCKET)
                self.answer_block(**{setting: False})
                self.assert_problem(lab13.bucket_is_private, messages.NOT_BLOCKED, bucket=BUCKET)

    def test_private_fails_with_no_settings(self):
        self.answer_buckets(BUCKET)
        self.stubbed.refuse("s3", "get_public_access_block", code="NoSuchPublicAccessBlockConfiguration")
        self.assert_problem(lab13.bucket_is_private, messages.NOT_BLOCKED, bucket=BUCKET)

    def test_private_settings_that_cannot_be_read_are_an_error(self):
        self.answer_buckets(BUCKET)
        self.stubbed.refuse("s3", "get_public_access_block", code="AccessDenied")
        with self.assertRaises(aws.AwsError):
            self.check(lab13.bucket_is_private)

    # everything_has_the_tag

    EVERYTHING = [
        VPC, "igw-example", "rtb-example", "sg-example", "i-example", "nat-example",
        "vol-example", "eipalloc-example", "subnet-example", BUCKET,
    ]

    def answer_everything(self, untagged=None):
        """Queue one of everything a person builds, plus what AWS makes. One may lack the tag."""

        def tags(name):
            return [WRONG_TAG] if name == untagged else [TAG]

        in_vpc = filter_for("vpc-id", VPC)
        self.answer_vpcs({"VpcId": VPC, "Tags": [{"Key": "Name", "Value": lab13.VPC}, *tags(VPC)]})
        answers = [
            ("internet_gateways", {"InternetGateways": [
                {"InternetGatewayId": "igw-example", "Tags": tags("igw-example")}]},
             {"Filters": [filter_for("attachment.vpc-id", VPC)]}),
            ("route_tables", {"RouteTables": [
                {"RouteTableId": "rtb-main", "Associations": [{"Main": True}], "Tags": []},
                {"RouteTableId": "rtb-example", "Associations": [{"Main": False}], "Tags": tags("rtb-example")}]},
             {"Filters": [in_vpc]}),
            ("security_groups", {"SecurityGroups": [
                {"GroupId": "sg-default", "GroupName": "default"},  # it has no tags
                {"GroupId": "sg-example", "GroupName": "example", "Tags": tags("sg-example")}]},
             {"Filters": [in_vpc]}),
            ("instances", {"Reservations": [{"Instances": [
                {"InstanceId": "i-example", "Tags": tags("i-example")}]}]},
             {"Filters": [in_vpc, filter_for("instance-state-name", *aws.LIVE_STATES)]}),
            ("nat_gateways", {"NatGateways": [
                {"NatGatewayId": "nat-example", "Tags": tags("nat-example"),
                 "NatGatewayAddresses": [{"AllocationId": "eipalloc-example"}]}]},
             {"Filter": [in_vpc, filter_for("state", *aws.LIVE_NAT_STATES)]}),
            ("volumes", {"Volumes": [{"VolumeId": "vol-example", "Tags": tags("vol-example")}]},
             {"Filters": [filter_for("attachment.instance-id", "i-example")]}),
            ("addresses", {"Addresses": [{"AllocationId": "eipalloc-example", "Tags": tags("eipalloc-example")}]},
             {"AllocationIds": ["eipalloc-example"]}),
            ("subnets", {"Subnets": [{"SubnetId": "subnet-example", "Tags": tags("subnet-example")}]},
             {"Filters": [in_vpc]}),
        ]
        for name, found, params in answers:
            self.stubbed.answer("ec2", f"describe_{name}", found, params)
        self.answer_buckets(BUCKET)
        self.answer_bucket_tags(BUCKET, *tags(BUCKET))

    def test_tag_passes(self):
        self.answer_everything()
        self.assertTrue(self.check(lab13.everything_has_the_tag))

    def test_tag_fails_when_any_one_resource_lacks_it(self):
        for name in self.EVERYTHING:
            with self.fresh(name):
                self.answer_everything(untagged=name)
                self.assert_problem(
                    lab13.everything_has_the_tag, messages.NOT_TAGGED, key=KEY, value=VALUE, resources=name)

    def answer_empty_vpc(self):
        """Queue a VPC with nothing in it. There is no server or NAT gateway to ask more about."""
        self.answer_vpcs()
        for name, key in [
            ("internet_gateways", "InternetGateways"), ("route_tables", "RouteTables"),
            ("security_groups", "SecurityGroups"), ("instances", "Reservations"),
            ("nat_gateways", "NatGateways"), ("subnets", "Subnets"),
        ]:
            self.stubbed.answer("ec2", f"describe_{name}", {key: []})

    def test_tag_reads_a_build_with_no_servers(self):
        self.answer_empty_vpc()
        self.answer_buckets(BUCKET)
        self.answer_bucket_tags(BUCKET, TAG)
        self.assertTrue(self.check(lab13.everything_has_the_tag))

    def test_tag_fails_without_the_bucket(self):
        self.answer_empty_vpc()
        self.answer_buckets()
        self.assert_problem(lab13.everything_has_the_tag, messages.NO_BUCKET,
                            start=lab13.BUCKET_START, key=KEY, value=VALUE)

    def test_tag_fails_without_the_vpc(self):
        self.answer_vpcs({"VpcId": "vpc-default"})
        self.assert_problem(
            lab13.everything_has_the_tag, messages.NO_VPC, name=lab13.VPC, key=KEY, value=VALUE)

    # The commands the report shows

    def test_the_command_for_session_manager(self):
        self.answer_servers()
        self.answer_status("Online")
        self.check(lab13.database_host_is_online)
        self.assertEqual(self.stubbed.aws.calls[-1].cli,
                         "aws ssm describe-instance-information --filters Key=InstanceIds,Values=i-database")


if __name__ == "__main__":
    unittest.main()
