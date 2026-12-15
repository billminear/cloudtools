"""Final Skills Exam (CLOUD-F1, CLOUD-F2, CLOUD-F3, CLOUD-F4, CLOUD-F5).

Each criterion's text matches the tickets word for word. When the tickets
change, this file changes in the same pass.

The CLOUD-F5 criteria are a bonus. Each one met adds BONUS_POINTS to the
score, and the score can pass 10.

The network criteria (CLOUD-F1) find the two subnets by their names, so they
do not depend on either server.

A resource is found by its tag or its name. One found with a different name
gets a remark that costs nothing.
"""

import messages
from aws import Problem, criterion, has_tag, inbound_rules, is_named, nat_gateway_route, routes_to_internet, rule_text
from labs import exam_build

TICKETS = "CLOUD-F1, CLOUD-F2, CLOUD-F3, CLOUD-F4, CLOUD-F5"
BONUS_POINTS = 0.5  # what each bonus criterion met adds
TAG = ("team", "sales")
VPC = "sales-vpc"
PUBLIC_SUBNET = "sales-public-subnet"
PRIVATE_SUBNET = "sales-private-subnet"
WEB_SERVER = "sales-web-01"
DATABASE_HOST = "sales-db-01"
BUCKET_START = "sales-files-"
BUCKET_NAME = "sales-files-<initials>-1234"  # how the sheet writes the bucket's name, for the remark
PAGE_TEXT = "Request a Quote"  # the heading of the page the web server gives
HTTP = 80
DATABASE_PORT = 3306  # MySQL


@criterion("The public subnet of sales-vpc routes 0.0.0.0/0 to the internet gateway.")
def public_subnet_routes_to_internet(aws):
    subnet = find_subnet(aws, PUBLIC_SUBNET)
    if routes_to_internet(aws.route_table(subnet)):
        return True
    raise Problem(messages.NO_INTERNET_ROUTE.format(subnet=subnet["SubnetId"]))


@criterion("The private subnet of sales-vpc routes 0.0.0.0/0 to a NAT gateway.")
def private_subnet_routes_to_nat(aws):
    find_nat_gateway(aws)  # raises a Problem when there is no such route
    return True


@criterion("The NAT gateway is a zonal NAT gateway in the public subnet.")
def nat_gateway_is_zonal(aws):
    nat_gateway = aws.nat_gateway_with_id(find_nat_gateway(aws))
    subnet = find_subnet(aws, PUBLIC_SUBNET)["SubnetId"]
    if (
        nat_gateway["State"] == "available"
        and nat_gateway.get("AvailabilityMode") == "zonal"
        and nat_gateway.get("SubnetId") == subnet  # a regional one has no subnet
    ):
        return True
    raise Problem(messages.NOT_IN_PUBLIC_SUBNET.format(nat_gateway=nat_gateway["NatGatewayId"], subnet=subnet))


@criterion("The web server runs in sales-vpc.")
def web_server_runs(aws):
    return runs_in_vpc(aws, find_server(aws, WEB_SERVER))


@criterion("The web server has a public IPv4 address.")
def web_server_has_public_address(aws):
    aws.public_address(find_server(aws, WEB_SERVER))  # raises a Problem when there is none
    return True


@criterion("The web server's security group allows HTTP from any address.")
def web_server_allows_http(aws):
    groups = aws.security_groups_on(find_server(aws, WEB_SERVER))
    # Any other inbound rule is worth a look, but it costs nothing.
    others = all_rules(groups) - {("tcp", HTTP, HTTP, ("cidr", "0.0.0.0/0"))}
    if others:
        rules = ", ".join(sorted(rule_text(rule) for rule in others))
        aws.remarks.append(messages.OTHER_WEB_RULES.format(rules=rules))
    return any(aws.allows(group, port=HTTP, cidr="0.0.0.0/0") for group in groups)


@criterion("Anyone can open the Request a Quote page over HTTP at the web server's public address.")
def page_opens(aws):
    # cg loads the page from CloudShell, which is outside the web server's network.
    return aws.page_shows(aws.public_address(find_server(aws, WEB_SERVER)), PAGE_TEXT)


