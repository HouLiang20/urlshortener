import os

from app.main import client, table

if os.environ.get("DYNAMODB_ENDPOINT") != "http://dynamodb:8000":
    raise SystemExit("Local DynamoDB only")

db = client()
try:
    db.create_table(
        TableName=table(),
        AttributeDefinitions=[{"AttributeName": "code", "AttributeType": "S"}],
        KeySchema=[{"AttributeName": "code", "KeyType": "HASH"}],
        BillingMode="PAY_PER_REQUEST",
    )
except db.exceptions.ResourceInUseException:
    pass
db.get_waiter("table_exists").wait(TableName=table(), WaiterConfig={"Delay": 1})
