# Cloud-Init Integration

Automatically register servers to rostr inventory during provisioning using cloud-init.

## Architecture

```
New Server (cloud-init)
         │
         ▼
    Webhook Service  ───────────►  rostr add
    (n8n, Zapier, etc.)              │
         ▲                           ▼
         │                    Inventory Updated
    Private Network                  │
                                     ▼
                             SSH Config / Ansible
                             Uptime Kuma (optional)
```

## Components

1. **Cloud-init script** - Runs on new server, calls webhook
2. **Webhook service** - Public endpoint that forwards to registration API
3. **Registration API** - Runs on private network, executes `rostr add`

## Setup

### 1. Registration API

The registration API requires Flask, which is an optional dependency.

**Install rostr with API support:**

```bash
# If installing from PyPI
pip install rostr[api]

# If installing from source
pip install -e ".[api]"

# Or install Flask separately
pip install flask
```

Run it on a server that has:
- rostr installed with API support
- Private network access

```bash
# Set required environment variables
export ROSTR_REGISTRATION_TOKEN='your-secure-token'
export ROSTR_ALLOWED_GROUPS='production,staging'

# Run the API
python -m rostr.api.registration
```

Or as a systemd service:

```bash
# Copy service file
cp ~/.rostr/systemd/rostr-registration.service.example \
   ~/.config/systemd/user/rostr-registration.service

# Edit to set token and paths
nano ~/.config/systemd/user/rostr-registration.service

# Enable and start
systemctl --user enable rostr-registration
systemctl --user start rostr-registration
```

### 2. Webhook Service

Use a webhook service to bridge public internet to your private API.

Example using n8n:

1. Create a webhook trigger at `https://n8n.example.com/webhook/server-register`
2. Add header authentication with `X-Registration-Token`
3. Forward to `http://private-ip:8888/register`

See [WEBHOOK-SETUP.md](../rostr/api/WEBHOOK-SETUP.md) for detailed instructions.

### 3. Cloud-Init Script

Add to your cloud provider or provisioning system:

```yaml
#cloud-config

runcmd:
  - |
    # Wait for network
    sleep 10

    # Get server info
    HOSTNAME=$(hostname)
    IP=$(hostname -I | awk '{print $1}')

    # Register with rostr
    curl -X POST \
      -H "Content-Type: application/json" \
      -H "X-Registration-Token: your-secure-token" \
      -d "{
        \"hostname\": \"$HOSTNAME\",
        \"ip\": \"$IP\",
        \"group\": \"production\",
        \"os\": \"ubuntu-24.04\",
        \"tags\": [\"webserver\"],
        \"notes\": \"Auto-registered\"
      }" \
      https://n8n.example.com/webhook/server-register
```

## API Reference

### POST /register

Register a new server.

**Headers:**
- `Content-Type: application/json`
- `X-Registration-Token: <token>`

**Body:**
```json
{
  "hostname": "web-prod-01",
  "ip": "10.0.1.10",
  "group": "production",
  "os": "ubuntu-24.04",
  "tags": ["webserver", "docker"],
  "notes": "Auto-registered"
}
```

**Response (success):**
```json
{
  "status": "success",
  "hostname": "web-prod-01",
  "ip": "10.0.1.10",
  "group": "production",
  "created": true
}
```

**Response (already exists):**
```json
{
  "status": "success",
  "message": "Already registered",
  "created": false
}
```

### GET /health

Health check endpoint (no authentication required).

```json
{"status": "ok"}
```

## Configuration

### Environment Variables

| Variable | Required | Description |
|----------|----------|-------------|
| `ROSTR_REGISTRATION_TOKEN` | Yes | Authentication token |
| `ROSTR_ALLOWED_GROUPS` | No | Comma-separated allowed groups |
| `ROSTR_CMD` | No | Path to rostr command |
| `ROSTR_HOME` | No | rostr home directory |

### Allowed Groups

For security, only specified groups can be registered via API:

```bash
export ROSTR_ALLOWED_GROUPS='production,staging,development'
```

Attempts to register to other groups return 403 Forbidden.

## Token Generation

Generate a secure token:

```bash
# Using OpenSSL
openssl rand -hex 32

# Using Python
python -c "import secrets; print(secrets.token_hex(32))"
```

## Security Considerations

1. **Use HTTPS** for the webhook endpoint
2. **Private network only** for the registration API
3. **Strong token** - use 32+ character random token
4. **Limit groups** - only allow necessary groups
5. **Rate limiting** - implement in webhook service if needed

## Troubleshooting

### Registration fails with 401

Check token:
- Webhook passes `X-Registration-Token` header
- Token matches `ROSTR_REGISTRATION_TOKEN` environment variable

### Registration fails with 403

Check group is allowed:

```bash
echo $ROSTR_ALLOWED_GROUPS
```

### Server added but SSH config not updated

Ensure `rostr sync` runs after registration. The API calls `rostr add` which auto-syncs.

### Logs

Check API logs:

```bash
tail -f ~/.rostr/logs/api.log
```

Check rostr logs:

```bash
tail -f ~/.rostr/logs/rostr.log
```
