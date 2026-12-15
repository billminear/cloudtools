"""Tests for labs/final.py: a passing and a failing test for every criterion.

Every AWS answer and web page here is made up.
"""

import unittest
from unittest import mock

from helpers import StubbedAws  # first: it sets the import path

import aws
import cg
import messages
from labs import final

RUN = {
    "version": "2020.01.01 (abc1234)",
    "name": messages.FINAL_NAME,
    "command": "cg final",
    "tickets": final.TICKETS,
    "account": "123456789012",
    "arn": "arn:aws:iam::123456789012:user/example",
    "time": "2020-01-01 00:00 UTC",
    "remarks": [],
}

VPC = "vpc-example"
OTHER_VPC = "vpc-other"
PUBLIC_SUBNET = "subnet-public"
PRIVATE_SUBNET = "subnet-private"
WEB_GROUP = "sg-web"
DATABASE_GROUP = "sg-database"
NAT_GATEWAY = "nat-example"
BUCKET = f"{final.BUCKET_START}example"
ADDRESS = "203.0.113.10"  # an address reserved for examples

KEY, VALUE = final.TAG
TAG = {"Key": KEY, "Value": VALUE}
WRONG_TAG = {"Key": KEY, "Value": "example"}

ROOT_DEVICE = "/dev/xvda"
ROOT_VOLUME = "vol-root"
EXTRA_DEVICE = "/dev/sdf"
EXTRA_VOLUME = "vol-extra"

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


HTTP_RULE = rule(final.HTTP, ANYWHERE)
DATABASE_RULE = rule(final.DATABASE_PORT, from_group(WEB_GROUP))


def named(name, tag=TAG):
    """Make a resource's tags: its name, and the ticket's tag unless it is None."""
    return [{"Key": "Name", "Value": name}] + ([tag] if tag else [])


def remark(kind, resource, name):
    """The remark for a resource whose name differs."""
    return messages.OTHER_NAME.format(kind=kind, resource=resource, name=name)


def attached(device, volume):
    """Make one of an EC2 instance's block device mappings."""
    return {"DeviceName": device, "Ebs": {"VolumeId": volume}}


def web_server(**changes):
    """Make the right web server, with any settings that differ. A setting of None is left out."""
    server = {
        "InstanceId": "i-web",
        "State": {"Name": "running"},
        "VpcId": VPC,
        "SubnetId": PUBLIC_SUBNET,
        "PublicIpAddress": ADDRESS,
        "SecurityGroups": [{"GroupId": WEB_GROUP}],
        "Tags": named(final.WEB_SERVER),
        "RootDeviceName": ROOT_DEVICE,
        "BlockDeviceMappings": [attached(ROOT_DEVICE, ROOT_VOLUME)],
    }
    return {name: value for name, value in dict(server, **changes).items() if value is not None}


def public_subnet(**changes):
    """Make the right public subnet, with any settings that differ."""
    subnet = {"SubnetId": PUBLIC_SUBNET, "VpcId": VPC, "Tags": named(final.PUBLIC_SUBNET)}
    return dict(subnet, **changes)


def private_subnet(**changes):
    """Make the right private subnet, with any settings that differ."""
    subnet = {"SubnetId": PRIVATE_SUBNET, "VpcId": VPC, "Tags": named(final.PRIVATE_SUBNET)}
    return dict(subnet, **changes)


def database_host(**changes):
    """Make the right database host, with any settings that differ."""
    server = {
        "InstanceId": "i-database",
        "State": {"Name": "running"},
        "VpcId": VPC,
        "SubnetId": PRIVATE_SUBNET,
        "SecurityGroups": [{"GroupId": DATABASE_GROUP}],
        "Tags": named(final.DATABASE_HOST),
    }
    return dict(server, **changes)


