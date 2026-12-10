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
CALLS_HEADING = "The AWS calls cg made"
CALLS_INTRO = "Each call shows the AWS CLI command that does the same thing, then what AWS returned."
CALL_ERROR = "AWS returned an error:"

# Notes for a FAIL, shown in the report
AWS_ERROR = "AWS returned an error. It is shown under the AWS calls."
CG_ERROR = "cg hit an error of its own: {error}. Tell your instructor."
NONE_FOUND = "No {kind} has the tag {key} = {value}."
MORE_THAN_ONE = "{count} {kinds} have the tag {key} = {value}. Only one should. Delete the extras, or remove their {key} tag."
NO_PREFIX_LIST = "AWS did not return the prefix list {name}."
NO_EVENT_YET = "CloudTrail has no {event} event for {resource} yet. A new event can take a few minutes to appear. Run cg again in a few minutes."

# Names for the kinds of resources, as the notes above use them
SECURITY_GROUP = "security group"
SECURITY_GROUPS = "security groups"
EC2_INSTANCE = "EC2 instance"
EC2_INSTANCES = "EC2 instances"
