"""AWS access for cloudgrader.

Every AWS call goes through Aws.call. It makes the call with boto3, writes
down the AWS CLI command that does the same thing, and keeps what AWS
returned, for the report. It refuses any call that could change the account.

The lookups the check files share (find a resource by its tag, read a
security group's rules, find a subnet's route table, read a bucket policy,
read an alarm's history, read a budget's alerts, list what is in a VPC,
search CloudTrail, load a web page) are methods on Aws too.
"""

import http.client
import json
import shlex
from dataclasses import dataclass
from datetime import timezone
from fnmatch import fnmatchcase

import boto3
import jmespath  # comes with boto3
from botocore import xform_name
from botocore.exceptions import BotoCoreError, ClientError

import messages

# Every lab builds in this Region.
DEFAULT_REGION = "us-east-1"

# Operations whose names start with these words only read.
READ_ONLY_PREFIXES = ("Describe", "List", "Get", "Lookup")

# The few services whose AWS CLI name differs from their boto3 name.
CLI_SERVICE_NAMES = {"s3": "s3api"}

# EC2 instance states that count as "still there". A terminated EC2
# instance, such as one from a retry, is left out.
LIVE_STATES = ["pending", "running", "stopping", "stopped"]

# NAT gateway states that count as "still there". A deleted one stays in
# the list for a while.
LIVE_NAT_STATES = ["pending", "available"]

# Session Manager statuses that mean a session never connected
NOT_CONNECTED = ["Connecting", "Failed"]

# Loading a web page
PAGE_TIMEOUT = 10  # seconds to wait for an answer
PAGE_LIMIT = 100_000  # the most bytes of a page to read


class AwsError(Exception):
    """An AWS call failed. The error is kept with the call, for the report."""


class Problem(Exception):
    """What cg found that fails a criterion, in plain words."""


class CannotPrint(Exception):
    """The CLI line builder cannot print this parameter. Write the line by hand."""


@dataclass
class Call:
    """One AWS call or page load, as the report shows it."""

    cli: str
    output: dict | list | str = None  # what AWS returned, or a web page's text
    error: str = None


def criterion(text, instructor=False, need=None, bonus=False):
    """Mark a check function as one acceptance criterion.

    text is the criterion exactly as the ticket words it. The function takes
    an Aws object and returns True for PASS or False for FAIL.
    instructor=True is for a criterion that no AWS call can show. cg lists it
    as checked by the instructor and never runs its function.
    need groups the criteria that show one need is met, as in need="The page".
    bonus=True is for a criterion that earns extra points. cg grades it as it
    does any other, but it is not part of the score out of 10.
    """

    def mark(function):
        function.criterion = text
        function.instructor = instructor
        function.need = need
        function.bonus = bonus
        return function

    return mark


