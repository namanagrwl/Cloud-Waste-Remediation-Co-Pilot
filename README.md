# Elastic Agent Builder Hackathon: Opra

This project is an end-to-end agentic remediation flow for AWS, built for the Elastic Agent Builder hackathon.

Core flow:
- Agent (`Opra`) uses detection tools to read Elastic
- Agent presents findings and asks for confirmation
- Remediation tool triggers a workflow
- Workflow calls runner endpoints
- Runner executes actions against AWS

Elastic monitoring stack used:
- Elastic Observability
- Elastic Fleet
- Cloud/AWS integrations
- ESQL tools for query-driven detections

Runner services in this repo:
- EC2 runner: stop/terminate instances
- EBS runner: validate/snapshot/delete volumes
- RDS runner: validate/stop instances

## Demo Video
- [Watch demo](https://drive.google.com/file/d/1T2cuaZqE7oHvuHgqRD86C8P-KhVDm4Wi/view?usp=sharing)

## Prerequisites
- Python 3.9+
- AWS credentials available to `boto3` (IAM role, env vars, or AWS profile)
- Elastic side configured separately (Fleet + integrations + ESQL detection queries)

## Install
```bash
python -m pip install -r requirements.txt
```

## Run
Use `python -m uvicorn` to avoid path/env mismatch issues.

EC2 runner (`8000`):
```bash
python -m uvicorn ec2_runner:app --host 0.0.0.0 --port 8000 --reload
```

EBS runner (`8001`):
```bash
python -m uvicorn ebs_runner:app --host 0.0.0.0 --port 8001 --reload
```

RDS runner (`8002`):
```bash
python -m uvicorn rds_runner:app --host 0.0.0.0 --port 8002 --reload
```

## Architecture
```text
 Agent (Opra) → Detection Tools (read Elastic)
                        ↓
              Presents findings + asks confirmation
                        ↓
             Remediation Tool (triggers workflow)
                        ↓
                Runner executes against AWS
```

## EC2 API
Endpoint:
- `POST /aws/instance/action`

Request:
```json
{
  "instance_id": "i-0123456789abcdef0",
  "region": "us-east-1",
  "action": "stop",
  "dry_run": true
}
```

`action` supports:
- `stop`
- `terminate`

## EBS API
Endpoints:
- `POST /aws/validate_volume`
- `POST /aws/snapshot`
- `POST /aws/delete_volume`

Request body (all endpoints):
```json
{
  "volume_id": "vol-0123456789abcdef0",
  "region": "us-east-1",
  "dry_run": true
}
```

Safety behavior:
- Refuses attached volumes
- Refuses root-device volumes (`/dev/xvda`, `/dev/sda1`)
- Refuses `environment=prod` tagged volumes

## RDS API
Endpoints:
- `POST /aws/validate_rds`
- `POST /aws/stop_rds`

Request:
```json
{
  "db_instance_id": "my-db-instance",
  "region": "us-east-1",
  "dry_run": true
}
```

Safety behavior:
- Refuses prod-tagged DBs (`environment=prod`)
- Allows stop only from `available` state

## Workflow Example (RDS Stop)
```yaml
name: stop_idle_rds

inputs:
  - name: db_instance_id
    type: string
  - name: region
    type: string
  - name: dry_run
    type: boolean

steps:
  - name: validate_rds
    type: http
    with:
      url: http://<host>:8002/aws/validate_rds
      method: POST
      headers:
        Content-Type: application/json
      body: |
        {
          "db_instance_id": "{{inputs.db_instance_id}}",
          "region": "{{inputs.region}}"
        }

  - name: stop_instance
    type: http
    with:
      url: http://<host>:8002/aws/stop_rds
      method: POST
      headers:
        Content-Type: application/json
      body: |
        {
          "db_instance_id": "{{inputs.db_instance_id}}",
          "region": "{{inputs.region}}",
          "dry_run": {{inputs.dry_run}}
        }

  - name: log_result
    type: console
    with:
      message: "Stop requested for RDS {{inputs.db_instance_id}}"
```

## Notes
- For production, prefer running behind private networking and an auth layer (API key or mTLS).
- `dry_run=true` is recommended when first wiring a workflow.

## License
This project is licensed under the MIT License - see [LICENSE](./LICENSE).
