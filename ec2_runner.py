from typing import Literal

import boto3
from botocore.exceptions import ClientError
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

app = FastAPI(title="EC2 Action Runner")


class InstanceActionRequest(BaseModel):
    instance_id: str
    region: str
    action: Literal["stop", "terminate"]
    dry_run: bool = False


def _get_instance_state(ec2_client, instance_id: str) -> str:
    response = ec2_client.describe_instances(InstanceIds=[instance_id])
    reservations = response.get("Reservations", [])

    if not reservations or not reservations[0].get("Instances"):
        raise HTTPException(status_code=404, detail=f"Instance {instance_id} not found")

    return reservations[0]["Instances"][0]["State"]["Name"]


@app.post("/aws/instance/action")
def instance_action(req: InstanceActionRequest):
    try:
        ec2 = boto3.client("ec2", region_name=req.region)
        state = _get_instance_state(ec2, req.instance_id)

        if req.action == "stop":
            if state in ["stopped", "stopping"]:
                return {"instance_id": req.instance_id, "status": f"already_{state}"}
            if state in ["terminated", "shutting-down"]:
                raise HTTPException(
                    status_code=409,
                    detail=f"Cannot stop instance in state '{state}'",
                )
            if not req.dry_run:
                ec2.stop_instances(InstanceIds=[req.instance_id], DryRun=False)
            return {
                "instance_id": req.instance_id,
                "action": "stop",
                "previous_state": state,
                "status": "dry_run_only" if req.dry_run else "stop_requested",
            }

        if state in ["terminated", "shutting-down"]:
            return {"instance_id": req.instance_id, "status": f"already_{state}"}

        if not req.dry_run:
            ec2.terminate_instances(InstanceIds=[req.instance_id], DryRun=False)
        return {
            "instance_id": req.instance_id,
            "action": "terminate",
            "previous_state": state,
            "status": "dry_run_only" if req.dry_run else "termination_requested",
        }
    except ClientError as e:
        raise HTTPException(status_code=400, detail=e.response["Error"]["Message"])