class Aws:
    """Read-only AWS calls, with a record of each one."""

    def __init__(self, session=None, region=DEFAULT_REGION):
        self.session = session or boto3.Session()
        self.region = region
        self.calls = []  # every Call, in order, for the report
        self.remarks = []  # what cg found that is worth a look but fails no criterion
        self._clients = {}
        self._done = {}  # each Call already made, so a repeat is not sent again

    def client(self, service):
        """Return the boto3 client for a service, made once."""
        if service not in self._clients:
            self._clients[service] = self.session.client(service, region_name=self.region)
        return self._clients[service]

    def call(self, service, operation, cli=None, query=None, **params):
        """Make one read-only call and return what AWS sent back.

        service and operation are the API names, such as "ec2" and
        "DescribeSecurityGroups". params are the operation's parameters.
        cli is a hand-written CLI line, only for a call the builder cannot print.
        query keeps only part of a long answer, as the AWS CLI's --query does.
        Raises AwsError if the call fails.
        """
        if not operation.startswith(READ_ONLY_PREFIXES):
            raise ValueError(f"{operation} could change the account. cg only reads.")

        # The same call twice gives the same answer, so send it once.
        key = (service, operation, json.dumps(params, sort_keys=True, default=str), query)
        if key not in self._done:
            record = Call(cli or cli_line(service, operation, params, self.region_flag(), query))
            self.calls.append(record)
            self._done[key] = record
            try:
                record.output = self._send(service, operation, params)
                if query:
                    record.output = jmespath.search(query, record.output)
            except (ClientError, BotoCoreError) as error:
                record.error = str(error)

        record = self._done[key]
        if record.error:
            raise AwsError(record.error)
        return record.output

    def _send(self, service, operation, params):
        """Send the call, reading every page as the AWS CLI does."""
        client = self.client(service)
        method = xform_name(operation)  # DescribeSecurityGroups -> describe_security_groups
        if client.can_paginate(method):
            response = client.get_paginator(method).paginate(**params).build_full_result()
        else:
            response = getattr(client, method)(**params)
        # The AWS CLI leaves this part out of its output, so the report does too.
        response.pop("ResponseMetadata", None)
        return response

    def region_flag(self):
        """Return the Region for a CLI line, or None when the shell already uses it."""
        if self.session.region_name == self.region:
            return None
        return self.region

    # Lookups the check files share

    def account_id(self):
        """Return the ID of the account cg is signed in to."""
        return self.call("sts", "GetCallerIdentity")["Account"]

    def security_group(self, tag):
        """Return the one security group with this tag."""
        response = self.call("ec2", "DescribeSecurityGroups", Filters=[tag_filter(tag)])
        return only_one(response["SecurityGroups"], tag, messages.SECURITY_GROUP, messages.SECURITY_GROUPS)

    def vpc(self, tag):
        """Return the one VPC with this tag."""
        response = self.call("ec2", "DescribeVpcs", Filters=[tag_filter(tag)])
        return only_one(response["Vpcs"], tag, messages.VPC, messages.VPCS)

    def vpc_named(self, name, tag):
        """Return the one VPC with this name or this tag."""
        # A VPC's name is its Name tag.
        found = [vpc for vpc in self.call("ec2", "DescribeVpcs")["Vpcs"] if is_named(vpc, name) or has_tag(vpc, tag)]
        key, value = tag
        details = {"name": name, "key": key, "value": value}
        if not found:
            raise Problem(messages.NO_VPC.format(**details))
        if len(found) > 1:
            raise Problem(messages.MORE_VPCS.format(count=len(found), **details))
        return found[0]

    def everything_in(self, vpc):
        """Return everything a person builds in a VPC, as (ID, resource) pairs.

        It leaves out what AWS makes with every VPC: the main route table and
        the default security group.
        """
        in_vpc = vpc_filter(vpc)
        live = {"Name": "instance-state-name", "Values": LIVE_STATES}
        live_nat = {"Name": "state", "Values": LIVE_NAT_STATES}
        attached = {"Name": "attachment.vpc-id", "Values": [vpc["VpcId"]]}

        gateways = self.call("ec2", "DescribeInternetGateways", Filters=[attached])["InternetGateways"]
        route_tables = self.call("ec2", "DescribeRouteTables", Filters=[in_vpc])["RouteTables"]
        groups = self.call("ec2", "DescribeSecurityGroups", Filters=[in_vpc])["SecurityGroups"]
        servers = instances_in(self.call("ec2", "DescribeInstances", Filters=[in_vpc, live]))
        nat_gateways = self.call("ec2", "DescribeNatGateways", Filter=[in_vpc, live_nat])["NatGateways"]

        # A volume or an address names what uses it, not its VPC. An empty
        # filter is an error, so skip the call when nothing can use one.
        volumes = []
        if servers:
            on_servers = {
                "Name": "attachment.instance-id", "Values": [server["InstanceId"] for server in servers]}
            volumes = self.call("ec2", "DescribeVolumes", Filters=[on_servers])["Volumes"]
        addresses = []
        address_ids = [
            address["AllocationId"]
            for nat_gateway in nat_gateways
            for address in nat_gateway.get("NatGatewayAddresses", [])
            if "AllocationId" in address
        ]
        if address_ids:
            addresses = self.call("ec2", "DescribeAddresses", AllocationIds=address_ids)["Addresses"]

        route_tables = [table for table in route_tables if not is_main(table)]
        groups = [group for group in groups if group["GroupName"] != "default"]
        return [
            (resource[id_name], resource)
            for id_name, resources in [
                ("VpcId", [vpc]),
                ("SubnetId", self.subnets(vpc)),
                ("InternetGatewayId", gateways),
                ("RouteTableId", route_tables),
                ("GroupId", groups),
                ("InstanceId", servers),
                ("VolumeId", volumes),
                ("NatGatewayId", nat_gateways),
                ("AllocationId", addresses),
            ]
            for resource in resources
        ]

    def subnets(self, vpc):
        """Return every subnet in a VPC."""
        return self.call("ec2", "DescribeSubnets", Filters=[vpc_filter(vpc)])["Subnets"]

    def subnet_in(self, vpc, tag, name):
        """Return the one subnet in a VPC with this tag and this name."""
        # A subnet's name is its Name tag.
        filters = [vpc_filter(vpc), tag_filter(tag), tag_filter(("Name", name))]
        response = self.call("ec2", "DescribeSubnets", Filters=filters)
        return only_one_in(vpc, response["Subnets"], tag, name, messages.SUBNET, messages.SUBNETS)

    def security_group_in(self, vpc, tag, name):
        """Return the one security group in a VPC with this tag and this name."""
        filters = [vpc_filter(vpc), tag_filter(tag), {"Name": "group-name", "Values": [name]}]
        response = self.call("ec2", "DescribeSecurityGroups", Filters=filters)
        found = response["SecurityGroups"]
        return only_one_in(vpc, found, tag, name, messages.SECURITY_GROUP, messages.SECURITY_GROUPS)

    def security_groups_on(self, instance):
        """Return every security group an EC2 instance uses."""
        ids = [group["GroupId"] for group in instance["SecurityGroups"]]
        return self.call("ec2", "DescribeSecurityGroups", GroupIds=ids)["SecurityGroups"]

    def own_route_table(self, subnet):
        """Return the route table a subnet is associated with, or None if there is none."""
        own_filter = {"Name": "association.subnet-id", "Values": [subnet["SubnetId"]]}
        found = self.call("ec2", "DescribeRouteTables", Filters=[own_filter])["RouteTables"]
        return found[0] if found else None

    def route_table(self, subnet):
        """Return the route table a subnet uses.

        subnet is the subnet, or anything in it that names its subnet's ID.
        """
        own = self.own_route_table(subnet)
        if own:
            return own
        # A subnet with no route table of its own uses its VPC's main route table.
        main_filter = {"Name": "association.main", "Values": ["true"]}
        response = self.call("ec2", "DescribeRouteTables", Filters=[vpc_filter(subnet), main_filter])
        return response["RouteTables"][0]

    def route_table_in(self, vpc, tag, name):
        """Return the one route table in a VPC with this tag and this name."""
        filters = [vpc_filter(vpc), tag_filter(tag), tag_filter(("Name", name))]
        response = self.call("ec2", "DescribeRouteTables", Filters=filters)
        return only_one_in(vpc, response["RouteTables"], tag, name, messages.ROUTE_TABLE, messages.ROUTE_TABLES)

    def nat_gateway(self, tag, name):
        """Return the one NAT gateway with this tag and this name that is not deleted."""
        state_filter = {"Name": "state", "Values": LIVE_NAT_STATES}
        filters = [tag_filter(tag), tag_filter(("Name", name)), state_filter]
        # This call names its parameter Filter, without an s.
        response = self.call("ec2", "DescribeNatGateways", Filter=filters)
        return only_one_named(response["NatGateways"], tag, name, messages.NAT_GATEWAY, messages.NAT_GATEWAYS)

    def nat_gateway_with_id(self, nat_gateway_id):
        """Return the NAT gateway with this ID."""
        return self.call("ec2", "DescribeNatGateways", NatGatewayIds=[nat_gateway_id])["NatGateways"][0]

    def instances(self):
        """Return every EC2 instance that is not terminated."""
        state_filter = {"Name": "instance-state-name", "Values": LIVE_STATES}
        return instances_in(self.call("ec2", "DescribeInstances", Filters=[state_filter]))

    def instance(self, tag, name=None):
        """Return the one EC2 instance with this tag, and this name if given, that is not terminated."""
        state_filter = {"Name": "instance-state-name", "Values": LIVE_STATES}
        filters = [tag_filter(tag), state_filter]
        if name:
            filters.append(tag_filter(("Name", name)))
        response = self.call("ec2", "DescribeInstances", Filters=filters)
        found = instances_in(response)
        if name:
            return only_one_named(found, tag, name, messages.EC2_INSTANCE, messages.EC2_INSTANCES)
        return only_one(found, tag, messages.EC2_INSTANCE, messages.EC2_INSTANCES)

    def topic(self, name):
        """Return the ARN of the SNS topic with this name."""
        # A Region holds only one topic with a given name. A topic's ARN ends in its name.
        for topic in self.call("sns", "ListTopics")["Topics"]:
            if topic["TopicArn"].split(":")[-1] == name:
                return topic["TopicArn"]
        raise Problem(messages.NO_TOPIC.format(name=name))

    def subscriptions(self, topic):
        """Return every subscription to an SNS topic."""
        return self.call("sns", "ListSubscriptionsByTopic", TopicArn=topic)["Subscriptions"]

    def alarm(self, name):
        """Return the CloudWatch alarm with this name."""
        # A Region holds only one alarm with a given name.
        alarms = self.call("cloudwatch", "DescribeAlarms", AlarmNames=[name])["MetricAlarms"]
        if not alarms:
            raise Problem(messages.NO_ALARM.format(name=name))
        return alarms[0]

    def alarm_history(self, alarm, kind):
        """Return the details of every event of one kind in an alarm's history, newest first.

        kind is StateUpdate, for a change of state, or Action, for a notification.
        """
        history = self.call(
            "cloudwatch", "DescribeAlarmHistory", AlarmName=alarm["AlarmName"], ScanBy="TimestampDescending")
        found = []
        for item in history["AlarmHistoryItems"]:
            details = json.loads(item["HistoryData"])
            if item["HistoryItemType"] == "ConfigurationUpdate" and details.get("type") == "Delete":
                break  # everything older belongs to a deleted alarm with the same name
            if item["HistoryItemType"] == kind:
                found.append(details)
        return found

    def budget(self, name):
        """Return the budget with this name."""
        # An account holds only one budget with a given name.
        try:
            response = self.call("budgets", "DescribeBudget", AccountId=self.account_id(), BudgetName=name)
        except AwsError as error:
            # AWS answers with this error when there is no such budget.
            if "NotFoundException" in str(error):
                raise Problem(messages.NO_BUDGET.format(name=name)) from error
            raise
        return response["Budget"]

    def budget_tags(self, name):
        """Return a budget's tags, as a list of Key and Value pairs."""
        # A budget's ARN holds the account ID and the budget's name.
        arn = f"arn:aws:budgets::{self.account_id()}:budget/{name}"
        return self.call("budgets", "ListTagsForResource", ResourceARN=arn).get("ResourceTags", [])

    def budget_alerts(self, name):
        """Return every alert on a budget."""
        response = self.call(
            "budgets", "DescribeNotificationsForBudget", AccountId=self.account_id(), BudgetName=name)
        return response.get("Notifications", [])

    def alert_subscribers(self, name, kind, threshold):
        """Return everything that a budget's alert notifies.

        kind is ACTUAL or FORECASTED. threshold is a percentage of the budget.
        """
        # An alert has no ID. AWS finds it by these three settings.
        alert = {"NotificationType": kind, "ComparisonOperator": "GREATER_THAN", "Threshold": threshold}
        response = self.call(
            "budgets", "DescribeSubscribersForNotification",
            AccountId=self.account_id(), BudgetName=name, Notification=alert)
        return response.get("Subscribers", [])

    def volume(self, tag):
        """Return the one EBS volume with this tag."""
        response = self.call("ec2", "DescribeVolumes", Filters=[tag_filter(tag)])
        return only_one(response["Volumes"], tag, messages.EBS_VOLUME, messages.EBS_VOLUMES)

    def snapshot(self, tag):
        """Return the one EBS snapshot with this tag."""
        # Without OwnerIds, AWS also looks through every public snapshot.
        response = self.call("ec2", "DescribeSnapshots", OwnerIds=["self"], Filters=[tag_filter(tag)])
        return only_one(response["Snapshots"], tag, messages.EBS_SNAPSHOT, messages.EBS_SNAPSHOTS)

    def snapshots_of(self, volume_id, tag):
        """Return every EBS snapshot of this EBS volume that has this tag."""
        # Without OwnerIds, AWS also looks through every public snapshot.
        volume_filter = {"Name": "volume-id", "Values": [volume_id]}
        return self.call(
            "ec2", "DescribeSnapshots", OwnerIds=["self"], Filters=[volume_filter, tag_filter(tag)])["Snapshots"]

    def volumes_from(self, snapshot_id):
        """Return every EBS volume made from this EBS snapshot."""
        snapshot_filter = {"Name": "snapshot-id", "Values": [snapshot_id]}
        return self.call("ec2", "DescribeVolumes", Filters=[snapshot_filter])["Volumes"]

    def image(self, tag):
        """Return the one AMI with this tag."""
        # Without Owners, AWS also looks through every public AMI.
        response = self.call("ec2", "DescribeImages", Owners=["self"], Filters=[tag_filter(tag)])
        return only_one(response["Images"], tag, messages.AMI, messages.AMIS)

    def bucket(self, tag):
        """Return the name of the one S3 bucket with this tag."""
        # AWS cannot filter the list of buckets by tag, so read each one's tags.
        key, value = tag
        wanted = {"Key": key, "Value": value}
        response = self.call("s3", "ListBuckets")
        names = [bucket["Name"] for bucket in response["Buckets"]]
        found = [name for name in names if wanted in self.bucket_tags(name)]
        return only_one(found, tag, messages.S3_BUCKET, messages.S3_BUCKETS)

    def buckets_named(self, start, tag):
        """Return the names of every S3 bucket with a name that starts this way or with this tag."""
        key, value = tag
        wanted = {"Key": key, "Value": value}
        names = [bucket["Name"] for bucket in self.call("s3", "ListBuckets")["Buckets"]]
        return [name for name in names if name.startswith(start) or wanted in self.bucket_tags(name)]

    def bucket_named(self, start, tag):
        """Return the name of the one S3 bucket with a name that starts this way or with this tag."""
        found = self.buckets_named(start, tag)
        key, value = tag
        details = {"start": start, "key": key, "value": value}
        if not found:
            raise Problem(messages.NO_BUCKET.format(**details))
        if len(found) > 1:
            raise Problem(messages.MORE_BUCKETS.format(count=len(found), **details))
        return found[0]

    def blocks_public_access(self, bucket):
        """True if all four of an S3 bucket's Block Public Access settings are on."""
        try:
            response = self.call("s3", "GetPublicAccessBlock", Bucket=bucket)
        except AwsError as error:
            # AWS answers with this error when a bucket has none of the settings.
            if "NoSuchPublicAccessBlockConfiguration" in str(error):
                return False
            raise
        settings = response["PublicAccessBlockConfiguration"]
        names = ["BlockPublicAcls", "IgnorePublicAcls", "BlockPublicPolicy", "RestrictPublicBuckets"]
        return all(settings.get(name) for name in names)

    def bucket_tags(self, bucket):
        """Return an S3 bucket's tags, as a list of Key and Value pairs."""
        try:
            return self.call("s3", "GetBucketTagging", Bucket=bucket)["TagSet"]
        except AwsError as error:
            # AWS answers with this error when a bucket has no tags.
            if "NoSuchTagSet" in str(error):
                return []
            raise

    def holds_file(self, bucket, name):
        """True if an S3 bucket holds a file with exactly this name."""
        # Prefix also finds longer names, such as index.html.txt.
        response = self.call("s3", "ListObjectsV2", Bucket=bucket, Prefix=name)
        if any(item["Key"] == name for item in response.get("Contents", [])):
            return True
        raise Problem(messages.NO_FILE.format(bucket=bucket, file=name))

    def file_versions(self, bucket, name):
        """Return a file's versions and its delete markers, as two lists."""
        # Prefix also finds longer names, such as index.html.txt.
        response = self.call("s3", "ListObjectVersions", Bucket=bucket, Prefix=name)
        versions = [item for item in response.get("Versions", []) if item["Key"] == name]
        delete_markers = [item for item in response.get("DeleteMarkers", []) if item["Key"] == name]
        return versions, delete_markers

    def versioning_is_on(self, bucket):
        """True if an S3 bucket keeps the old versions of its files."""
        # The answer has no Status when versioning was never turned on.
        response = self.call("s3", "GetBucketVersioning", Bucket=bucket)
        return response.get("Status") == "Enabled"

    def bucket_policy(self, bucket):
        """Return the list of statements in an S3 bucket's policy."""
        try:
            response = self.call("s3", "GetBucketPolicy", Bucket=bucket)
        except AwsError as error:
            # AWS answers with this error when a bucket has no policy.
            if "NoSuchBucketPolicy" in str(error):
                raise Problem(messages.NO_BUCKET_POLICY.format(bucket=bucket)) from error
            raise
        # AWS sends the policy as one string of JSON.
        return as_list(json.loads(response["Policy"])["Statement"])

    def customer_policy(self, name):
        """Return the list of statements in the customer managed policy with this name."""
        # A policy's ARN holds the account ID and the policy's name.
        arn = f"arn:aws:iam::{self.account_id()}:policy/{name}"
        try:
            policy = self.call("iam", "GetPolicy", PolicyArn=arn)["Policy"]
        except AwsError as error:
            # AWS answers with this error when there is no such policy.
            if "NoSuchEntity" in str(error):
                raise Problem(messages.NO_POLICY.format(name=name)) from error
            raise
        # A policy can have several versions. The default version is the one in effect.
        version = policy["DefaultVersionId"]
        response = self.call("iam", "GetPolicyVersion", PolicyArn=arn, VersionId=version)
        return as_list(response["PolicyVersion"]["Document"]["Statement"])

    def website_host(self, bucket):
        """Return the host name of an S3 bucket's website endpoint."""
        return f"{bucket}.s3-website-{self.region}.amazonaws.com"

    def instance_connect_prefix_list(self):
        """Return the ID of this Region's EC2 Instance Connect prefix list (IPv4)."""
        name = f"com.amazonaws.{self.region}.ec2-instance-connect"
        name_filter = {"Name": "prefix-list-name", "Values": [name]}
        response = self.call("ec2", "DescribeManagedPrefixLists", Filters=[name_filter])
        if not response["PrefixLists"]:
            raise Problem(messages.NO_PREFIX_LIST.format(name=name))
        return response["PrefixLists"][0]["PrefixListId"]

    def allows(self, group, port, cidr):
        """True if an inbound rule lets this address range reach this TCP port."""
        for rule in rules_for_port(group, port):
            if ("cidr", cidr) in sources(rule):
                return True
        return False

    def only_from(self, group, port, prefix_list):
        """True if this TCP port is open only to this prefix list.

        At least one rule must cover the port. Every rule that covers it
        must have the prefix list as its only source.
        """
        rules = rules_for_port(group, port)
        if not rules:
            return False
        return all(sources(rule) == [("prefix-list", prefix_list)] for rule in rules)

    def event_found(self, event_name, resource_id):
        """True if CloudTrail Event history holds this event for this resource.

        A new event can take a few minutes to appear, so a missing event
        raises a Problem that says to run cg again later.
        """
        if any(event["EventName"] == event_name for event in self.events(resource_id)):
            return True
        raise Problem(messages.NO_EVENT_YET.format(event=event_name, resource=resource_id))

    def events(self, resource_id):
        """Return every event in CloudTrail Event history that names this resource's ID."""
        lookup = {"AttributeKey": "ResourceName", "AttributeValue": resource_id}
        return self.call("cloudtrail", "LookupEvents", LookupAttributes=[lookup])["Events"]

    def event_times(self, event_name, resource_id, port=None):
        """Return when each event with this name happened, oldest first.

        With a port, only the events that changed a security group rule for
        that port count.
        """
        found = [event for event in self.events(resource_id) if event["EventName"] == event_name]
        if port is not None:
            found = [event for event in found if changes_port(event, port)]
        return sorted(event["EventTime"] for event in found)

    def first_event(self, event_name, resource_id, after=None, port=None):
        """Return when this event first happened, or first happened after another time.

        Raises a Problem, as event_found does, if there is no such event.
        """
        for time in self.event_times(event_name, resource_id, port):
            if after is None or time > after:
                return time
        event = event_name
        if port is not None:
            event = messages.EVENT_FOR_PORT.format(event=event_name, port=port)
        if after is None:
            raise Problem(messages.NO_EVENT_YET.format(event=event, resource=resource_id))
        after = after.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        raise Problem(messages.NO_EVENT_AFTER.format(event=event, resource=resource_id, time=after))

    def tags_listed_with_cli(self, key):
        """True if CloudTrail Event history shows the AWS CLI listing the tags with this key."""
        # The console lists tags too, many times a day. Keep only the AWS CLI's events.
        lookup = {"AttributeKey": "EventName", "AttributeValue": "DescribeTags"}
        events = self.call(
            "cloudtrail", "LookupEvents", query='Events[?contains(CloudTrailEvent, `"aws-cli/"`)]',
            LookupAttributes=[lookup])
        if any(lists_tags(json.loads(event["CloudTrailEvent"]), key) for event in events):
            return True
        raise Problem(messages.NO_TAG_LIST_YET.format(key=key))

    def called_with_cli(self, event_name):
        """True if CloudTrail Event history shows a call with this name, made with the AWS CLI, that worked."""
        # The console and cg make some of the same calls. Keep only the AWS CLI's events.
        lookup = {"AttributeKey": "EventName", "AttributeValue": event_name}
        events = self.call(
            "cloudtrail", "LookupEvents", query='Events[?contains(CloudTrailEvent, `"aws-cli/"`)]',
            LookupAttributes=[lookup])
        if any(cli_call_worked(json.loads(event["CloudTrailEvent"])) for event in events):
            return True
        raise Problem(messages.NO_CLI_CALL_YET.format(event=event_name))

    def session_found(self, instance):
        """True if Session Manager has connected to this EC2 instance, now or before."""
        instance_id = instance["InstanceId"]
        # Session Manager lists open sessions and ended ones separately.
        for state in ("Active", "History"):
            target = {"key": "Target", "value": instance_id}
            sessions = self.call("ssm", "DescribeSessions", State=state, Filters=[target])["Sessions"]
            if any(session["Status"] not in NOT_CONNECTED for session in sessions):
                return True
        raise Problem(messages.NO_SESSION.format(instance=instance_id))

    def session_manager_status(self, instance):
        """Return the status Session Manager shows for an EC2 instance, or None if it shows none."""
        id_filter = {"Key": "InstanceIds", "Values": [instance["InstanceId"]]}
        found = self.call("ssm", "DescribeInstanceInformation", Filters=[id_filter])["InstanceInformationList"]
        return found[0]["PingStatus"] if found else None

    def public_address(self, instance):
        """Return an EC2 instance's public IPv4 address."""
        # A stopped EC2 instance has no PublicIpAddress in its description.
        address = instance.get("PublicIpAddress")
        if not address:
            raise Problem(messages.NO_PUBLIC_ADDRESS.format(instance=instance["InstanceId"]))
        return address

    def page_shows(self, host, text):
        """True if the web page at this host loads over HTTP and holds this text."""
        url = f"http://{host}/"
        if text not in self.page(host, url):
            raise Problem(messages.PAGE_TEXT_MISSING.format(url=url, text=text))
        return True

    def page(self, host, url):
        """Load a web page and return its text, recorded for the report like a call."""
        key = ("page", url)
        if key not in self._done:
            record = Call(f"curl {url}")
            self.calls.append(record)
            self._done[key] = record
            try:
                record.output = get_page(host)
            except (OSError, http.client.HTTPException) as error:
                record.error = str(error) or repr(error)

        record = self._done[key]
        if record.error:
            raise Problem(messages.PAGE_DID_NOT_LOAD.format(url=url))
        return record.output


