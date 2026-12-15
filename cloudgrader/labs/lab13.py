"""Lab 13: Designing and Building From Requirements (CLOUD-130).

The CLOUD-130 ticket lists no criteria, so the ones here are cg's own. They
are grouped under the ticket's four needs, and each need is worth the same.

The ticket gives the names and the tag. A resource is found by either one, so
a wrong name costs nothing.
"""

import messages
from aws import Problem, criterion, has_tag, inbound_rules, is_named, nat_gateway_route, routes_to_internet, rule_text

TICKETS = "CLOUD-130"
TAG = ("team", "events")
VPC = "events-vpc"
WEB_SERVER = "events-web-01"
DATABASE_HOST = "events-db-01"
BUCKET_START = "events-files-"
PAGE_TEXT = "Web server running"  # the heading of the page the web server gives
HTTP = 80
DATABASE_PORT = 5432  # PostgreSQL

# The ticket's needs
PAGE = "The page"
DATABASE = "The database host"
STORAGE = "The storage"
TAGS = "The tag"


# The page


@criterion("The web server runs in events-vpc.", need=PAGE)
def web_server_runs(aws):
    return runs_in_vpc(aws, find_server(aws, WEB_SERVER))


@criterion("The web server has a public IPv4 address.", need=PAGE)
def web_server_has_public_address(aws):
    aws.public_address(find_server(aws, WEB_SERVER))  # raises a Problem when there is none
    return True


@criterion("The web server's subnet routes 0.0.0.0/0 to the internet gateway of events-vpc.", need=PAGE)
def web_subnet_routes_to_internet(aws):
    server = find_server(aws, WEB_SERVER)
    in_vpc(aws, server)  # the default VPC has an internet gateway of its own
    if routes_to_internet(aws.route_table(server)):
        return True
    raise Problem(messages.NO_INTERNET_ROUTE.format(subnet=server["SubnetId"]))


@criterion("The web server's security group allows HTTP from any address.", need=PAGE)
def web_server_allows_http(aws):
    groups = aws.security_groups_on(find_server(aws, WEB_SERVER))
    # Any rule the ticket did not ask for is worth a look, but it costs nothing.
    others = all_rules(groups) - {("tcp", HTTP, HTTP, ("cidr", "0.0.0.0/0"))}
    if others:
        rules = ", ".join(sorted(rule_text(rule) for rule in others))
        aws.remarks.append(messages.OTHER_WEB_RULES.format(rules=rules))
    return any(aws.allows(group, port=HTTP, cidr="0.0.0.0/0") for group in groups)


@criterion("Anyone can open the page over HTTP at the web server's public address.", need=PAGE)
def page_opens(aws):
    # cg loads the page from CloudShell, which is outside the web server's network.
    return aws.page_shows(aws.public_address(find_server(aws, WEB_SERVER)), PAGE_TEXT)


# The database host


@criterion("The database host runs in events-vpc.", need=DATABASE)
def database_host_runs(aws):
    return runs_in_vpc(aws, find_server(aws, DATABASE_HOST))


@criterion("The database host has no public IPv4 address.", need=DATABASE)
def database_host_has_no_public_address(aws):
    server = find_server(aws, DATABASE_HOST)
    address = server.get("PublicIpAddress")
    if not address:
        return True
    raise Problem(messages.HAS_PUBLIC_ADDRESS.format(instance=server["InstanceId"], address=address))


@criterion(
    "The database host's security group allows only PostgreSQL from the web server's security group.", need=DATABASE)
def database_host_allows_only_web_server(aws):
    web_groups = [group["GroupId"] for group in find_server(aws, WEB_SERVER)["SecurityGroups"]]
    rules = all_rules(aws.security_groups_on(find_server(aws, DATABASE_HOST)))
    # One rule, with one source, that is one of the web server's security groups
    wanted = [{("tcp", DATABASE_PORT, DATABASE_PORT, ("security-group", group))} for group in web_groups]
    if rules in wanted:
        return True
    raise Problem(messages.NOT_ONLY_DATABASE_RULE.format(port=DATABASE_PORT))


