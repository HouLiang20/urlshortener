import os
import secrets
import string
from functools import lru_cache

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from fastapi import Depends, FastAPI, HTTPException, Path
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, HttpUrl

app = FastAPI(title="URL Shortener")
BASE_URL = os.environ.get("BASE_URL", "http://localhost:8000").rstrip("/")
ALPHABET = string.ascii_letters + string.digits


class Link(BaseModel):
    url: HttpUrl


@lru_cache
def client():
    return boto3.client(
        "dynamodb",
        endpoint_url=os.getenv("DYNAMODB_ENDPOINT"),
        region_name=os.getenv("AWS_REGION", "ap-southeast-2"),
    )


def table():
    return os.environ.get("TABLE_NAME", "url-shortener")


@app.get("/health")
def health():
    return {"status": "healthy"}


def generate_code():
    return "".join(secrets.choice(ALPHABET) for _ in range(8))


@app.post("/api/shorten", status_code=201)
def shorten(link: Link, db=Depends(client)):
    url = str(link.url)
    for _ in range(5):
        code = generate_code()
        try:
            db.put_item(
                TableName=table(),
                Item={"code": {"S": code}, "url": {"S": url}},
                ConditionExpression="attribute_not_exists(#key)",
                ExpressionAttributeNames={"#key": "code"},
            )
        except ClientError as error:
            if error.response["Error"]["Code"] == "ConditionalCheckFailedException":
                continue
            raise HTTPException(503, "Storage unavailable") from error
        except BotoCoreError as error:
            raise HTTPException(503, "Storage unavailable") from error
        return {"short_code": code, "short_url": f"{BASE_URL}/{code}", "original_url": url}
    raise HTTPException(503, "Could not allocate a code")


@app.get("/{code}", response_class=RedirectResponse, status_code=302)
def redirect(code: str = Path(pattern="^[a-zA-Z0-9]{8}$"), db=Depends(client)):
    try:
        result = db.get_item(
            TableName=table(), Key={"code": {"S": code}}, ConsistentRead=True
        )
    except (ClientError, BotoCoreError) as error:
        raise HTTPException(503, "Storage unavailable") from error
    if "Item" not in result:
        raise HTTPException(404, "Link not found")
    return RedirectResponse(result["Item"]["url"]["S"], status_code=302)