# Helpers for the lookups above


def get_page(host):
    """Return the text of the page a web server gives for GET /.

    Only a 200 answer counts. A redirect is not followed.
    """
    connection = http.client.HTTPConnection(host, timeout=PAGE_TIMEOUT)
    try:
        connection.request("GET", "/")
        response = connection.getresponse()
        if response.status != 200:
            raise http.client.HTTPException(f"HTTP {response.status} {response.reason}")
        return response.read(PAGE_LIMIT).decode("utf-8", errors="replace")
    finally:
        connection.close()


def tag_filter(tag):
    """Turn ("lab", "03") into the filter that finds resources with that tag."""
    key, value = tag
    return {"Name": f"tag:{key}", "Values": [value]}


def vpc_filter(resource):
    """Return the filter that finds what is in a VPC.

    resource is the VPC, or anything in it that names its VPC's ID.
    """
    return {"Name": "vpc-id", "Values": [resource["VpcId"]]}


def tags_of(resource):
    """Return a resource's tags as a dictionary. A resource with no tags may not list any."""
    return {tag["Key"]: tag["Value"] for tag in resource.get("Tags", [])}


def has_tag(resource, tag):
    """True if a resource has this tag."""
    key, value = tag
    return tags_of(resource).get(key) == value


def is_named(resource, name):
    """True if a resource has this name."""
    return has_tag(resource, ("Name", name))


