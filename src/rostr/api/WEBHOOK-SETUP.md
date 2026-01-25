# Webhook Setup for Server Registration

This guide explains how to set up a webhook service to receive registration requests from cloud-init and forward them to the rostr registration API.

> **Tip:** For automatic setup, run `rostr setup automation`. It generates an importable n8n workflow JSON file and cloud-init templates with everything pre-configured.

## Overview

```
Cloud-init (public) → Webhook Service → rostr API (private)
                      (n8n, Zapier)     (port 8888)
```

The webhook service acts as a bridge between the public internet and your private registration API.

## Prerequisites

1. rostr registration API running on private network (port 8888)
2. Webhook service with public HTTPS endpoint (n8n, Zapier, etc.)
3. Registration token generated

## Token Generation

Generate a secure token:

```bash
openssl rand -hex 32
```

Example: `a1b2c3d4e5f6789012345678901234567890abcdef1234567890abcdef123456`

## n8n Setup

### Step 1: Create Header Auth Credential

1. Go to **Settings** → **Credentials** → **Add Credential**
2. Search for "Header Auth"
3. Configure:
   - **Name**: `rostr Registration Token`
   - **Name** (header): `X-Registration-Token`
   - **Value**: Your generated token
4. Save

### Step 2: Create the Workflow

Create a new workflow with these nodes:

#### Node 1: Webhook Trigger

- **Node type**: Webhook
- **Settings**:
  - HTTP Method: `POST`
  - Path: `server-register`
  - Authentication: `Header Auth`
  - Credential: Select "rostr Registration Token"
  - Respond: When Last Node Finishes
  - Response Mode: Last Node

#### Node 2: Validate Payload (Code Node)

- **Node type**: Code
- **Mode**: Run Once for All Items
- **JavaScript code**:

```javascript
const payload = $input.first().json.body;

// Check required fields
const required = ['hostname', 'ip', 'group'];
for (const field of required) {
  if (!payload[field]) {
    throw new Error(`Missing required field: ${field}`);
  }
}

// Validate group (adjust to your allowed groups)
const allowedGroups = ['production', 'staging'];
if (!allowedGroups.includes(payload.group)) {
  throw new Error(`Invalid group: ${payload.group}`);
}

// Pass through validated data with defaults
return [{json: {
  hostname: payload.hostname,
  ip: payload.ip,
  group: payload.group,
  os: payload.os || 'ubuntu-24.04',
  tags: payload.tags || [],
  notes: payload.notes || ''
}}];
```

#### Node 3: HTTP Request to rostr API

- **Node type**: HTTP Request
- **Settings**:
  - Method: `POST`
  - URL: `http://PRIVATE_IP:8888/register`
  - Authentication: `Generic Credential Type`
  - Generic Auth Type: `Header Auth`
  - Credential: Select "rostr Registration Token"
  - Send Headers: Yes
  - Header Parameters:
    - Name: `Content-Type`
    - Value: `application/json`
  - Send Body: Yes
  - Body Content Type: JSON
  - Specify Body: Using JSON
  - JSON: `={{ $json }}`
  - Options → Continue On Fail: `true`

#### Node 4: Respond to Webhook

- **Node type**: Respond to Webhook
- **Settings**:
  - Respond With: JSON
  - Response Body: `={{ $json }}`

### Step 3: Activate

1. Click "Save"
2. Toggle workflow to **Active**
3. Note the webhook URL

## Testing

Test the webhook from any machine:

```bash
curl -X POST \
  -H "Content-Type: application/json" \
  -H "X-Registration-Token: YOUR_TOKEN_HERE" \
  -d '{
    "hostname": "test-server-01",
    "ip": "10.0.1.100",
    "group": "staging"
  }' \
  https://your-webhook-url/webhook/server-register
```

Expected response:
```json
{
  "status": "success",
  "hostname": "test-server-01",
  "ip": "10.0.1.100",
  "group": "staging",
  "created": true
}
```

## Cloud-Init Configuration

Add to your cloud-init template:

```yaml
#cloud-config

runcmd:
  - |
    sleep 10
    HOSTNAME=$(hostname)
    IP=$(hostname -I | awk '{print $1}')

    curl -X POST \
      -H "Content-Type: application/json" \
      -H "X-Registration-Token: YOUR_TOKEN_HERE" \
      -d "{
        \"hostname\": \"$HOSTNAME\",
        \"ip\": \"$IP\",
        \"group\": \"production\",
        \"os\": \"ubuntu-24.04\",
        \"tags\": [\"webserver\"],
        \"notes\": \"Auto-registered via cloud-init\"
      }" \
      https://your-webhook-url/webhook/server-register
```

## Alternative Webhook Services

### Zapier

1. Create new Zap
2. Trigger: Webhooks by Zapier → Catch Hook
3. Action: Webhooks by Zapier → POST
4. Configure with your private API URL and headers

### Custom (Flask/Express)

Simple proxy example:

```python
from flask import Flask, request, jsonify
import requests

app = Flask(__name__)

@app.route('/register', methods=['POST'])
def register():
    # Forward to private API
    response = requests.post(
        'http://PRIVATE_IP:8888/register',
        json=request.json,
        headers={'X-Registration-Token': request.headers.get('X-Registration-Token')}
    )
    return jsonify(response.json()), response.status_code

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=443, ssl_context='adhoc')
```

## Troubleshooting

### Webhook returns 401

- Check Header Auth credential configuration
- Verify token matches exactly (no extra spaces)

### HTTP Request to rostr API fails

- Test connectivity: `curl http://PRIVATE_IP:8888/health`
- Check rostr-registration service is running
- Verify network routing between webhook service and private network

### Registration fails but HTTP Request succeeds

- Check rostr API logs: `tail -f ~/.rostr/logs/api.log`
- Check rostr logs: `tail -f ~/.rostr/logs/rostr.log`
- Verify group is in `ROSTR_ALLOWED_GROUPS`

### Server already exists

Response `{"status": "success", "message": "Already registered", "created": false}` is expected for idempotency.
