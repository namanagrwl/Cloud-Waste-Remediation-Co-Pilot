import boto3
from botocore.exceptions import ClientError
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

app = FastAPI(title="RDS Stop Runner")


class RDSRequest(BaseModel):
    db_instance_id: str
    region: str
    dry_run: bool = False


def _client_error_to_http(e: ClientError) -> HTTPException:
    code = e.response.get("Error", {}).get("Code", "")
    message = e.response.get("Error", {}).get("Message", "AWS error")
    if code in {"DBInstanceNotFound", "DBInstanceNotFoundFault"}:
        return HTTPException(status_code=404, detail=message)
    if code in {"AccessDenied", "AccessDeniedException", "UnauthorizedOperation"}:
        return HTTPException(status_code=403, detail=message)
    return HTTPException(status_code=400, detail=message)


def _get_db_instance(rds_client, db_instance_id: str) -> dict:
    response = rds_client.describe_db_instances(DBInstanceIdentifier=db_instance_id)
    instances = response.get("DBInstances", [])
    if not instances:
        raise HTTPException(status_code=404, detail="DB instance not found")
    return instances[0]


def _has_prod_tag(rds_client, arn: str) -> bool:
    tag_response = rds_client.list_tags_for_resource(ResourceName=arn)
    tags = {
        tag.get("Key", "").lower(): tag.get("Value", "").lower()
        for tag in tag_response.get("TagList", [])
    }
    return tags.get("environment") == "prod"


@app.post("/aws/validate_rds")
def validate_rds(req: RDSRequest):
    try:
        rds = boto3.client("rds", region_name=req.region)
        db = _get_db_instance(rds, req.db_instance_id)
        db_arn = db.get("DBInstanceArn", "")
        db_status = db.get("DBInstanceStatus", "unknown")
        engine = db.get("Engine", "")

        if db_arn and _has_prod_tag(rds, db_arn):
            raise HTTPException(status_code=403, detail="Production DB cannot be stopped")

        if db_status == "stopped":
            return {
                "db_instance_id": req.db_instance_id,
                "status": "already_stopped",
                "engine": engine,
            }
        if db_status == "stopping":
            return {
                "db_instance_id": req.db_instance_id,
                "status": "already_stopping",
                "engine": engine,
            }
        if db_status != "available":
            raise HTTPException(
                status_code=409,
                detail=f"Cannot stop DB instance in state '{db_status}'",
            )

        return {
            "db_instance_id": req.db_instance_id,
            "status": "validated",
            "engine": engine,
        }
    except ClientError as e:
        raise _client_error_to_http(e)


@app.post("/aws/stop_rds")
def stop_rds(req: RDSRequest):
    try:
        rds = boto3.client("rds", region_name=req.region)
        db = _get_db_instance(rds, req.db_instance_id)
        db_arn = db.get("DBInstanceArn", "")
        db_status = db.get("DBInstanceStatus", "unknown")

        if db_arn and _has_prod_tag(rds, db_arn):
            raise HTTPException(status_code=403, detail="Production DB cannot be stopped")

        if db_status in {"stopped", "stopping"}:
            return {
                "db_instance_id": req.db_instance_id,
                "status": f"already_{db_status}",
            }

        if db_status != "available":
            raise HTTPException(
                status_code=409,
                detail=f"Cannot stop DB instance in state '{db_status}'",
            )

        if req.dry_run:
            return {
                "db_instance_id": req.db_instance_id,
                "previous_state": db_status,
                "status": "dry_run_stop",
            }

        rds.stop_db_instance(DBInstanceIdentifier=req.db_instance_id)
        return {
            "db_instance_id": req.db_instance_id,
            "previous_state": db_status,
            "status": "stop_requested",
        }
    except ClientError as e:
        raise _client_error_to_http(e)