def instances_in(response):
    """Return every EC2 instance in a DescribeInstances answer, which lists them in groups."""
    return [instance for reservation in response["Reservations"] for instance in reservation["Instances"]]


def only_one(found, tag, kind, kinds):
    """Return the one resource found, or raise a Problem that says what is wrong."""
    key, value = tag
    if not found:
        raise Problem(messages.NONE_FOUND.format(kind=kind, key=key, value=value))
    if len(found) > 1:
        raise Problem(messages.MORE_THAN_ONE.format(count=len(found), kinds=kinds, key=key, value=value))
    return found[0]


def only_one_named(found, tag, name, kind, kinds):
    """Return the one resource found by its name, or raise a Problem."""
    kind = messages.NAMED.format(kind=kind, name=name)
    kinds = messages.NAMED.format(kind=kinds, name=name)
    return only_one(found, tag, kind, kinds)


def only_one_in(vpc, found, tag, name, kind, kinds):
    """Return the one resource found by its name in a VPC, or raise a Problem."""
    details = {"name": name, "vpc": vpc["VpcId"]}
    kind = messages.NAMED_IN_VPC.format(kind=kind, **details)
    kinds = messages.NAMED_IN_VPC.format(kind=kinds, **details)
    return only_one(found, tag, kind, kinds)


