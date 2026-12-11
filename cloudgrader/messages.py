"""Every string cg shows on screen or in a report, except the criteria.

The criteria live in each lab's check file, worded exactly as the ticket
words them. Everything else cg shows is here, so all of it can be
reworded in one pass. Keep each {name} in braces: the code fills it in.
"""

# Starting cg
USAGE = "Usage: cg <lab number>. Example: cg 3"
NOT_A_LAB = "There is no Lab {text}. Use a lab number from 1 to {last}."
NO_CHECK_FILE = "cg cannot grade Lab {lab} yet."

# The version check
BEHIND = "This copy of cloudtools is out of date. cg graded nothing."
RUN_TO_UPDATE = "Run this command, then run cg again:"
PULL_COMMAND = "git -C ~/cloudtools pull"
CANNOT_CHECK = "cg could not check GitHub for updates. cg graded nothing."
TRY_AGAIN = "Run cg again in a minute."

# The AWS account
NO_ACCOUNT = "cg could not read your AWS account. cg graded nothing."
START_SESSION = "Start your lab session, then run cg in AWS CloudShell."

# The screen and the top of the report
TITLE = "cloudgrader {version} · Lab {lab} · {tickets}"
ACCOUNT_LINE = "Account {account} · {time}"
PASS = "PASS"
FAIL = "FAIL"
SCORE = "Score {score} / 10   {bar}   {met} of {graded} criteria met"
SEE_REPORT = "The report says why each FAIL failed."
SAVED = "Saved {path}. Upload it to Blackboard."
CANNOT_SAVE = "cg could not save the report: {error}"

# Only in the report
CALLER_LINE = "Signed in as {arn}"
POINTER = "The criteria are your ticket's acceptance criteria."
RUN_OFTEN = "Run cg as often as you like. The last run counts."
RUN_AGAIN = "To run it again:"
NOTES_HEADING = "Why each FAIL failed"
CALLS_HEADING = "The calls cg made"
CALLS_INTRO = "Each call shows the command that does the same thing, then what it returned."
CALL_ERROR = "The call failed:"

# Notes for a FAIL, shown in the report
AWS_ERROR = "AWS returned an error. It is shown under the calls cg made."
CG_ERROR = "cg hit an error of its own: {error}. Tell your instructor."
NONE_FOUND = "No {kind} has the tag {key} = {value}."
MORE_THAN_ONE = "{count} {kinds} have the tag {key} = {value}. Only one should. Delete the extras, or remove their {key} tag."
NAMED_IN_VPC = "{kind} named {name} in the VPC {vpc}"
NO_PREFIX_LIST = "AWS did not return the prefix list {name}."
NO_EVENT_YET = "CloudTrail has no {event} event for {resource} yet. A new event can take a few minutes to appear. Run cg again in a few minutes."
NO_EVENT_AFTER = "CloudTrail has no {event} event for {resource} after {time} yet. A new event can take a few minutes to appear. Run cg again in a few minutes."
EVENT_FOR_PORT = "{event} (port {port})"
CONNECTED_AFTER_START = "CloudTrail has a SendSSHPublicKey event for the EC2 instance {instance} after it last started. Stop the EC2 instance and start it again. Do not connect to it. Then run cg again."
OTHER_RULES = "The security group {group} should have only these inbound rules: {wanted}. Its rules are shown under the calls cg made."
OTHER_SUBNETS = "The VPC {vpc} should have {count} subnets. Each one should have a /24 block inside {block}. Its subnets are shown under the calls cg made."
OTHER_ZONE = "The subnet {subnet} is in {found}. It should be in {wanted}."
NO_INTERNET_ROUTE = "The route table of the subnet {subnet} has no active 0.0.0.0/0 route to an internet gateway."
NO_AUTO_ASSIGN = "Auto-assign public IPv4 address is off for the subnet {subnet}."
NO_ROUTE_TABLE = "The subnet {subnet} has no route table of its own. It uses the main route table of its VPC."
OTHER_ROUTES = "The route table of the subnet {subnet} should hold only the local route. Its routes are shown under the calls cg made."
NO_PUBLIC_ADDRESS = "The EC2 instance {instance} has no public IPv4 address."
PAGE_DID_NOT_LOAD = "The page at {url} did not load. The error is shown under the calls cg made."
PAGE_TEXT_MISSING = "The page at {url} loaded, but it does not show the text: {text}"
NOT_ATTACHED = "The EBS volume {volume} is not attached to the EC2 instance {instance}."
NOT_COMPLETED = "The EBS snapshot {snapshot} reads {state}. It should read completed."
OTHER_VOLUME = "The EBS snapshot {snapshot} was taken of a different EBS volume, {found}. It should be of {wanted}."
NO_VOLUME_FROM = "No EBS volume was made from the EBS snapshot {snapshot}."
NOT_AVAILABLE = "The AMI {image} reads {state}. It should read available."
OTHER_IMAGE = "The EC2 instance {instance} was launched from a different AMI, {found}. It should be launched from {wanted}."
NOT_ONE_VERSION = "The S3 bucket {bucket} should hold one version of {file}, the original, and no delete markers. It holds {versions} versions and {markers} delete markers. They are shown under the calls cg made."
VERSIONING_OFF = "Versioning is not on for the S3 bucket {bucket}."
NO_FILE = "The S3 bucket {bucket} holds no file named {file}."
NO_BUCKET_POLICY = "The S3 bucket {bucket} has no bucket policy."
NOT_ONLY_PUBLIC_READ = "The bucket policy on the S3 bucket {bucket} should hold one thing: an Allow of s3:GetObject for anyone on {resource}. The policy is shown under the calls cg made."
NO_POLICY = "The account has no customer managed policy named {name}."
NOT_ONLY_READ = "The policy {name} should allow one thing: s3:GetObject on {resource}. The policy is shown under the calls cg made. To change it, delete it and create it again."
NOT_ONLY_PUBLIC_FILE = "The bucket policy on the S3 bucket {bucket} should let anyone read one file, {resource}. It should allow nothing else. The policy is shown under the calls cg made."
NO_DELETE_DENY = "The bucket policy on the S3 bucket {bucket} does not deny s3:DeleteObject to everyone on {resource}. The policy is shown under the calls cg made."

# Names for the kinds of resources, as the notes above use them
SECURITY_GROUP = "security group"
SECURITY_GROUPS = "security groups"
VPC = "VPC"
VPCS = "VPCs"
SUBNET = "subnet"
SUBNETS = "subnets"
EC2_INSTANCE = "EC2 instance"
EC2_INSTANCES = "EC2 instances"
EBS_VOLUME = "EBS volume"
EBS_VOLUMES = "EBS volumes"
EBS_SNAPSHOT = "EBS snapshot"
EBS_SNAPSHOTS = "EBS snapshots"
AMI = "AMI"
AMIS = "AMIs"
S3_BUCKET = "S3 bucket"
S3_BUCKETS = "S3 buckets"
