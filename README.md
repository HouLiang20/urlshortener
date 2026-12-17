# URL Shortener

[![CI](https://github.com/HouLiang20/urlshortener/actions/workflows/ci.yml/badge.svg)](https://github.com/HouLiang20/urlshortener/actions/workflows/ci.yml)

Create a short link with FastAPI and follow it with a browser. DynamoDB stores one item per code. Docker Compose runs the complete request path locally without an AWS account.

**Verification status** — GitHub Actions CI passed for commit `f5e6a41`. All three unit tests, the Docker Compose smoke test, and Terraform formatting and validation passed both locally and in CI. Local curl checks also covered link creation, redirects, missing links, and invalid URLs. The service has not been deployed to AWS.

[Quick start](#quick-start) · [API](#api) · [AWS architecture](#aws-architecture) · [Manual deployment](#manual-aws-deployment) · [Trade-offs](#design-and-production-trade-offs)

## Quick start

Start Docker and run these commands from the repository root with Docker Compose and Make installed. The first build downloads images and Python dependencies.

```sh
make up
curl -i http://localhost:8000/health
make smoke-test
```

Expect HTTP 200 and `Create and redirect passed`. The smoke test checks the 302 status and destination without following the redirect. Explore the [interactive API](http://localhost:8000/docs) while the stack is running.

![The host connects to FastAPI on loopback. FastAPI reaches DynamoDB Local over the Compose network.](docs/local.svg)

[Compose](compose.yaml) runs [init](app/init_local.py) once to create the table. An exit code of zero lets the API start. Only the API publishes a host port. **Stopping DynamoDB Local clears every local link.**

## API

Create a link with [POST /api/shorten](app/main.py).

```sh
curl -i http://localhost:8000/api/shorten \
  -H 'Content-Type: application/json' \
  -d '{"url":"https://example.org/demo"}'
```

Example response with HTTP 201

```json
{
  "short_code": "Ab12Cd34",
  "short_url": "http://localhost:8000/Ab12Cd34",
  "original_url": "https://example.org/demo"
}
```

Replace the example code below with the returned code. Look for `302 Found` and `Location: https://example.org/demo`. The browser follows this response automatically.

```sh
curl -i http://localhost:8000/Ab12Cd34
```

| Request | Expected behavior |
| --- | --- |
| `POST /api/shorten` | 201 for HTTP(S) URLs. A missing or invalid URL returns 422. |
| `GET /{code}` | 302 for a stored code, 404 for an unknown eight-character code, 422 for a malformed code. |
| `GET /health` | 200 when the API responds. This check does not query DynamoDB. |

Each submission gets a new eight-character base62 code. A conditional write prevents concurrent requests from overwriting an existing link. After five collisions the API returns 503. A strongly consistent read makes a new link immediately usable. The service builds links from `BASE_URL` so clients cannot change the returned hostname through a request header.

## Local checks

| Command | Purpose |
| --- | --- |
| `make test` | Run [unit tests](tests/test_api.py) with mocked database calls, including collision retries and storage errors. |
| `make smoke-test` | Exercise [creation and redirection](tests/smoke.py) against the running stack. |
| `make logs` | Follow API logs. Press Ctrl+C to leave the log view. |
| `make down` | Stop and remove the local stack. |

Check the infrastructure independently with Terraform installed. Initialization needs network access to fetch the AWS provider. These commands do not require AWS credentials.

```sh
terraform -chdir=terraform fmt -check -recursive
terraform -chdir=terraform init -backend=false
terraform -chdir=terraform validate
```

## AWS architecture

![An allowed client reaches an ALB on port 80. The ALB forwards to one Fargate task on port 8000. The task accesses DynamoDB, ECR and CloudWatch Logs.](docs/aws.svg)

The [root module](terraform/main.tf) creates ECR first. Once an image tag is supplied, the [service module](terraform/service/main.tf) provisions the load balancer, security groups, ECS service, roles, logs and table. The caller supplies the VPC and public subnets.

The ALB spans two availability zones. The service requests **one** Fargate task with 0.25 vCPU and 512 MiB of memory. The ALB checks `/health` and forwards requests to the task IP. The task role grants only `GetItem` and `PutItem` on the links table. ECS uses a separate execution role to pull the container image and publish logs.

## Continuous integration

[GitHub Actions](.github/workflows/ci.yml) runs two jobs in parallel on pushes, pull requests and manual runs. A new run supersedes an older run for the same event and ref.

- **Python and Docker Compose** runs Ruff, validates the test profile, runs unit tests and starts the local stack for the smoke test. If startup or the smoke test fails, check the container status and logs in the job output. The final step shuts down Compose even after a failure.
- **Terraform checks** uses Terraform 1.17.3 to check formatting recursively, initialize providers with the backend disabled and validate the configuration. Commit `terraform/.terraform.lock.hcl` with the configuration. CI reads the lock file without updating it.

Both jobs run without AWS credentials. They do not plan or deploy infrastructure. To rerun checks manually, open **Actions → CI → Run workflow** after the workflow reaches the default branch.

## Manual AWS deployment

Use Terraform 1.5+, AWS CLI credentials for your own sandbox account and Docker Buildx. Review costs before applying. The ALB, public IPv4 addresses, compute, storage and logs can incur charges. Use a dedicated account or check for existing resources named url-shortener. State is local, so keep it secure and retain it for cleanup.

### 1. Create the registry

Copy [the example variables](terraform/terraform.tfvars.example) to `terraform/terraform.tfvars`. Set your region, existing VPC, two public subnets in different AZs with internet gateway routes, and your client public IPv4 /32. Leave image_tag commented out for the first apply. Verify the account and review the plan. Initially only the registry should be created.

```sh
aws sts get-caller-identity
terraform -chdir=terraform init
terraform -chdir=terraform validate
terraform -chdir=terraform plan -out=registry.tfplan
terraform -chdir=terraform apply registry.tfplan
```

### 2. Publish an immutable image tag

Match REGION to the configured region. Build for x86 Fargate even on Apple Silicon.

```sh
REGION=ap-southeast-2
REPO=$(terraform -chdir=terraform output -raw repository_url)
aws ecr get-login-password --region "$REGION" | docker login --username AWS --password-stdin "${REPO%%/*}"
docker buildx build --platform linux/amd64 -t "$REPO:v1" --push .
```

### 3. Deploy the service

Set `image_tag = "v1"` in terraform.tfvars. Keep this setting on subsequent runs. **Removing it plans deletion of the entire service module including the links table.** Review each plan before applying.

```sh
terraform -chdir=terraform plan -out=service.tfplan
terraform -chdir=terraform apply service.tfplan
BASE=$(terraform -chdir=terraform output -raw base_url)
curl -i "$BASE/health"
```

Repeat the local API requests against the ALB URL. For updates push a new tag and change image_tag. ECS rolls out the new task revision with a deployment circuit breaker. Rollback requires a previously successful deployment.

For cleanup, back up any data you need. Review a destroy plan before deleting resources. The repository refuses deletion while nonempty, so remove only the demo images you own before destroying the stack. The existing network is outside Terraform management.

## Design and production trade-offs

- Fargate avoids maintaining hosts. One task limits demo cost but leaves a single point of failure. Run at least two tasks across AZs and scale on request volume in production.
- Public task IPs allow outbound HTTPS without a NAT gateway. Only the ALB security group can reach port 8000. For production use private subnets with managed egress or service endpoints, ACM and HTTPS. This demo uses plaintext HTTP. Avoid sensitive URLs.
- On-demand billing suits irregular traffic. Add backups, deletion protection and a retention policy before storing real data.
- URL validation limits schemes but cannot prevent malicious destinations. Restrict creation, add abuse reporting and rate limits, and monitor redirect errors, latency and throttling. Codes are public identifiers, never secrets.
- Pin dependency versions and container digests after validation. Use encrypted remote state with locking before sharing deployments.

## AI Assistance

I used ChatGPT and Codex during this exercise to assist with:

- Developing and reviewing the application architecture and design decisions.
- Developing and reviewing Terraform configurations.
- Troubleshooting GitHub Actions and Terraform provider checksums.
- Reviewing documentation and identifying production trade-offs.

I reviewed the generated suggestions and verified the implementation
through local testing and GitHub Actions.

The AWS infrastructure has been validated using Terraform but has
not been deployed to a live AWS environment.
