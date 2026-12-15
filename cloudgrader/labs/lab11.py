"""Lab 11: Monitoring With CloudWatch Alarms (CLOUD-110, CLOUD-111).

Each criterion's text matches its ticket word for word.
When a ticket changes, this file changes in the same pass.
"""

import messages
from aws import Problem, criterion

TICKETS = "CLOUD-110, CLOUD-111"
SERVER_TAG = ("lab", "10")  # the web server comes from Lab 10
WEB_SERVER = "portal-web-02"
TOPIC = "ops-alerts"
ALARM = "portal-web-02-cpu-high"
METRIC = "CPUUtilization"
STATISTIC = "Average"
PERIOD = 300  # five minutes, in seconds
THRESHOLD = 30  # percent


# CLOUD-110


@criterion("The topic ops-alerts has a confirmed email subscription.")
def subscription_is_confirmed(aws):
    for subscription in aws.subscriptions(aws.topic(TOPIC)):
        # Until it is confirmed, a subscription has the word PendingConfirmation in place of an ARN.
        if subscription["Protocol"] == "email" and subscription["SubscriptionArn"].startswith("arn:"):
            return True
    raise Problem(messages.NO_SUBSCRIPTION.format(topic=TOPIC))


@criterion("The alarm portal-web-02-cpu-high watches portal-web-02's average CPU use over five minutes.")
def alarm_watches_cpu(aws):
    alarm = aws.alarm(ALARM)
    server = aws.instance(tag=SERVER_TAG, name=WEB_SERVER)["InstanceId"]
    wanted = {
        "Namespace": "AWS/EC2",
        "MetricName": METRIC,
        "Dimensions": [{"Name": "InstanceId", "Value": server}],
        "Statistic": STATISTIC,
        "Period": PERIOD,
    }
    if has_settings(alarm, wanted):
        return True
    raise Problem(messages.OTHER_METRIC.format(
        alarm=ALARM, statistic=STATISTIC, metric=METRIC, period=PERIOD, instance=server))


@criterion("The alarm goes into ALARM above 30 percent CPU use on one data point.")
def alarm_has_threshold(aws):
    alarm = aws.alarm(ALARM)
    wanted = {"ComparisonOperator": "GreaterThanThreshold", "Threshold": THRESHOLD, "EvaluationPeriods": 1}
    # With no DatapointsToAlarm, the alarm uses its EvaluationPeriods.
    if has_settings(alarm, wanted) and alarm.get("DatapointsToAlarm", 1) == 1:
        return True
    raise Problem(messages.OTHER_THRESHOLD.format(alarm=ALARM, threshold=THRESHOLD))


@criterion("The alarm is set to notify ops-alerts.")
def alarm_notifies_topic(aws):
    alarm = aws.alarm(ALARM)
    if alarm["ActionsEnabled"] and aws.topic(TOPIC) in alarm["AlarmActions"]:
        return True
    raise Problem(messages.NOT_NOTIFYING.format(alarm=ALARM, topic=TOPIC))


@criterion("The alarm went into ALARM.")
def alarm_went_off(aws):
    changes = aws.alarm_history(aws.alarm(ALARM), "StateUpdate")
    if any(change["newState"]["stateValue"] == "ALARM" for change in changes):
        return True
    raise Problem(messages.NO_ALARM_STATE.format(alarm=ALARM))


@criterion("The alarm sent its notification to ops-alerts.")
def alarm_sent_notification(aws):
    actions = aws.alarm_history(aws.alarm(ALARM), "Action")
    topic = aws.topic(TOPIC)
    if any(action.get("actionState") == "Succeeded" and action.get("notificationResource") == topic for action in actions):
        return True
    raise Problem(messages.NO_NOTIFICATION.format(alarm=ALARM, topic=TOPIC))


# CLOUD-111


@criterion("The AWS CLI listed the account's lab tags.")
def tags_were_listed(aws):
    return aws.tags_listed_with_cli("lab")


# A check two criteria share


def has_settings(alarm, wanted):
    """True if an alarm has every one of these settings."""
    return all(alarm.get(name) == value for name, value in wanted.items())