@criterion("The database host runs in sales-vpc.")
def database_host_runs(aws):
    return runs_in_vpc(aws, find_server(aws, DATABASE_HOST))


@criterion("The database host has no public IPv4 address.")
def database_host_has_no_public_address(aws):
    server = find_server(aws, DATABASE_HOST)
    address = server.get("PublicIpAddress")
    if not address:
        return True
    raise Problem(messages.HAS_PUBLIC_ADDRESS.format(instance=server["InstanceId"], address=address))


@criterion("The database host's security group allows only MySQL, TCP port 3306, from the web server's security group.")
def database_host_allows_only_web_server(aws):
    web_groups = [group["GroupId"] for group in find_server(aws, WEB_SERVER)["SecurityGroups"]]
    rules = all_rules(aws.security_groups_on(find_server(aws, DATABASE_HOST)))
    # One rule, with one source, that is one of the web server's security groups
    wanted = [{("tcp", DATABASE_PORT, DATABASE_PORT, ("security-group", group))} for group in web_groups]
    if rules in wanted:
        return True
    raise Problem(messages.NOT_ONLY_DATABASE_RULE.format(port=DATABASE_PORT))


@criterion("The database host is online in Session Manager.")
def database_host_is_online(aws):
    server = find_server(aws, DATABASE_HOST)
    if aws.session_manager_status(server) == "Online":
        return True
    raise Problem(messages.NOT_ONLINE.format(instance=server["InstanceId"]))


@criterion("The bucket for the Sales team's files exists.")
def bucket_exists(aws):
    find_bucket(aws)  # raises a Problem when there is none
    return True


@criterion("All four Block Public Access settings are on for the bucket.")
def bucket_is_private(aws):
    bucket = find_bucket(aws)
    if aws.blocks_public_access(bucket):
        return True
    raise Problem(messages.NOT_BLOCKED.format(bucket=bucket))


@criterion("Bucket Versioning is on for the bucket.", bonus=True)
def bucket_has_versioning(aws):
    bucket = find_bucket(aws)
    if aws.versioning_is_on(bucket):
        return True
    raise Problem(messages.VERSIONING_OFF.format(bucket=bucket))


@criterion("A snapshot of the web server's volume carries the tag team = sales.", bonus=True)
def web_server_volume_has_snapshot(aws):
    volume = root_volume(find_server(aws, WEB_SERVER))
    snapshots = aws.snapshots_of(volume, TAG)
    # A snapshot that is pending is on its way to completed. An errored one never gets there.
    if any(snapshot["State"] in ("pending", "completed") for snapshot in snapshots):
        return True
    key, value = TAG
    raise Problem(messages.NO_TAGGED_SNAPSHOT.format(volume=volume, key=key, value=value))


# Lookups and checks the criteria share


def find_server(aws, name):
    """Return the web server or the database host.

    Both carry the same tag, so only their names tell them apart. When one name
    is right, the other server is the one left with the tag. A server with a
    different name than the sheet's gets a remark.
    """
    servers = (WEB_SERVER, DATABASE_HOST)
    # Every EC2 instance with the tag or either name
    found = [
        instance for instance in aws.instances()
        if has_tag(instance, TAG) or any(is_named(instance, server) for server in servers)
    ]
    right = [instance for instance in found if is_named(instance, name)]
    if len(right) == 1:
        return right[0]
    if right:
        raise Problem(messages.MORE_SERVERS.format(count=len(right), name=name))

    misnamed = [instance for instance in found if not any(is_named(instance, server) for server in servers)]
    if not found:
        key, value = TAG
        raise Problem(messages.NONE_FOUND_OR_NAMED.format(kind=messages.EC2_INSTANCE, key=key, value=value, name=name))
    if not misnamed:  # only the other server was found
        raise Problem(messages.NO_SERVER.format(name=name))
    if len(misnamed) == 1 and len(found) > 1:  # the others have the other server's name
        exam_build.note_name(aws, messages.EC2_INSTANCE, misnamed[0]["InstanceId"], name)
        return misnamed[0]
    raise Problem(messages.WHICH_SERVER.format(name=name))


