# aws-sg-open-ports-alert

🌐 [English](README.md) | [Português](README.pt-BR.md)

![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)
![Python 3.12](https://img.shields.io/badge/Python-3.12-blue?logo=python)
![AWS Lambda](https://img.shields.io/badge/AWS-Lambda-orange?logo=amazon-aws)

An AWS Lambda function that **scans Security Groups across all regions** for inbound rules that expose sensitive ports to the internet (`0.0.0.0/0` or `::/0`), and sends alerts via **SNS (email)** and/or **Slack**.

---

## How it works

```
EventBridge (daily cron) ──► Lambda ──► describe_security_groups (all regions)
                                    │       └── check inbound rules for 0.0.0.0/0 on sensitive ports
                                    │
                                    └── (if exposed port found)
                                        ├──► SNS Topic ──► Email
                                        └──► Slack Webhook
```

**Default sensitive ports monitored:**

| Port  | Service        |
|-------|----------------|
| 22    | SSH            |
| 3389  | RDP            |
| 3306  | MySQL          |
| 5432  | PostgreSQL     |
| 27017 | MongoDB        |
| 6379  | Redis          |
| 9200  | Elasticsearch  |
| 1521  | Oracle DB      |

> The port list is fully configurable via environment variable.

---

## Features

- Scans **all Security Groups in all enabled regions**
- Checks both IPv4 (`0.0.0.0/0`) and IPv6 (`::/0`) open rules
- Configurable list of sensitive ports via `SENSITIVE_PORTS` env var
- Alerts via **SNS (email)** and/or **Slack webhook**
- Paginated API calls — works at any scale
- Structured JSON logs — compatible with CloudWatch Insights
- Dry run mode — lists findings without sending notifications

---

## Prerequisites

- An AWS account
- Python 3.12+ (for local development only)
- AWS CLI configured (optional)

---

## 1. Create the SNS topic (optional)

```bash
TOPIC_ARN=$(aws sns create-topic --name sg-open-ports-alert --query TopicArn --output text)
aws sns subscribe --topic-arn "$TOPIC_ARN" --protocol email --notification-endpoint your@email.com
echo "Topic ARN: $TOPIC_ARN"
```

---

## 2. Create the IAM execution role

**Policy document** — save as `sg-alert-policy.json`:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": ["ec2:DescribeRegions", "ec2:DescribeSecurityGroups"],
      "Resource": "*"
    },
    {
      "Effect": "Allow",
      "Action": ["sns:Publish"],
      "Resource": "<your-sns-topic-arn>"
    },
    {
      "Effect": "Allow",
      "Action": ["logs:CreateLogGroup", "logs:CreateLogStream", "logs:PutLogEvents"],
      "Resource": "arn:aws:logs:*:*:*"
    }
  ]
}
```

```bash
aws iam create-role --role-name sg-alert-role \
  --assume-role-policy-document '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"lambda.amazonaws.com"},"Action":"sts:AssumeRole"}]}'

aws iam put-role-policy --role-name sg-alert-role \
  --policy-name sg-alert-policy --policy-document file://sg-alert-policy.json
```

---

## 3. Deploy the Lambda function

```bash
zip lambda_function.zip lambda_function.py
ROLE_ARN=$(aws iam get-role --role-name sg-alert-role --query Role.Arn --output text)

aws lambda create-function \
  --function-name sg-open-ports-alert \
  --runtime python3.12 --role "$ROLE_ARN" \
  --handler lambda_function.lambda_handler \
  --zip-file fileb://lambda_function.zip --timeout 300
```

---

## 4. Configure the EventBridge rule

```bash
LAMBDA_ARN=$(aws lambda get-function --function-name sg-open-ports-alert --query Configuration.FunctionArn --output text)

aws events put-rule --name SGOpenPortsAlert \
  --schedule-expression "cron(0 8 * * ? *)" --state ENABLED

aws events put-targets --rule SGOpenPortsAlert --targets "Id=1,Arn=$LAMBDA_ARN"

aws lambda add-permission --function-name sg-open-ports-alert \
  --statement-id AllowEventBridge --action lambda:InvokeFunction \
  --principal events.amazonaws.com \
  --source-arn $(aws events describe-rule --name SGOpenPortsAlert --query RuleArn --output text)
```

---

## Configuration

| Variable          | Default                          | Description                                              |
|-------------------|----------------------------------|----------------------------------------------------------|
| `SENSITIVE_PORTS` | `22,3389,3306,5432,...` (default)| Comma-separated port numbers to monitor, e.g. `22,3306` |
| `SNS_TOPIC_ARN`   | _(none)_                         | SNS topic ARN for email notifications                    |
| `SLACK_WEBHOOK_URL`| _(none)_                        | Slack incoming webhook URL                               |
| `DRY_RUN`         | `false`                          | Set to `true` to log findings without sending alerts     |

**Custom ports example:**

```bash
aws lambda update-function-configuration \
  --function-name sg-open-ports-alert \
  --environment "Variables={SENSITIVE_PORTS=22,3306,5432,SNS_TOPIC_ARN=arn:aws:sns:...}"
```

---

## Testing

```bash
aws lambda invoke \
  --function-name sg-open-ports-alert \
  --payload '{"dry_run":true}' \
  --cli-binary-format raw-in-base64-out \
  response.json && cat response.json
```

---

## Example response

```json
{
  "result": "alert",
  "dry_run": false,
  "findings": [
    {
      "region": "us-east-1",
      "sg_id": "sg-0abc123",
      "sg_name": "web-servers",
      "vpc_id": "vpc-0def456",
      "exposed_ports": [
        { "port": 22,   "service": "SSH"   },
        { "port": 3306, "service": "MySQL" }
      ]
    }
  ]
}
```

---

## Monitoring

```
fields @timestamp, region, sg_id, sg_name, exposed_ports
| filter ispresent(findings)
| sort @timestamp desc
```

---

## Local development

```bash
pip install -r requirements-dev.txt
python -c "from lambda_function import lambda_handler; print(lambda_handler({'dry_run': True}, None))"
```

---

## Contributing

1. Fork the repository
2. Create a branch: `git checkout -b feature/your-feature`
3. Commit and push, then open a Pull Request

---

## License

[MIT](LICENSE) — © Júlio César Santos

