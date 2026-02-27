import boto3
from botocore.exceptions import ClientError

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

app = FastAPI(title="EBS Runner")


class VolumeRequest(BaseModel):
    volume_id: str
    region: str
    dry_run: bool = True


def _client_error_to_http(e: ClientError) -> HTTPException:
    code = e.response.get("Error", {}).get("Code", "")
    message = e.response.get("Error", {}).get("Message", "AWS error")
    if code in {"InvalidVolume.NotFound", "InvalidVolumeID.NotFound"}:
        return HTTPException(status_code=404, detail=message)
    if code in {"UnauthorizedOperation", "AccessDenied"}:
        return HTTPException(status_code=403, detail=message)
    return HTTPException(status_code=400, detail=message)


@app.post("/aws/validate_volume")
def validate_volume(req: VolumeRequest):
    try:
        ec2 = boto3.client("ec2", region_name=req.region)
        response = ec2.describe_volumes(VolumeIds=[req.volume_id])
        volumes = response.get("Volumes", [])

        if not volumes:
            raise HTTPException(status_code=404, detail="Volume not found")

        volume = volumes[0]
        attachments = volume.get("Attachments", [])
        if attachments:
            raise HTTPException(status_code=403, detail="Volume is attached to an instance")

        for attachment in attachments:
            if attachment.get("Device") in ["/dev/xvda", "/dev/sda1"]:
                raise HTTPException(status_code=403, detail="Root volume cannot be deleted")

        tags = {t["Key"]: t["Value"] for t in volume.get("Tags", [])}
        if tags.get("environment", "").lower() == "prod":
            raise HTTPException(status_code=403, detail="Production volume cannot be deleted")

        return {
            "volume_id": req.volume_id,
            "status": "validated",
        }
    except ClientError as e:
        raise _client_error_to_http(e)


@app.post("/aws/snapshot")
def snapshot_volume(req: VolumeRequest):
    try:
        ec2 = boto3.client("ec2", region_name=req.region)

        if req.dry_run:
            return {
                "volume_id": req.volume_id,
                "status": "dry_run_snapshot",
            }

        snapshot = ec2.create_snapshot(
            VolumeId=req.volume_id,
            Description=f"Pre-delete snapshot for {req.volume_id}",
        )
        return {
            "volume_id": req.volume_id,
            "snapshot_id": snapshot["SnapshotId"],
            "status": "snapshot_created",
        }
    except ClientError as e:
        raise _client_error_to_http(e)


@app.post("/aws/delete_volume")
def delete_volume(req: VolumeRequest):
    try:
        ec2 = boto3.client("ec2", region_name=req.region)
        response = ec2.describe_volumes(VolumeIds=[req.volume_id])
        volumes = response.get("Volumes", [])

        if not volumes:
            raise HTTPException(status_code=404, detail="Volume not found")

        volume = volumes[0]
        if volume.get("Attachments"):
            raise HTTPException(status_code=403, detail="Volume is attached to an instance")

        if req.dry_run:
            return {
                "volume_id": req.volume_id,
                "status": "dry_run_delete",
            }

        ec2.delete_volume(VolumeId=req.volume_id)
        return {
            "volume_id": req.volume_id,
            "status": "deletion_requested",
        }
    except ClientError as e:
        raise _client_error_to_http(e)
