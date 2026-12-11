"""Midterm Practice Scenario (CLOUD-P1, CLOUD-P2).

Each criterion's text matches the two tickets word for word. When the tickets
change, this file changes in the same pass.

The tickets give the names and the tag team = hr. exam_build.py holds
how cg finds each piece of the build.
"""

from aws import criterion
from labs import exam_build

TICKETS = "CLOUD-P1, CLOUD-P2"
TAG = ("team", "hr")
SECURITY_GROUP = "careers-web-sg"
WEB_SERVER = "careers-web-01"
BUCKET_START = "careers-site-"
BUCKET_NAME = "careers-site-<initials>-<4 digits>"
PAGE_TEXT = "Job Applications"  # the heading of the page the web server gives
WEBSITE_FILE = "benefits.html"  # the bucket's index document
WEBSITE_TEXT = "Employee Benefits"  # the heading of that file's page

BUILD = exam_build.Build(TAG, SECURITY_GROUP, WEB_SERVER, BUCKET_START, BUCKET_NAME)


@criterion("The web server is running on EC2.")
def server_is_running(aws):
    return BUILD.find_server(aws)["State"]["Name"] == "running"


@criterion("Anyone can reach the web server over HTTP from any address.")
def http_from_anywhere(aws):
    return aws.allows(BUILD.find_group(aws), port=exam_build.HTTP_PORT, cidr="0.0.0.0/0")


@criterion("Anyone can open the Job Applications page over HTTP at the web server's public address.")
def web_page_opens(aws):
    # cg loads the page from CloudShell, which is outside the web server's network.
    return aws.page_shows(aws.public_address(BUILD.find_server(aws)), PAGE_TEXT)


@criterion("Only EC2 Instance Connect can reach the web server over SSH.")
def ssh_only_from_instance_connect(aws):
    return exam_build.ssh_only_from_instance_connect(aws, BUILD.find_group(aws))


@criterion("An administrator has connected through EC2 Instance Connect.")
def connected_through_instance_connect(aws):
    return exam_build.connected_through_instance_connect(aws, BUILD.find_server(aws))


@criterion("The Employee Benefits page's file, benefits.html, is in the bucket.")
def file_is_in_bucket(aws):
    return aws.holds_file(BUILD.find_bucket(aws), WEBSITE_FILE)


@criterion("Anyone can open the Employee Benefits page from the bucket's website endpoint with no sign-in.")
def website_page_opens(aws):
    # cg loads the page without signing in to AWS, as any visitor does.
    return aws.page_shows(aws.website_host(BUILD.find_bucket(aws)), WEBSITE_TEXT)


@criterion("The bucket policy allows only public reads of the bucket's objects.")
def policy_allows_only_public_reads(aws):
    return exam_build.policy_allows_only_public_reads(aws, BUILD.find_bucket(aws))
