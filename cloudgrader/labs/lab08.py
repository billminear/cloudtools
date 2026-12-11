"""Lab 8: Tracing a Request With Network Tools (CLOUD-08).

Each criterion's text matches the CLOUD-08 ticket word for word.
When the ticket changes, this file changes in the same pass.

CloudTrail Event history shows the order of the drill: the HTTP rule
removed and added back, a connection, then the stop and start.
"""

import messages
from aws import Problem, criterion, inbound_rules

TICKETS = "CLOUD-08"
TAG = ("lab", "03")  # the web server and its security group come from Lab 3
PAGE_TEXT = "Support Portal"  # the heading of the support portal page
HTTP = 80
SSH = 22


@criterion("The web server's HTTP firewall rule was removed and then added back.")
def http_rule_was_restored(aws):
    http_added_back(aws)  # raises a Problem when it did not happen
    return True


@criterion("An administrator connected to the web server during the drill.")
def connected_during_drill(aws):
    # Each EC2 Instance Connect session sends the EC2 instance a key first.
    # A connection from before the drill does not count.
    aws.first_event("SendSSHPublicKey", server_id(aws), after=http_removed(aws))
    return True


@criterion("The web server was stopped and started after the HTTP rule was added back.")
def server_was_restarted(aws):
    restarted(aws)
    return True


@criterion("Anyone can open the page over HTTP at the web server's public address.")
def page_opens(aws):
    # cg loads the page from CloudShell, which is outside the web server's network.
    server = aws.instance(tag=TAG)
    return aws.page_shows(aws.public_address(server), PAGE_TEXT)


@criterion("No administrator connected to the web server after the stop and start.")
def no_connection_after_restart(aws):
    restarted(aws)  # with no stop and start, there is nothing to check
    # The last start counts. Each new lab session starts the server again.
    server = server_id(aws)
    last_start = aws.event_times("StartInstances", server)[-1]
    if any(time > last_start for time in aws.event_times("SendSSHPublicKey", server)):
        raise Problem(messages.CONNECTED_AFTER_START.format(instance=server))
    return True


@criterion("The web server has the firewall rules it had before the drill.")
def rules_are_restored(aws):
    group = aws.security_group(tag=TAG)
    prefix_list = aws.instance_connect_prefix_list()
    wanted = {
        ("tcp", HTTP, HTTP, ("cidr", "0.0.0.0/0")),
        ("tcp", SSH, SSH, ("prefix-list", prefix_list)),
    }
    if inbound_rules(group) == wanted:
        return True
    raise Problem(messages.OTHER_RULES.format(
        group=group["GroupId"], wanted=f"TCP {HTTP} from 0.0.0.0/0 and TCP {SSH} from {prefix_list}"))


# The steps of the drill, in order. Each returns when the step happened.
# A step that did not happen raises a Problem.


def http_removed(aws):
    group = aws.security_group(tag=TAG)["GroupId"]
    return aws.first_event("RevokeSecurityGroupIngress", group, port=HTTP)


def http_added_back(aws):
    group = aws.security_group(tag=TAG)["GroupId"]
    return aws.first_event("AuthorizeSecurityGroupIngress", group, after=http_removed(aws), port=HTTP)


def restarted(aws):
    server = server_id(aws)
    stopped = aws.first_event("StopInstances", server, after=http_added_back(aws))
    return aws.first_event("StartInstances", server, after=stopped)


def server_id(aws):
    return aws.instance(tag=TAG)["InstanceId"]