def routes_to_internet(route_table):
    """True if a route table sends 0.0.0.0/0 to an internet gateway.

    An active route also shows that the internet gateway is attached to the VPC.
    """
    return any(
        route.get("DestinationCidrBlock") == "0.0.0.0/0"
        and route.get("GatewayId", "").startswith("igw-")
        and route.get("State") == "active"
        for route in route_table["Routes"]
    )


def routes_to_nat(route_table, nat_gateway):
    """True if a route table sends 0.0.0.0/0 to this NAT gateway."""
    # The route stays after the NAT gateway is deleted, but it is not active.
    return any(
        route.get("DestinationCidrBlock") == "0.0.0.0/0"
        and route.get("NatGatewayId") == nat_gateway["NatGatewayId"]
        and route.get("State") == "active"
        for route in route_table["Routes"]
    )


def nat_gateway_route(route_table):
    """Return the ID of the NAT gateway a route table sends 0.0.0.0/0 to, or None."""
    for route in route_table["Routes"]:
        to_nat = route.get("NatGatewayId", "").startswith("nat-")
        if route.get("DestinationCidrBlock") == "0.0.0.0/0" and to_nat and route.get("State") == "active":
            return route["NatGatewayId"]
    return None


def is_main(route_table):
    """True if this is the main route table of its VPC."""
    return any(association.get("Main") for association in route_table.get("Associations", []))