def find_subnet(aws, name):
    """Return the public subnet or the private subnet of sales-vpc.

    Both carry the same tag, so only their names tell them apart. A subnet with
    the right name is found whether it has the tag or not. When one name is
    right, the other subnet is the one left with the tag. A subnet with a
    different name than the sheet's gets a remark.
    """
    subnet_names = (PUBLIC_SUBNET, PRIVATE_SUBNET)
    # Every subnet in sales-vpc with the tag or either name
    found = [
        subnet for subnet in aws.subnets(find_vpc(aws))
        if has_tag(subnet, TAG) or any(is_named(subnet, each) for each in subnet_names)
    ]
    right = [subnet for subnet in found if is_named(subnet, name)]
    if len(right) == 1:
        return right[0]
    if right:
        raise Problem(messages.MORE_SUBNETS.format(count=len(right), name=name))

    misnamed = [subnet for subnet in found if not any(is_named(subnet, each) for each in subnet_names)]
    if not found:
        key, value = TAG
        raise Problem(messages.NONE_FOUND_OR_NAMED.format(kind=messages.SUBNET, key=key, value=value, name=name))
    if not misnamed:  # only the other subnet was found
        raise Problem(messages.NO_SUBNET.format(name=name))
    if len(misnamed) == 1 and len(found) > 1:  # the others have the other subnet's name
        exam_build.note_name(aws, messages.SUBNET, misnamed[0]["SubnetId"], name)
        return misnamed[0]
    raise Problem(messages.WHICH_SUBNET.format(name=name))


def find_vpc(aws):
    """Return the VPC with the tag or the name. A VPC with a different name gets a remark."""
    vpc = aws.vpc_named(VPC, TAG)
    if not is_named(vpc, VPC):
        exam_build.note_name(aws, messages.VPC, vpc["VpcId"], VPC)
    return vpc


def find_bucket(aws):
    """Return the name of the S3 bucket with the tag or a name that starts as the sheet's does."""
    bucket = aws.bucket_named(BUCKET_START, TAG)
    if not bucket.startswith(BUCKET_START):
        exam_build.note_name(aws, messages.S3_BUCKET, bucket, BUCKET_NAME)
    return bucket


def root_volume(server):
    """Return the ID of the EBS volume that an EC2 instance starts from."""
    for mapping in server.get("BlockDeviceMappings", []):
        if mapping["DeviceName"] == server.get("RootDeviceName") and "Ebs" in mapping:
            return mapping["Ebs"]["VolumeId"]
    raise Problem(messages.NO_ROOT_VOLUME.format(instance=server["InstanceId"]))


def in_vpc(aws, server):
    """True if an EC2 instance is in sales-vpc. Raises a Problem if it is in another VPC."""
    vpc = find_vpc(aws)
    if server["VpcId"] == vpc["VpcId"]:
        return True
    raise Problem(messages.OTHER_VPC.format(
        instance=server["InstanceId"], found=server["VpcId"], name=VPC, wanted=vpc["VpcId"]))


def runs_in_vpc(aws, server):
    """True if an EC2 instance is running in sales-vpc."""
    state = server["State"]["Name"]
    if state != "running":
        raise Problem(messages.NOT_RUNNING.format(instance=server["InstanceId"], state=state))
    return in_vpc(aws, server)


def find_nat_gateway(aws):
    """Return the ID of the NAT gateway that the private subnet routes to."""
    subnet = find_subnet(aws, PRIVATE_SUBNET)
    nat_gateway = nat_gateway_route(aws.route_table(subnet))
    if nat_gateway:
        return nat_gateway
    raise Problem(messages.NO_WAY_OUT.format(subnet=subnet["SubnetId"]))


def all_rules(groups):
    """Return the inbound rules of several security groups as one set."""
    return set().union(*(inbound_rules(group) for group in groups))
