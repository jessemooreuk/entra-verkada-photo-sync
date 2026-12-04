# Entra ID → Verkada Profile Photo Sync

Azure Function (Python) that automatically syncs profile photos from Microsoft Entra ID into Verkada Access Control user profiles.

These photos are used for:
- Verkada user profile pictures
- Badge printing
- Facial recognition / Sync Lists on cameras

## Prerequisites

**SCIM user provisioning must already be working.**

This project only handles photos. Users must already exist in Verkada (matched primarily by email) via the official Entra ID SCIM integration.

Official docs:
- [Microsoft Entra ID SCIM Integration](https://help.verkada.com/en/articles/8349052-azure-ad-scim-integration)
- [User Provisioning Field Requirements](https://help.verkada.com/command/security/identity-providers/user-provisioning-field-requirements-and-formatting-rules)

Map at minimum:
- `userName` ← `mail` (or UPN if that matches)
- Name, department, title, employee ID as needed
- Optional but recommended: externalId

Once SCIM is live and users appear in Verkada Command → Access Users, you can deploy this photo sync.

## How it works

1. Timer-triggered Azure Function (default: daily at 2 AM UTC)
2. Authenticates to Microsoft Graph (client credentials)
3. Authenticates to Verkada (API Key → short-lived token)
4. Lists all Verkada Access users
5. For each user with an email:
   - Looks up the corresponding Entra ID user by email
   - Downloads their profile photo (if one exists)
   - Uploads/overwrites the photo in Verkada

Matching is done by email. Make sure the email that SCIM provisions is the same email that has a photo in Entra ID.

## Azure Deployment (step-by-step)

### 1. Create App Registration (Graph API)

1. Azure Portal → Microsoft Entra ID → App registrations → New registration
2. Name: `Verkada-Photo-Sync`
3. Supported accounts: Accounts in this organizational directory only
4. Register
5. Certificates & secrets → New client secret → copy the **Value** immediately
6. API permissions → Add permission → Microsoft Graph → Application permissions:
   - `User.Read.All`
   - `ProfilePhoto.Read.All`
7. Grant admin consent

Note the **Application (client) ID** and **Directory (tenant) ID**.

### 2. Create Verkada API Key

1. Verkada Command → All Products → Admin → Organization Settings → Verkada API
2. + New API Key
3. Name: `Photo Sync`
4. Permissions: **Access Control → Read/Write** (cannot be changed later)
5. Generate and copy the key immediately

### 3. Create Azure Function App

1. Azure Portal → Create a resource → Function App
2. Runtime: **Python 3.11** (or later)
3. Plan: Consumption (or Flex Consumption)
4. Create
5. After creation → Configuration → Application settings → New application settings:

| Name | Value |
|------|--------|
| `TENANT_ID` | Entra tenant ID |
| `CLIENT_ID` | App registration client ID |
| `CLIENT_SECRET` | App registration secret |
| `VERKADA_API_KEY` | Verkada API key |
| `VERKADA_REGION` | `api` (or `us`, `eu`, `au` depending on your org) |

6. Save

### 4. Deploy the code

#### Option A – VS Code / Azure Functions extension (easiest)
1. Clone this repo
2. Open in VS Code with Azure Functions extension
3. Deploy to the Function App you created

#### Option B – Azure CLI / zip deploy
```bash
git clone https://github.com/jessemooreuk/entra-verkada-photo-sync.git
cd entra-verkada-photo-sync
# (install Azure Functions Core Tools if needed)
func azure functionapp publish <your-function-app-name>
```

#### Option C – GitHub Actions
You can add a GitHub Actions workflow later if desired.

### 5. Test

1. In the Function App → Functions → `photo_sync` → Test/Run
2. Or wait for the timer (default 2 AM UTC)
3. Check logs / Application Insights

## Configuration

Edit the schedule in `function_app.py` if you want a different cadence:

```python
@app.timer_trigger(schedule="0 0 2 * * *", ...)
```

(Cron format: second minute hour day month day-of-week)

## Security notes

- Store secrets only in Function App Application Settings (or Key Vault references)
- The Verkada API key should have only the Access Control permissions it needs
- Rotate the Graph client secret periodically

## Limitations / notes

- Only syncs users that already exist in Verkada (via SCIM or manual)
- Skips users without an email or without a photo in Entra ID
- Verkada token is short-lived (~30 min); the function refreshes it on each run
- Photos are overwritten every run if they exist (safe, but not delta)
- Large orgs: the function processes all users each run. For very large directories you may want to add pagination/filtering later.

## Support

This is a custom integration. Verkada does not natively support photo sync via SCIM.
Check official docs if endpoints change:
- https://apidocs.verkada.com
- Microsoft Graph profile photo API
