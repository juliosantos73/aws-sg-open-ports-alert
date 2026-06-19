import json
import logging
import os
import traceback
import urllib.request
from datetime import datetime

import boto3
from botocore.config import Config

SNS_TOPIC_ARN = os.environ.get('SNS_TOPIC_ARN', '')
SLACK_WEBHOOK_URL = os.environ.get('SLACK_WEBHOOK_URL', '')
DRY_RUN = os.environ.get('DRY_RUN', 'false').lower() == 'true'

OPEN_CIDRS = ('0.0.0.0/0', '::/0')

# Default sensitive ports — override via SENSITIVE_PORTS env var as "22,3306,5432"
_DEFAULT_PORTS = {
    22: 'SSH', 3389: 'RDP', 3306: 'MySQL', 5432: 'PostgreSQL',
    27017: 'MongoDB', 6379: 'Redis', 9200: 'Elasticsearch', 1521: 'Oracle DB',
}
_env_ports = os.environ.get('SENSITIVE_PORTS', '')
SENSITIVE_PORTS: dict[int, str] = (
    {int(p): str(p) for p in _env_ports.split(',') if p.strip().isdigit()}
    if _env_ports else _DEFAULT_PORTS
)

logger = logging.getLogger()
logger.setLevel(logging.INFO)
BOTO_CONFIG = Config(retries={'max_attempts': 3, 'mode': 'adaptive'})


def check_region(ec2_client, region_name: str) -> list[dict]:
    paginator = ec2_client.get_paginator('describe_security_groups')
    findings = []

    for page in paginator.paginate():
        for sg in page['SecurityGroups']:
            exposed = []
            for rule in sg.get('IpPermissions', []):
                from_port = rule.get('FromPort', 0)
                to_port = rule.get('ToPort', 65535)

                open_to_internet = any(
                    r.get('CidrIp') in OPEN_CIDRS
                    for r in rule.get('IpRanges', [])
                ) or any(
                    r.get('CidrIpv6') in OPEN_CIDRS
                    for r in rule.get('Ipv6Ranges', [])
                )

                if not open_to_internet:
                    continue

                for port, service in SENSITIVE_PORTS.items():
                    if from_port <= port <= to_port:
                        exposed.append({'port': port, 'service': service})

            if exposed:
                findings.append({
                    'region': region_name,
                    'sg_id': sg['GroupId'],
                    'sg_name': sg.get('GroupName', ''),
                    'vpc_id': sg.get('VpcId', ''),
                    'exposed_ports': exposed,
                })

    return findings


def build_message(all_findings: list[dict]) -> str:
    lines = [
        f"Security Group Open Ports Alert",
        f"",
        f"{len(all_findings)} security group(s) with sensitive ports open to 0.0.0.0/0 or ::/0:",
        "",
    ]
    for f in all_findings:
        ports_str = ', '.join(f"{p['port']}/{p['service']}" for p in f['exposed_ports'])
        lines.append(f"  {f['region']} — {f['sg_id']} ({f['sg_name']}) VPC: {f['vpc_id']}: {ports_str}")
    return '\n'.join(lines)


def send_sns(subject: str, message: str) -> None:
    if not SNS_TOPIC_ARN:
        logger.warning(json.dumps({'warning': 'SNS_TOPIC_ARN not configured, skipping'}))
        return
    sns = boto3.client('sns', config=BOTO_CONFIG)
    sns.publish(TopicArn=SNS_TOPIC_ARN, Subject=subject, Message=message)
    logger.info(json.dumps({'notification': 'sns', 'topic': SNS_TOPIC_ARN}))


def send_slack(all_findings: list[dict]) -> None:
    if not SLACK_WEBHOOK_URL:
        return
    fields = []
    for f in all_findings:
        ports_str = ', '.join(f"{p['port']}/{p['service']}" for p in f['exposed_ports'])
        fields.append({'title': f"{f['region']} — {f['sg_id']} ({f['sg_name']})", 'value': ports_str, 'short': False})
    payload = {
        'attachments': [{
            'color': '#FF0000',
            'title': f"SG Open Ports Alert — {len(all_findings)} group(s) found",
            'fields': fields,
            'footer': 'AWS Security Group Auditor',
        }]
    }
    data = json.dumps(payload).encode('utf-8')
    req = urllib.request.Request(SLACK_WEBHOOK_URL, data=data, headers={'Content-Type': 'application/json'}, method='POST')
    with urllib.request.urlopen(req, timeout=10) as resp:
        logger.info(json.dumps({'notification': 'slack', 'status': resp.status}))


def lambda_handler(event: dict, context) -> dict:
    dry_run = bool(event.get('dry_run', DRY_RUN))
    logger.info(json.dumps({'dry_run': dry_run, 'sensitive_ports': list(SENSITIVE_PORTS.keys())}))

    ec2_global = boto3.client('ec2', config=BOTO_CONFIG)
    regions = ec2_global.describe_regions(
        Filters=[{'Name': 'opt-in-status', 'Values': ['opt-in-not-required', 'opted-in']}]
    )['Regions']

    all_findings = []
    start_time = datetime.now()

    for region in regions:
        region_name = region['RegionName']
        try:
            ec2 = boto3.client('ec2', region_name=region_name, config=BOTO_CONFIG)
            findings = check_region(ec2, region_name)
            if findings:
                logger.info(json.dumps({'region': region_name, 'findings': findings}))
            all_findings.extend(findings)
        except Exception:
            logger.error(json.dumps({'region': region_name, 'error': traceback.format_exc()}))

    elapsed = round((datetime.now() - start_time).total_seconds(), 2)

    if not all_findings:
        logger.info(json.dumps({'result': 'no_findings', 'elapsed_seconds': elapsed}))
        return {'statusCode': 200, 'body': json.dumps({'result': 'no_findings'})}

    logger.info(json.dumps({'result': 'alert', 'count': len(all_findings), 'elapsed_seconds': elapsed}))

    if not dry_run:
        subject = f"SG Open Ports Alert — {len(all_findings)} group(s) found"
        try:
            send_sns(subject, build_message(all_findings))
        except Exception:
            logger.error(json.dumps({'notification': 'sns', 'error': traceback.format_exc()}))
        try:
            send_slack(all_findings)
        except Exception:
            logger.error(json.dumps({'notification': 'slack', 'error': traceback.format_exc()}))

    return {
        'statusCode': 200,
        'body': json.dumps({'result': 'alert', 'dry_run': dry_run, 'findings': all_findings}),
    }