def only_local_routes(route_table):
    """True if a route table holds only the local route of its VPC."""
    return all(route.get("GatewayId") == "local" for route in route_table["Routes"])


def rules_for_port(group, port):
    """Return a security group's inbound rules that cover this TCP port."""
    return [rule for rule in group["IpPermissions"] if covers_port(rule, port)]


def covers_port(rule, port):
    """True if one inbound rule covers this TCP port."""
    if rule["IpProtocol"] == "-1":  # "-1" means all traffic, every port
        return True
    if rule["IpProtocol"] not in ("tcp", "6"):  # 6 is TCP's protocol number
        return False
    return rule["FromPort"] <= port <= rule["ToPort"]


def inbound_rules(group):
    """Return a security group's inbound rules as a set, with one entry for each source.

    An entry is (protocol, first port, last port, source). A rule for all
    traffic has no ports, so they read None.
    """
    return {
        (rule["IpProtocol"], rule.get("FromPort"), rule.get("ToPort"), source)
        for rule in group["IpPermissions"]
        for source in sources(rule)
    }


def rule_text(rule):
    """Print one entry of inbound_rules in words, such as: TCP 22 from 0.0.0.0/0"""
    protocol, first, last, (_, source) = rule
    if protocol == "-1":  # "-1" means all traffic, every port
        return messages.ALL_TRAFFIC_FROM.format(source=source)
    ports = first if first == last else f"{first}-{last}"
    return messages.PORTS_FROM.format(protocol=protocol.upper(), ports=ports, source=source)


