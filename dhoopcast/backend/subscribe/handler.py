"""OWNER: B. Lambda: subscribe (Python 3.12, standard library + boto3 only)."""
import json

def handler(event, context):
    return {"statusCode": 200, "headers": {"Content-Type": "application/json"},
            "body": json.dumps({"todo": "subscribe"})}
