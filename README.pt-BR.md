# aws-sg-open-ports-alert

🌐 [English](README.md) | [Português](README.pt-BR.md)

![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)
![Python 3.12](https://img.shields.io/badge/Python-3.12-blue?logo=python)
![AWS Lambda](https://img.shields.io/badge/AWS-Lambda-orange?logo=amazon-aws)

Uma função AWS Lambda que **varre Security Groups em todas as regiões** em busca de regras de entrada que expõem portas sensíveis para a internet (`0.0.0.0/0` ou `::/0`), e envia alertas via **SNS (e-mail)** e/ou **Slack**.

---

## Como funciona

```
EventBridge (cron diário) ──► Lambda ──► describe_security_groups (todas as regiões)
                                     │       └── verifica regras inbound com 0.0.0.0/0 em portas sensíveis
                                     │
                                     └── (se porta exposta encontrada)
                                         ├──► SNS Topic ──► E-mail
                                         └──► Slack Webhook
```

**Portas sensíveis monitoradas por padrão:**

| Porta | Serviço        |
|-------|----------------|
| 22    | SSH            |
| 3389  | RDP            |
| 3306  | MySQL          |
| 5432  | PostgreSQL     |
| 27017 | MongoDB        |
| 6379  | Redis          |
| 9200  | Elasticsearch  |
| 1521  | Oracle DB      |

> A lista de portas é totalmente configurável via variável de ambiente.

---

## Funcionalidades

- Varre **todos os Security Groups em todas as regiões habilitadas**
- Verifica regras abertas IPv4 (`0.0.0.0/0`) e IPv6 (`::/0`)
- Lista de portas sensíveis configurável via `SENSITIVE_PORTS`
- Alertas via **SNS (e-mail)** e/ou **Slack webhook**
- Chamadas paginadas — funciona em qualquer escala
- Logs JSON estruturados — compatíveis com CloudWatch Insights
- Modo dry run — lista os achados sem enviar notificações

---

## Pré-requisitos

- Uma conta AWS
- Python 3.12+ (somente para desenvolvimento local)
- AWS CLI configurado (opcional)

---

## 1. Criar o tópico SNS (opcional)

```bash
TOPIC_ARN=$(aws sns create-topic --name sg-open-ports-alert --query TopicArn --output text)
aws sns subscribe --topic-arn "$TOPIC_ARN" --protocol email --notification-endpoint seu@email.com
echo "Topic ARN: $TOPIC_ARN"
```

---

## 2. Criar o IAM execution role

**Policy document** — salve como `sg-alert-policy.json`:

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
      "Resource": "<arn-do-seu-topico-sns>"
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

## 3. Deploy da função Lambda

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

## 4. Configurar a regra do EventBridge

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

## Configuração

| Variável           | Padrão                   | Descrição                                                   |
|--------------------|--------------------------|-------------------------------------------------------------|
| `SENSITIVE_PORTS`  | Padrão (22,3389,3306...)  | Portas separadas por vírgula, ex: `22,3306,5432`            |
| `SNS_TOPIC_ARN`    | _(vazio)_                | ARN do tópico SNS para notificações                         |
| `SLACK_WEBHOOK_URL`| _(vazio)_                | URL do webhook do Slack                                     |
| `DRY_RUN`          | `false`                  | Defina como `true` para listar achados sem enviar alertas   |

---

## Testes

```bash
aws lambda invoke \
  --function-name sg-open-ports-alert \
  --payload '{"dry_run":true}' \
  --cli-binary-format raw-in-base64-out \
  response.json && cat response.json
```

---

## Exemplo de resposta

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

## Desenvolvimento local

```bash
pip install -r requirements-dev.txt
python -c "from lambda_function import lambda_handler; print(lambda_handler({'dry_run': True}, None))"
```

---

## Contribuindo

1. Faça um fork do repositório
2. Crie uma branch: `git checkout -b feature/sua-feature`
3. Faça commit, push e abra um Pull Request

---

## Licença

[MIT](LICENSE) — © Júlio César Santos