def changes_port(event, port):
    """True if a CloudTrail event's record shows a security group rule for this port."""
    return shows_port(json.loads(event["CloudTrailEvent"]), port)


def shows_port(record, port):
    """Look through every part of a CloudTrail record for a range of ports that covers this one.

    The ports can be in the request or in the response, so this looks everywhere.
    """
    if isinstance(record, list):
        return any(shows_port(part, port) for part in record)
    if not isinstance(record, dict):
        return False
    first, last = record.get("fromPort"), record.get("toPort")
    if first is not None and last is not None and first <= port <= last:
        return True
    return any(shows_port(part, port) for part in record.values())


def cli_call_worked(record):
    """True if a CloudTrail record shows a call made with the AWS CLI that AWS did not refuse."""
    return record["userAgent"].startswith("aws-cli/") and "errorCode" not in record


def lists_tags(record, key):
    """True if a CloudTrail record shows the AWS CLI listing the tags with this key."""
    if not record["userAgent"].startswith("aws-cli/") or "errorCode" in record:
        return False
    # With no filters, the AWS CLI lists every tag, so the tags with this key are in the list.
    request = record.get("requestParameters") or {}
    filters = request.get("filterSet", {}).get("items", [])
    return not filters or any(
        item["name"] == "key" and {"value": key} in item["valueSet"]["items"]
        for item in filters
    )