@criterion("The database host is online in Session Manager.", need=DATABASE)
def database_host_is_online(aws):
    server = find_server(aws, DATABASE_HOST)
    if aws.session_manager_status(server) == "Online":
        return True
    raise Problem(messages.NOT_ONLINE.format(instance=server["InstanceId"]))


@criterion("The database host's subnet routes 0.0.0.0/0 to a NAT gateway.", need=DATABASE)
def database_subnet_routes_to_nat(aws):
    find_nat_gateway(aws)  # raises a Problem when there is no such route
    return True


@criterion("The NAT gateway is a zonal NAT gateway in the web server's subnet.", need=DATABASE)
def nat_gateway_is_public(aws):
    nat_gateway = aws.nat_gateway_with_id(find_nat_gateway(aws))
    subnet = find_server(aws, WEB_SERVER)["SubnetId"]
    if (
        nat_gateway["State"] == "available"
        and nat_gateway.get("AvailabilityMode") == "zonal"
        and nat_gateway.get("SubnetId") == subnet  # a regional one has no subnet
    ):
        return True
    raise Problem(messages.OTHER_NAT_GATEWAY.format(nat_gateway=nat_gateway["NatGatewayId"], subnet=subnet))


# The storage


@criterion("The bucket for the Events team's files exists.", need=STORAGE)
def bucket_exists(aws):
    aws.bucket_named(BUCKET_START, TAG)  # raises a Problem when there is none
    return True


@criterion("All four Block Public Access settings are on for the bucket.", need=STORAGE)
def bucket_is_private(aws):
    bucket = aws.bucket_named(BUCKET_START, TAG)
    if aws.blocks_public_access(bucket):
        return True
    raise Problem(messages.NOT_BLOCKED.format(bucket=bucket))


# The tag


@criterion("Everything built for CLOUD-130 carries the tag team = events.", need=TAGS)
def everything_has_the_tag(aws):
    key, value = TAG
    built = aws.everything_in(aws.vpc_named(VPC, TAG))
    missing = [name for name, resource in built if not has_tag(resource, TAG)]
    # A bucket that was never made has no tag to check. It costs the storage need only.
    for bucket in aws.buckets_named(BUCKET_START, TAG):
        if {"Key": key, "Value": value} not in aws.bucket_tags(bucket):
            missing.append(bucket)
    if not missing:
        return True
    raise Problem(messages.NOT_TAGGED.format(key=key, value=value, resources=", ".join(missing)))


# Lookups and checks the criteria share


def find_server(aws, name):
    """Return the web server or the database host.

    Both carry the same tag, so only their names tell them apart. When one name
    is right, the other server is the one left with the tag.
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
    if not misnamed:
        raise Problem(messages.NO_SERVER.format(name=name))
    if len(misnamed) == 1 and len(found) > 1:  # the others have the other server's name
        return misnamed[0]
    raise Problem(messages.WHICH_SERVER.format(name=name))


def in_vpc(aws, server):
    """True if an EC2 instance is in events-vpc. Raises a Problem if it is in another VPC."""
    vpc = aws.vpc_named(VPC, TAG)
    if server["VpcId"] == vpc["VpcId"]:
        return True
    raise Problem(messages.OTHER_VPC.format(
        instance=server["InstanceId"], found=server["VpcId"], name=VPC, wanted=vpc["VpcId"]))


def runs_in_vpc(aws, server):
    """True if an EC2 instance is running in events-vpc."""
    state = server["State"]["Name"]
    if state != "running":
        raise Problem(messages.NOT_RUNNING.format(instance=server["InstanceId"], state=state))
    return in_vpc(aws, server)


def find_nat_gateway(aws):
    """Return the ID of the NAT gateway that the database host's subnet routes to."""
    server = find_server(aws, DATABASE_HOST)
    nat_gateway = nat_gateway_route(aws.route_table(server))
    if nat_gateway:
        return nat_gateway
    raise Problem(messages.NO_WAY_OUT.format(subnet=server["SubnetId"]))


def all_rules(groups):
    """Return the inbound rules of several security groups as one set."""
    return set().union(*(inbound_rules(group) for group in groups))
