"""Lab 12: Creating a Budget and Pricing a Stack (CLOUD-120, CLOUD-121).

Each criterion's text matches its ticket word for word.
When a ticket changes, this file changes in the same pass.
"""

import messages
from aws import Problem, criterion

TICKETS = "CLOUD-120, CLOUD-121"
TAG = ("lab", "12")
BUDGET = "monthly-cost"
AMOUNT = 5  # dollars a month
TOPIC = "ops-alerts"
ACTUAL_THRESHOLD = 80  # percent of the budget
FORECASTED_THRESHOLD = 100


# CLOUD-120


@criterion('The account has a monthly cost budget of $5 named "monthly-cost".')
def budget_exists(aws):
    budget = aws.budget(BUDGET)
    # A budget with a different amount for each month has no BudgetLimit.
    limit = budget.get("BudgetLimit", {"Amount": "0", "Unit": "USD"})
    if (
        budget["BudgetType"] == "COST"
        and budget["TimeUnit"] == "MONTHLY"
        and limit["Unit"] == "USD"
        and float(limit["Amount"]) == AMOUNT  # AWS sends the amount as text, such as "5.0"
    ):
        return True
    raise Problem(messages.OTHER_BUDGET.format(name=BUDGET, amount=AMOUNT))


@criterion("The budget carries the tag lab = 12.")
def budget_has_tag(aws):
    aws.budget(BUDGET)  # with no budget, the report says so
    key, value = TAG
    if {"Key": key, "Value": value} in aws.budget_tags(BUDGET):
        return True
    raise Problem(messages.NO_BUDGET_TAG.format(name=BUDGET, key=key, value=value))


@criterion("The budget notifies ops-alerts when actual spend passes 80 percent.")
def actual_spend_notifies(aws):
    return notifies_topic(aws, "ACTUAL", ACTUAL_THRESHOLD)


@criterion("The budget notifies ops-alerts when forecasted spend passes 100 percent.")
def forecasted_spend_notifies(aws):
    return notifies_topic(aws, "FORECASTED", FORECASTED_THRESHOLD)


# CLOUD-121. No AWS call can read the estimate or the notes file.


@criterion(
    "The estimate prices portal-web-02 with its root volume, its public IPv4 address, "
    "and the planned bucket, On-Demand in US East (N. Virginia).",
    instructor=True,
)
def estimate_is_complete(aws):
    """Checked in the estimate's PDF."""


@criterion("The notes file holds the estimate's On-Demand and Savings Plan monthly totals.", instructor=True)
def notes_hold_totals(aws):
    """Checked in the notes file."""


# A check two criteria share


def notifies_topic(aws, kind, threshold):
    """True if the budget notifies the topic when this kind of spend passes this percentage."""
    aws.budget(BUDGET)  # with no budget, the report says so
    details = {"name": BUDGET, "kind": kind.lower(), "threshold": threshold}
    if not any(is_alert(alert, kind, threshold) for alert in aws.budget_alerts(BUDGET)):
        raise Problem(messages.NO_BUDGET_ALERT.format(**details))
    wanted = {"SubscriptionType": "SNS", "Address": aws.topic(TOPIC)}
    if wanted in aws.alert_subscribers(BUDGET, kind, threshold):
        return True
    raise Problem(messages.BUDGET_NOT_NOTIFYING.format(topic=TOPIC, **details))


def is_alert(alert, kind, threshold):
    """True if a budget's alert is for this kind of spend above this percentage."""
    return (
        alert["NotificationType"] == kind
        and alert["ComparisonOperator"] == "GREATER_THAN"
        and alert["Threshold"] == threshold
        # With no ThresholdType, the threshold is a percentage.
        and alert.get("ThresholdType", "PERCENTAGE") == "PERCENTAGE"
    )