def sources(rule):
    """List every source an inbound rule allows, as (kind, value) pairs."""
    found = []
    found += [("cidr", source["CidrIp"]) for source in rule.get("IpRanges", [])]
    found += [("cidr", source["CidrIpv6"]) for source in rule.get("Ipv6Ranges", [])]
    found += [("prefix-list", source["PrefixListId"]) for source in rule.get("PrefixListIds", [])]
    found += [("security-group", source["GroupId"]) for source in rule.get("UserIdGroupPairs", [])]
    return found


def as_list(value):
    """Put a value in a list. A policy may hold one value where it could hold a list."""
    return value if isinstance(value, list) else [value]


def only_reads(statement, resource):
    """True if a policy statement allows reading this resource, and does nothing else."""
    return (
        statement["Effect"] == "Allow"
        and as_list(statement.get("Action")) == ["s3:GetObject"]
        and as_list(statement.get("Resource")) == [resource]
        and "Condition" not in statement
    )


def for_anyone(statement):
    """True if a bucket policy statement applies to everyone."""
    return statement.get("Principal") in ("*", {"AWS": "*"})  # two ways to write "anyone"


def public_read(statement, resource):
    """True if a bucket policy statement lets anyone read this resource, and does nothing else."""
    return for_anyone(statement) and only_reads(statement, resource)


def allow_statements(statements):
    """Return the statements that allow something."""
    return [statement for statement in statements if statement["Effect"] == "Allow"]


def denied_to_anyone(statements, action, resource):
    """True if a bucket policy statement denies everyone this action on this resource."""
    for statement in statements:
        if statement["Effect"] != "Deny" or not for_anyone(statement) or "Condition" in statement:
            continue
        # A policy may use * as a wildcard, as in s3:Delete*. The case of an action does not matter.
        actions = [name.lower() for name in as_list(statement.get("Action", []))]
        resources = as_list(statement.get("Resource", []))
        if matches(action.lower(), actions) and matches(resource, resources):
            return True
    return False


def matches(value, patterns):
    """True if any of these patterns, which may hold the wildcard *, covers this value."""
    return any(fnmatchcase(value, pattern) for pattern in patterns)


# The CLI line builder


def cli_line(service, operation, params, region=None, query=None):
    """Build the AWS CLI command that makes the same call.

    DescribeSecurityGroups with a tag filter prints as
    aws ec2 describe-security-groups --filters Name=tag:lab,Values=03
    """
    words = ["aws", CLI_SERVICE_NAMES.get(service, service), xform_name(operation, "-")]
    for name, value in params.items():
        option = xform_name(name, "-")  # LookupAttributes -> lookup-attributes
        if isinstance(value, bool):
            words.append(f"--{option}" if value else f"--no-{option}")
        else:
            words.append(f"--{option}")
            words.extend(cli_values(value))
    if query:
        words += ["--query", shlex.quote(query)]
    if region:
        words += ["--region", region]
    return " ".join(words)


def cli_values(value):
    """Turn one parameter's value into the words that follow its option."""
    if isinstance(value, bool):  # only a top-level True or False prints as a flag
        raise CannotPrint(f"cannot print {value!r}")
    if isinstance(value, (str, int)):
        return [shlex.quote(str(value))]
    if isinstance(value, dict):
        return [shlex.quote(shorthand(value))]
    if isinstance(value, list):
        words = []
        for item in value:
            words.extend(cli_values(item))
        return words
    raise CannotPrint(f"cannot print {value!r}")


def shorthand(structure):
    """Print a flat structure in the CLI's shorthand: Name=tag:lab,Values=03"""
    pairs = []
    for key, value in structure.items():
        if isinstance(value, list):
            items = [plain(item) for item in value]
            pairs.append(f"{key}={','.join(items)}")
        else:
            pairs.append(f"{key}={plain(value)}")
    return ",".join(pairs)


def plain(value):
    """Return a shorthand value as text, if shorthand can hold it as is."""
    text = str(value)
    if isinstance(value, bool) or not isinstance(value, (str, int)) or any(mark in text for mark in ",=[]{} "):
        raise CannotPrint(f"cannot print {value!r} in shorthand")
    return text