class FinalTest(unittest.TestCase):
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
        vpcs = vpcs or (default, {"VpcId": VPC, "Tags": named(final.VPC)})
        self.stubbed.answer("ec2", "describe_vpcs", {"Vpcs": list(vpcs)}, {})

    def answer_subnets(self, *subnets):
        """Queue every subnet in sales-vpc. With none given, both right subnets."""
        subnets = subnets or (public_subnet(), private_subnet())
        params = {"Filters": [filter_for("vpc-id", VPC)]}
        self.stubbed.answer("ec2", "describe_subnets", {"Subnets": list(subnets)}, params)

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

    def answer_block(self, bucket=BUCKET, **changes):
        """Queue the bucket's Block Public Access settings, with any that differ."""
        settings = dict.fromkeys(
            ["BlockPublicAcls", "IgnorePublicAcls", "BlockPublicPolicy", "RestrictPublicBuckets"], True)
        answer = {"PublicAccessBlockConfiguration": dict(settings, **changes)}
        self.stubbed.answer("s3", "get_public_access_block", answer, {"Bucket": bucket})

    def answer_versioning(self, bucket=BUCKET, **answer):
        """Queue the bucket's Versioning answer. With no Status given, it was never turned on."""
        self.stubbed.answer("s3", "get_bucket_versioning", answer, {"Bucket": bucket})

    def answer_snapshots(self, volume=ROOT_VOLUME, *states):
        """Queue the tagged snapshots of a volume, one for each state given."""
        found = [{"SnapshotId": f"snap-{number}", "State": state} for number, state in enumerate(states)]
        params = {
            "OwnerIds": ["self"],
            "Filters": [filter_for("volume-id", volume), filter_for(f"tag:{KEY}", VALUE)],
        }
        self.stubbed.answer("ec2", "describe_snapshots", {"Snapshots": found}, params)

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

    # The criteria

    def main_checks(self):
        return [check for check in cg.criteria(final) if not check.bonus]

    def bonus_checks(self):
        return [check for check in cg.criteria(final) if check.bonus]

    def test_there_are_thirteen_main_criteria_and_no_needs(self):
        checks = self.main_checks()
        self.assertEqual(len(checks), 13)
        self.assertEqual([check.need for check in cg.criteria(final)], [None] * 15)

    def test_every_main_criterion_counts_the_same(self):
        checks = self.main_checks()
        results = [cg.Result(check.criterion, number < 6, need=check.need) for number, check in enumerate(checks)]
        self.assertEqual(list(cg.by_need(results)), [None])
        self.assertEqual(cg.score(results), 4.6)  # 6 of 13

    def test_the_two_bonus_criteria_come_after_the_main_ones(self):
        checks = cg.criteria(final)
        self.assertEqual([check.bonus for check in checks], [False] * 13 + [True] * 2)
        self.assertEqual(
            [check.criterion for check in checks[13:]],
            ["Bucket Versioning is on for the bucket.",
             "A snapshot of the web server's volume carries the tag team = sales."])

    def test_the_main_criteria_follow_the_tickets_of_the_sheet(self):
        self.assertEqual([check.criterion for check in self.main_checks()], [
            "The public subnet of sales-vpc routes 0.0.0.0/0 to the internet gateway.",
            "The private subnet of sales-vpc routes 0.0.0.0/0 to a NAT gateway.",
            "The NAT gateway is a zonal NAT gateway in the public subnet.",
            "The web server runs in sales-vpc.",
            "The web server has a public IPv4 address.",
            "The web server's security group allows HTTP from any address.",
            "Anyone can open the Request a Quote page over HTTP at the web server's public address.",
            "The database host runs in sales-vpc.",
            "The database host has no public IPv4 address.",
            "The database host's security group allows only MySQL, TCP port 3306, from the web server's security group.",
            "The database host is online in Session Manager.",
            "The bucket for the Sales team's files exists.",
            "All four Block Public Access settings are on for the bucket.",
        ])

    def test_the_bonus_criteria_are_graded_and_never_left_to_the_instructor(self):
        for check in self.bonus_checks():
            with self.subTest(criterion=check.criterion):
                self.assertFalse(check.instructor)

    def test_the_tickets_include_the_bonus_ticket(self):
        self.assertEqual(final.TICKETS, "CLOUD-F1, CLOUD-F2, CLOUD-F3, CLOUD-F4, CLOUD-F5")

    # The score with the bonus, as cg prints it

    def graded(self, met, bonus_met):
        """Grade made-up results: this many main criteria met, and this many bonus criteria met."""
        results = [
            cg.Result(check.criterion, number < met, bonus=False) for number, check in enumerate(self.main_checks())]
        results += [
            cg.Result(check.criterion, number < bonus_met, bonus=True)
            for number, check in enumerate(self.bonus_checks())]
        return results

    def total(self, met, bonus_met):
        """Return the base score, the bonus points, the screen's last three lines, and the total."""
        results = self.graded(met, bonus_met)
        run = dict(RUN, bonus_points=final.BONUS_POINTS)
        base = cg.score([result for result in results if not result.bonus])
        bonus = cg.bonus_points([result for result in results if result.bonus], final.BONUS_POINTS)
        return base, bonus, cg.screen(run, results).split("\n")[-3:], round(base + bonus, 1)

    def test_all_thirteen_and_both_bonus_criteria_score_over_ten(self):
        base, bonus, last_lines, total = self.total(13, 2)
        self.assertEqual((base, bonus, total), (10.0, 1.0, 11.0))
        self.assertEqual(last_lines[0], "  " + messages.SCORE.format(
            score="10.0", bar=cg.score_bar(10.0), met=13, graded=13))
        self.assertEqual(last_lines[1], "  " + messages.BONUS.format(points=1.0, met=2, count=2))
        self.assertEqual(last_lines[2], "  " + messages.TOTAL.format(total=11.0))

    def test_all_thirteen_and_no_bonus_criteria_score_ten(self):
        base, bonus, last_lines, total = self.total(13, 0)
        self.assertEqual((base, bonus, total), (10.0, 0.0, 10.0))
        self.assertEqual(last_lines[1], "  " + messages.BONUS.format(points=0.0, met=0, count=2))
        self.assertEqual(last_lines[2], "  " + messages.TOTAL.format(total=10.0))

    def test_six_of_thirteen_and_one_bonus_criterion(self):
        base, bonus, last_lines, total = self.total(6, 1)
        self.assertEqual((base, bonus, total), (4.6, 0.5, 5.1))
        self.assertEqual(last_lines[0], "  " + messages.SCORE.format(
            score="4.6", bar=cg.score_bar(4.6), met=6, graded=13))
        self.assertEqual(last_lines[1], "  " + messages.BONUS.format(points=0.5, met=1, count=2))
        self.assertEqual(last_lines[2], "  " + messages.TOTAL.format(total=5.1))

    # find_server: telling the two servers apart

    def found_server(self, name):
        return final.find_server(self.stubbed.aws, name)["InstanceId"]

    def check_both_are_found(self):
        self.assertEqual(self.found_server(final.WEB_SERVER), "i-web")
        self.assertEqual(self.found_server(final.DATABASE_HOST), "i-database")

    def test_servers_are_found_by_name_beside_another(self):
        untagged = {"InstanceId": "i-other"}
        tagged = {"InstanceId": "i-other", "Tags": named("example")}
        for other in (untagged, tagged):
            with self.fresh(other):
                self.answer_servers(other, web_server(), database_host())
                self.check_both_are_found()

    def test_servers_are_found_by_name_without_the_tag(self):
        self.answer_servers(
            web_server(Tags=named(final.WEB_SERVER, tag=None)),
            database_host(Tags=named(final.DATABASE_HOST, tag=None)))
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
        for name in (final.WEB_SERVER, final.DATABASE_HOST):
            self.check_server_problem(name, messages.WHICH_SERVER)

    def test_one_server_with_a_wrong_name_could_be_either(self):
        self.answer_servers(web_server(Tags=named("example")))
        self.check_server_problem(final.WEB_SERVER, messages.WHICH_SERVER)

    def test_two_servers_left_could_each_be_the_other(self):
        self.answer_servers(web_server(), database_host(Tags=[TAG]), database_host(Tags=[TAG]))
        self.check_server_problem(final.DATABASE_HOST, messages.WHICH_SERVER)

    def test_a_missing_server(self):
        self.answer_servers(web_server())
        self.check_server_problem(final.DATABASE_HOST, messages.NO_SERVER)

    def test_no_server_at_all(self):
        params = {"Filters": [filter_for("instance-state-name", *aws.LIVE_STATES)]}
        self.stubbed.answer("ec2", "describe_instances", {"Reservations": []}, params)
        for name in (final.WEB_SERVER, final.DATABASE_HOST):
            self.check_server_problem(
                name, messages.NONE_FOUND_OR_NAMED, kind=messages.EC2_INSTANCE, key=KEY, value=VALUE)

    def test_no_server_has_the_tag_or_a_name(self):
        self.answer_servers(web_server(Tags=named("example", tag=None)))
        for name in (final.WEB_SERVER, final.DATABASE_HOST):
            self.check_server_problem(
                name, messages.NONE_FOUND_OR_NAMED, kind=messages.EC2_INSTANCE, key=KEY, value=VALUE)

    def test_a_server_with_the_wrong_name_gets_a_remark(self):
        for wrong, right in ((web_server, final.WEB_SERVER), (database_host, final.DATABASE_HOST)):
            with self.fresh(right):
                other = database_host() if wrong is web_server else web_server()
                self.answer_servers(wrong(Tags=named("example")), other)
                instance = wrong()["InstanceId"]
                self.assertEqual(self.found_server(right), instance)
                self.assertEqual(self.stubbed.aws.remarks, [remark(messages.EC2_INSTANCE, instance, right)])

    def test_servers_with_the_right_names_get_no_remark(self):
        self.answer_servers()
        self.check_both_are_found()
        self.assertEqual(self.stubbed.aws.remarks, [])

    def test_the_server_remark_is_added_once(self):
        self.answer_servers(web_server(Tags=named("example")), database_host())  # Aws asks once, then remembers
        self.assertTrue(self.check(final.web_server_has_public_address))
        self.assertTrue(self.check(final.web_server_has_public_address))
        self.assertEqual(self.stubbed.aws.remarks, [remark(messages.EC2_INSTANCE, "i-web", final.WEB_SERVER)])

    def test_two_servers_of_one_name(self):
        self.answer_servers(web_server(), web_server(), database_host())
        self.check_server_problem(final.WEB_SERVER, messages.MORE_SERVERS, count=2)

    # find_subnet: telling the two subnets apart

    def found_subnet(self, name):
        return final.find_subnet(self.stubbed.aws, name)["SubnetId"]

    def check_both_subnets_are_found(self):
        self.assertEqual(self.found_subnet(final.PUBLIC_SUBNET), PUBLIC_SUBNET)
        self.assertEqual(self.found_subnet(final.PRIVATE_SUBNET), PRIVATE_SUBNET)

    def test_subnets_are_found_by_name_beside_another(self):
        untagged = {"SubnetId": "subnet-other", "VpcId": VPC}
        tagged = {"SubnetId": "subnet-other", "VpcId": VPC, "Tags": named("example")}
        for other in (untagged, tagged):
            with self.fresh(other):
                self.answer_vpcs()
                self.answer_subnets(other, public_subnet(), private_subnet())
                self.check_both_subnets_are_found()

    def test_subnets_are_found_by_name_without_the_tag(self):
        self.answer_vpcs()
        self.answer_subnets(
            public_subnet(Tags=named(final.PUBLIC_SUBNET, tag=None)),
            private_subnet(Tags=named(final.PRIVATE_SUBNET, tag=None)))
        self.check_both_subnets_are_found()

    def test_one_wrong_subnet_name_costs_nothing(self):
        cases = [
            (public_subnet(Tags=named("example")), private_subnet()),
            (public_subnet(), private_subnet(Tags=named("example"))),
            (public_subnet(), private_subnet(Tags=[TAG])),
        ]
        for subnets in cases:
            with self.fresh(subnets):
                self.answer_vpcs()
                self.answer_subnets(*subnets)
                self.check_both_subnets_are_found()

    def check_subnet_problem(self, name, message, **details):
        with self.assertRaises(aws.Problem) as raised:
            self.found_subnet(name)
        self.assertEqual(str(raised.exception), message.format(name=name, **details))

    def test_two_wrong_subnet_names_cannot_be_told_apart(self):
        self.answer_vpcs()
        self.answer_subnets(public_subnet(Tags=named("one")), private_subnet(Tags=named("two")))
        for name in (final.PUBLIC_SUBNET, final.PRIVATE_SUBNET):
            self.check_subnet_problem(name, messages.WHICH_SUBNET)

    def test_one_subnet_with_a_wrong_name_could_be_either(self):
        self.answer_vpcs()
        self.answer_subnets(public_subnet(Tags=named("example")))
        self.check_subnet_problem(final.PUBLIC_SUBNET, messages.WHICH_SUBNET)

    def test_two_subnets_left_could_each_be_the_other(self):
        self.answer_vpcs()
        self.answer_subnets(public_subnet(), private_subnet(Tags=[TAG]), private_subnet(Tags=[TAG]))
        self.check_subnet_problem(final.PRIVATE_SUBNET, messages.WHICH_SUBNET)

    def test_a_missing_subnet(self):
        self.answer_vpcs()
        self.answer_subnets(public_subnet())
        self.check_subnet_problem(final.PRIVATE_SUBNET, messages.NO_SUBNET)

    def test_no_subnet_at_all(self):
        self.answer_vpcs()
        self.answer_subnets({"SubnetId": "subnet-other", "VpcId": VPC, "Tags": named("example", tag=None)})
        for name in (final.PUBLIC_SUBNET, final.PRIVATE_SUBNET):
            self.check_subnet_problem(
                name, messages.NONE_FOUND_OR_NAMED, kind=messages.SUBNET, key=KEY, value=VALUE)

    def test_a_subnet_with_the_wrong_name_gets_a_remark(self):
        for wrong, right in ((public_subnet, final.PUBLIC_SUBNET), (private_subnet, final.PRIVATE_SUBNET)):
            with self.fresh(right):
                other = private_subnet() if wrong is public_subnet else public_subnet()
                self.answer_vpcs()
                self.answer_subnets(wrong(Tags=named("example")), other)
                subnet = wrong()["SubnetId"]
                self.assertEqual(self.found_subnet(right), subnet)
                self.assertEqual(self.stubbed.aws.remarks, [remark(messages.SUBNET, subnet, right)])

    def test_subnets_with_the_right_names_get_no_remark(self):
        self.answer_vpcs()
        self.answer_subnets()
        self.check_both_subnets_are_found()
        self.assertEqual(self.stubbed.aws.remarks, [])

    def test_the_subnet_remark_is_added_once(self):
        self.answer_vpcs()
        self.answer_subnets(public_subnet(Tags=named("example")), private_subnet())  # Aws asks once, then remembers
        self.answer_own_table(PUBLIC_SUBNET, LOCAL_ROUTE, INTERNET_ROUTE)
        self.assertTrue(self.check(final.public_subnet_routes_to_internet))
        self.assertTrue(self.check(final.public_subnet_routes_to_internet))
        self.assertEqual(self.stubbed.aws.remarks, [remark(messages.SUBNET, PUBLIC_SUBNET, final.PUBLIC_SUBNET)])

    def test_two_subnets_of_one_name(self):
        self.answer_vpcs()
        self.answer_subnets(public_subnet(), public_subnet(), private_subnet())
        self.check_subnet_problem(final.PUBLIC_SUBNET, messages.MORE_SUBNETS, count=2)

    def test_subnets_are_looked_for_only_in_sales_vpc(self):
        self.answer_vpcs({"VpcId": VPC, "Tags": named("example", tag=None)})
        self.assert_problem(
            final.public_subnet_routes_to_internet, messages.NO_VPC, name=final.VPC, key=KEY, value=VALUE)

    # web_server_runs and database_host_runs

    RUNS = [(final.web_server_runs, "i-web"), (final.database_host_runs, "i-database")]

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
                    check, messages.OTHER_VPC, instance=instance, found=OTHER_VPC, name=final.VPC, wanted=VPC)

    def test_the_vpc_is_found_by_its_name_or_its_tag(self):
        for tags in (named(final.VPC, tag=None), named("example")):
            with self.fresh(tags):
                self.answer_servers()
                self.answer_vpcs({"VpcId": VPC, "Tags": tags})
                self.assertTrue(self.check(final.web_server_runs))

    def test_a_vpc_with_the_wrong_name_gets_a_remark(self):
        self.answer_servers()
        self.answer_vpcs({"VpcId": VPC, "Tags": named("example")})
        self.assertTrue(self.check(final.web_server_runs))
        self.assertEqual(self.stubbed.aws.remarks, [remark(messages.VPC, VPC, final.VPC)])

    def test_a_vpc_with_the_right_name_gets_no_remark(self):
        for tags in (named(final.VPC), named(final.VPC, tag=None)):
            with self.fresh(tags):
                self.answer_servers()
                self.answer_vpcs({"VpcId": VPC, "Tags": tags})
                self.assertTrue(self.check(final.web_server_runs))
                self.assertEqual(self.stubbed.aws.remarks, [])

    def test_the_vpc_remark_is_added_once(self):
        self.answer_servers()
        self.answer_vpcs({"VpcId": VPC, "Tags": named("example")})
        self.assertTrue(self.check(final.web_server_runs))
        self.assertTrue(self.check(final.database_host_runs))
        self.assertEqual(self.stubbed.aws.remarks, [remark(messages.VPC, VPC, final.VPC)])

    def test_servers_fail_without_the_vpc(self):
        self.answer_servers()
        self.answer_vpcs({"VpcId": VPC, "Tags": named("example", tag=None)})
        self.assert_problem(final.web_server_runs, messages.NO_VPC, name=final.VPC, key=KEY, value=VALUE)

    def test_servers_fail_with_two_vpcs(self):
        self.answer_servers()
        self.answer_vpcs({"VpcId": VPC, "Tags": [TAG]}, {"VpcId": OTHER_VPC, "Tags": named(final.VPC, tag=None)})
        self.assert_problem(
            final.web_server_runs, messages.MORE_VPCS, count=2, name=final.VPC, key=KEY, value=VALUE)

    # web_server_has_public_address

    def test_web_address_passes(self):
        self.answer_servers()
        self.assertTrue(self.check(final.web_server_has_public_address))

    def test_web_address_fails_without_one(self):
        self.answer_servers(web_server(PublicIpAddress=None), database_host())
        self.assert_problem(final.web_server_has_public_address, messages.NO_PUBLIC_ADDRESS, instance="i-web")

    # public_subnet_routes_to_internet

    def test_internet_route_passes(self):
        self.answer_vpcs()
        self.answer_subnets()
        self.answer_own_table(PUBLIC_SUBNET, LOCAL_ROUTE, INTERNET_ROUTE)
        self.assertTrue(self.check(final.public_subnet_routes_to_internet))

    def test_internet_route_passes_on_the_main_route_table(self):
        self.answer_vpcs()
        self.answer_subnets()
        self.answer_own_table(PUBLIC_SUBNET)
        self.answer_main_table(LOCAL_ROUTE, INTERNET_ROUTE)
        self.assertTrue(self.check(final.public_subnet_routes_to_internet))

    def test_internet_route_fails_with_any_other_route(self):
        for route in (LOCAL_ROUTE, NAT_ROUTE, dict(INTERNET_ROUTE, State="blackhole")):
            with self.fresh(route):
                self.answer_vpcs()
                self.answer_subnets()
                self.answer_own_table(PUBLIC_SUBNET, LOCAL_ROUTE, route)
                self.assert_problem(
                    final.public_subnet_routes_to_internet, messages.NO_INTERNET_ROUTE, subnet=PUBLIC_SUBNET)

    def test_internet_route_fails_without_the_public_subnet(self):
        self.answer_vpcs()
        self.answer_subnets(private_subnet())
        self.assert_problem(final.public_subnet_routes_to_internet, messages.NO_SUBNET, name=final.PUBLIC_SUBNET)

    # web_server_allows_http

    def check_http(self, *rules):
        self.answer_servers()
        self.answer_groups((WEB_GROUP, list(rules)))
        return self.check(final.web_server_allows_http)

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
        self.assertTrue(self.check(final.web_server_allows_http))

    def test_http_fails_with_no_rule_for_everyone(self):
        for rules in ([], [rule(final.HTTP, ONE_RANGE)], [rule(443, ANYWHERE)]):
            with self.fresh(rules):
                self.assertFalse(self.check_http(*rules))

    # page_opens

    def test_page_passes(self):
        self.answer_servers()
        get_page = self.answer_page(return_value=f"<h1>{final.PAGE_TEXT}</h1>")
        self.assertTrue(self.check(final.page_opens))
        get_page.assert_called_once_with(ADDRESS)

    def test_page_fails_with_other_text(self):
        self.answer_servers()
        self.answer_page(return_value="<h1>Example</h1>")
        self.assert_problem(
            final.page_opens, messages.PAGE_TEXT_MISSING, url=f"http://{ADDRESS}/", text=final.PAGE_TEXT)

    def test_page_fails_when_it_does_not_load(self):
        self.answer_servers()
        self.answer_page(side_effect=TimeoutError("timed out"))
        self.assert_problem(final.page_opens, messages.PAGE_DID_NOT_LOAD, url=f"http://{ADDRESS}/")

    # database_host_has_no_public_address

    def test_no_address_passes(self):
        self.answer_servers()
        self.assertTrue(self.check(final.database_host_has_no_public_address))

    def test_no_address_fails_with_one(self):
        self.answer_servers(web_server(), database_host(PublicIpAddress=ADDRESS))
        self.assert_problem(final.database_host_has_no_public_address, messages.HAS_PUBLIC_ADDRESS,
                            instance="i-database", address=ADDRESS)

    # database_host_allows_only_web_server

    def answer_database_rules(self, *rules):
        self.answer_servers()
        self.answer_groups((DATABASE_GROUP, list(rules)))

    def test_database_rule_passes(self):
        self.answer_database_rules(DATABASE_RULE)
        self.assertTrue(self.check(final.database_host_allows_only_web_server))

    def test_database_rule_fails_with_any_other_rules(self):
        port = final.DATABASE_PORT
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
                    final.database_host_allows_only_web_server, messages.NOT_ONLY_DATABASE_RULE, port=port)

    def test_database_rule_fails_with_a_second_group(self):
        self.answer_servers(
            web_server(), database_host(SecurityGroups=[{"GroupId": DATABASE_GROUP}, {"GroupId": "sg-other"}]))
        self.answer_groups((DATABASE_GROUP, [DATABASE_RULE]), ("sg-other", [HTTP_RULE]))
        self.assert_problem(final.database_host_allows_only_web_server, messages.NOT_ONLY_DATABASE_RULE,
                            port=final.DATABASE_PORT)

    # database_host_is_online

    def test_online_passes(self):
        self.answer_servers()
        self.answer_status("Online")
        self.assertTrue(self.check(final.database_host_is_online))

    def test_online_fails_otherwise(self):
        for statuses in ([], ["ConnectionLost"]):
            with self.fresh(statuses):
                self.answer_servers()
                self.answer_status(*statuses)
                self.assert_problem(final.database_host_is_online, messages.NOT_ONLINE, instance="i-database")

    # private_subnet_routes_to_nat

    def test_nat_route_passes(self):
        self.answer_vpcs()
        self.answer_subnets()
        self.answer_own_table(PRIVATE_SUBNET, LOCAL_ROUTE, NAT_ROUTE)
        self.assertTrue(self.check(final.private_subnet_routes_to_nat))

    def test_nat_route_fails_with_any_other_route(self):
        narrow = dict(NAT_ROUTE, DestinationCidrBlock="203.0.113.0/24")
        for route in (LOCAL_ROUTE, INTERNET_ROUTE, narrow, dict(NAT_ROUTE, State="blackhole")):
            with self.fresh(route):
                self.answer_vpcs()
                self.answer_subnets()
                self.answer_own_table(PRIVATE_SUBNET, LOCAL_ROUTE, route)
                self.assert_problem(
                    final.private_subnet_routes_to_nat, messages.NO_WAY_OUT, subnet=PRIVATE_SUBNET)

    def test_nat_route_fails_without_the_private_subnet(self):
        self.answer_vpcs()
        self.answer_subnets(public_subnet())
        self.assert_problem(final.private_subnet_routes_to_nat, messages.NO_SUBNET, name=final.PRIVATE_SUBNET)

    # nat_gateway_is_zonal

    def answer_nat(self, **changes):
        self.answer_vpcs()
        self.answer_subnets()
        self.answer_own_table(PRIVATE_SUBNET, LOCAL_ROUTE, NAT_ROUTE)
        self.answer_nat_gateway(**changes)

    def test_nat_gateway_passes(self):
        self.answer_nat()
        self.assertTrue(self.check(final.nat_gateway_is_zonal))

    def test_nat_gateway_fails_with_any_other_setting(self):
        cases = [
            {"State": "pending"},
            {"SubnetId": PRIVATE_SUBNET},
            {"AvailabilityMode": "regional", "SubnetId": None},
        ]
        for changes in cases:
            with self.fresh(changes):
                self.answer_nat(**changes)
                self.assert_problem(final.nat_gateway_is_zonal, messages.NOT_IN_PUBLIC_SUBNET,
                                    nat_gateway=NAT_GATEWAY, subnet=PUBLIC_SUBNET)

    def test_nat_gateway_fails_without_a_route_to_it(self):
        self.answer_vpcs()
        self.answer_subnets()
        self.answer_own_table(PRIVATE_SUBNET, LOCAL_ROUTE)
        self.assert_problem(final.nat_gateway_is_zonal, messages.NO_WAY_OUT, subnet=PRIVATE_SUBNET)

    def test_nat_gateway_fails_without_the_public_subnet(self):
        self.answer_vpcs()
        self.answer_subnets(private_subnet())
        self.answer_own_table(PRIVATE_SUBNET, LOCAL_ROUTE, NAT_ROUTE)
        self.answer_nat_gateway()
        self.assert_problem(final.nat_gateway_is_zonal, messages.NO_SUBNET, name=final.PUBLIC_SUBNET)

    # The network criteria need no server

    def test_the_network_criteria_pass_with_no_servers_at_all(self):
        # No answer is queued for DescribeInstances, so a call for the servers would fail the test.
        self.answer_vpcs()
        self.answer_subnets()
        self.answer_own_table(PUBLIC_SUBNET, LOCAL_ROUTE, INTERNET_ROUTE)
        self.answer_own_table(PRIVATE_SUBNET, LOCAL_ROUTE, NAT_ROUTE)
        self.answer_nat_gateway()
        for check in (
            final.public_subnet_routes_to_internet, final.private_subnet_routes_to_nat, final.nat_gateway_is_zonal
        ):
            with self.subTest(criterion=check.criterion):
                self.assertTrue(self.check(check))

    # bucket_exists

    def test_bucket_passes_by_its_name(self):
        self.answer_buckets("example", BUCKET)
        self.answer_bucket_tags("example", WRONG_TAG)
        self.assertTrue(self.check(final.bucket_exists))

    def test_bucket_passes_by_its_tag(self):
        self.answer_buckets("example")
        self.answer_bucket_tags("example", TAG)
        self.assertTrue(self.check(final.bucket_exists))

    def test_bucket_fails_without_one(self):
        self.answer_buckets("example")
        self.stubbed.refuse("s3", "get_bucket_tagging", code="NoSuchTagSet")
        self.assert_problem(
            final.bucket_exists, messages.NO_BUCKET, start=final.BUCKET_START, key=KEY, value=VALUE)

    def test_bucket_fails_with_two(self):
        self.answer_buckets(BUCKET, "example")
        self.answer_bucket_tags("example", TAG)
        self.assert_problem(
            final.bucket_exists, messages.MORE_BUCKETS, count=2, start=final.BUCKET_START, key=KEY, value=VALUE)

    def test_a_bucket_with_the_wrong_name_gets_a_remark(self):
        self.answer_buckets("example")
        self.answer_bucket_tags("example", TAG)
        self.assertTrue(self.check(final.bucket_exists))
        self.assertEqual(self.stubbed.aws.remarks, [remark(messages.S3_BUCKET, "example", final.BUCKET_NAME)])

    def test_a_bucket_with_the_right_name_gets_no_remark(self):
        self.answer_buckets(BUCKET)
        self.assertTrue(self.check(final.bucket_exists))
        self.assertEqual(self.stubbed.aws.remarks, [])

    def test_the_bucket_remark_is_added_once(self):
        self.answer_buckets("example")
        self.answer_bucket_tags("example", TAG)
        self.answer_block(bucket="example")
        self.assertTrue(self.check(final.bucket_exists))
        self.assertTrue(self.check(final.bucket_is_private))
        self.assertEqual(self.stubbed.aws.remarks, [remark(messages.S3_BUCKET, "example", final.BUCKET_NAME)])

    # bucket_is_private

    def test_private_passes(self):
        self.answer_buckets(BUCKET)
        self.answer_block()
        self.assertTrue(self.check(final.bucket_is_private))

    def test_private_fails_with_one_setting_off(self):
        for setting in ("BlockPublicAcls", "IgnorePublicAcls", "BlockPublicPolicy", "RestrictPublicBuckets"):
            with self.fresh(setting):
                self.answer_buckets(BUCKET)
                self.answer_block(**{setting: False})
                self.assert_problem(final.bucket_is_private, messages.NOT_BLOCKED, bucket=BUCKET)

    def test_private_fails_with_no_settings(self):
        self.answer_buckets(BUCKET)
        self.stubbed.refuse("s3", "get_public_access_block", code="NoSuchPublicAccessBlockConfiguration")
        self.assert_problem(final.bucket_is_private, messages.NOT_BLOCKED, bucket=BUCKET)

    def test_private_settings_that_cannot_be_read_are_an_error(self):
        self.answer_buckets(BUCKET)
        self.stubbed.refuse("s3", "get_public_access_block", code="AccessDenied")
        with self.assertRaises(aws.AwsError):
            self.check(final.bucket_is_private)

    # bucket_has_versioning

    def test_versioning_passes_when_enabled(self):
        self.answer_buckets(BUCKET)
        self.answer_versioning(Status="Enabled")
        self.assertTrue(self.check(final.bucket_has_versioning))

    def test_versioning_fails_when_suspended(self):
        self.answer_buckets(BUCKET)
        self.answer_versioning(Status="Suspended")
        self.assert_problem(final.bucket_has_versioning, messages.VERSIONING_OFF, bucket=BUCKET)

    def test_versioning_fails_when_never_set(self):
        self.answer_buckets(BUCKET)
        self.answer_versioning()
        self.assert_problem(final.bucket_has_versioning, messages.VERSIONING_OFF, bucket=BUCKET)

    def test_versioning_fails_without_a_bucket(self):
        self.answer_buckets("example")
        self.stubbed.refuse("s3", "get_bucket_tagging", code="NoSuchTagSet")
        self.assert_problem(
            final.bucket_has_versioning, messages.NO_BUCKET, start=final.BUCKET_START, key=KEY, value=VALUE)

    # web_server_volume_has_snapshot

    def test_snapshot_passes_when_found(self):
        self.answer_servers()
        self.answer_snapshots(ROOT_VOLUME, "completed")
        self.assertTrue(self.check(final.web_server_volume_has_snapshot))

    def test_snapshot_passes_when_pending(self):
        self.answer_servers()
        self.answer_snapshots(ROOT_VOLUME, "pending")
        self.assertTrue(self.check(final.web_server_volume_has_snapshot))

    def test_snapshot_passes_with_two(self):
        self.answer_servers()
        self.answer_snapshots(ROOT_VOLUME, "completed", "completed")
        self.assertTrue(self.check(final.web_server_volume_has_snapshot))

    def test_snapshot_fails_when_none_is_found(self):
        self.answer_servers()
        self.answer_snapshots(ROOT_VOLUME)
        self.assert_problem(
            final.web_server_volume_has_snapshot, messages.NO_TAGGED_SNAPSHOT, volume=ROOT_VOLUME, key=KEY, value=VALUE)

    def test_snapshot_fails_when_it_errored(self):
        self.answer_servers()
        self.answer_snapshots(ROOT_VOLUME, "error")
        self.assert_problem(
            final.web_server_volume_has_snapshot, messages.NO_TAGGED_SNAPSHOT, volume=ROOT_VOLUME, key=KEY, value=VALUE)

    def test_snapshot_is_of_the_root_volume_when_the_server_has_two(self):
        mappings = [attached(EXTRA_DEVICE, EXTRA_VOLUME), attached(ROOT_DEVICE, ROOT_VOLUME)]
        self.answer_servers(web_server(BlockDeviceMappings=mappings), database_host())
        self.answer_snapshots(ROOT_VOLUME, "completed")  # the answer is queued for the root volume only
        self.assertTrue(self.check(final.web_server_volume_has_snapshot))

    def test_snapshot_of_the_other_volume_is_not_looked_for(self):
        mappings = [attached(ROOT_DEVICE, ROOT_VOLUME), attached(EXTRA_DEVICE, EXTRA_VOLUME)]
        self.answer_servers(web_server(BlockDeviceMappings=mappings), database_host())
        self.answer_snapshots(ROOT_VOLUME)
        self.assert_problem(
            final.web_server_volume_has_snapshot, messages.NO_TAGGED_SNAPSHOT, volume=ROOT_VOLUME, key=KEY, value=VALUE)

    def test_snapshot_fails_when_the_server_has_no_root_volume(self):
        self.answer_servers(web_server(BlockDeviceMappings=[attached(EXTRA_DEVICE, EXTRA_VOLUME)]), database_host())
        self.assert_problem(final.web_server_volume_has_snapshot, messages.NO_ROOT_VOLUME, instance="i-web")

    # The commands the report shows

    def test_the_command_for_session_manager(self):
        self.answer_servers()
        self.answer_status("Online")
        self.check(final.database_host_is_online)
        self.assertEqual(self.stubbed.aws.calls[-1].cli,
                         "aws ssm describe-instance-information --filters Key=InstanceIds,Values=i-database")


if __name__ == "__main__":
    unittest.main()
