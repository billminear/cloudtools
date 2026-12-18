"""Lab 2: Launching an EC2 Web Server (CLOUD-20).

Each criterion's text matches the CLOUD-20 ticket word for word.
When the ticket changes, this file changes in the same pass.
"""

from aws import criterion

TICKETS = "CLOUD-20"
TAG = ("lab", "02")
PAGE_TEXT = "Web server running"  # the heading of the page the web server gives


@criterion("The test web server is running on EC2.")
def server_is_running(aws):
    instance = aws.instance(tag=TAG)
    return instance["State"]["Name"] == "running"


@criterion("Anyone can open a page over HTTP at the test web server's public address.")
def page_opens(aws):
    # cg loads the page from CloudShell, which is outside the web server's network.
    instance = aws.instance(tag=TAG)
    return aws.page_shows(aws.public_address(instance), PAGE_TEXT)
