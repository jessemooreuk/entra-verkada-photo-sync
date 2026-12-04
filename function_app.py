import logging
import os
import requests
from azure.functions import TimerRequest
import azure.functions as func

app = func.FunctionApp()

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def get_graph_token(tenant_id: str, client_id: str, client_secret: str) -> str:
    """Get Microsoft Graph access token using client credentials."""
    url = f"https://login.microsoftonline.com/{tenant_id}/oauth2/v2.0/token"
    data = {
        "grant_type": "client_credentials",
        "client_id": client_id,
        "client_secret": client_secret,
        "scope": "https://graph.microsoft.com/.default"
    }
    resp = requests.post(url, data=data, timeout=30)
    resp.raise_for_status()
    return resp.json()["access_token"]

def get_verkada_token(api_key: str, region: str = "api") -> str:
    """Exchange Verkada API key for a short-lived token."""
    url = f"https://{region}.verkada.com/token"
    headers = {"x-api-key": api_key}
    resp = requests.post(url, headers=headers, timeout=30)
    resp.raise_for_status()
    return resp.json()["token"]

def get_verkada_users(token: str, region: str = "api") -> list:
    """Get all Access users from Verkada (v1 endpoint)."""
    url = f"https://{region}.verkada.com/access/v1/access_users"
    headers = {"x-verkada-auth": token}
    resp = requests.get(url, headers=headers, timeout=60)
    resp.raise_for_status()
    data = resp.json()
    return data.get("access_members", [])

def get_entra_user_id_by_email(graph_token: str, email: str) -> str | None:
    """Find Entra user ID by email/UPN."""
    url = f"https://graph.microsoft.com/v1.0/users?$filter=mail eq '{email}' or userPrincipalName eq '{email}'"
    headers = {"Authorization": f"Bearer {graph_token}"}
    resp = requests.get(url, headers=headers, timeout=30)
    if resp.status_code == 404:
        return None
    resp.raise_for_status()
    values = resp.json().get("value", [])
    return values[0]["id"] if values else None

def get_entra_photo(graph_token: str, user_id: str) -> bytes | None:
    """Download Entra profile photo. Returns None if no photo."""
    url = f"https://graph.microsoft.com/v1.0/users/{user_id}/photo/$value"
    headers = {"Authorization": f"Bearer {graph_token}"}
    resp = requests.get(url, headers=headers, timeout=30)
    if resp.status_code == 404:
        return None
    if resp.status_code == 200:
        return resp.content
    logger.warning(f"Unexpected status {resp.status_code} fetching photo for {user_id}")
    return None

def upload_verkada_photo(token: str, user_id: str, photo_bytes: bytes, region: str = "api") -> bool:
    """Upload/overwrite profile photo in Verkada (v2 endpoint)."""
    url = f"https://{region}.verkada.com/v2/access/users/{user_id}/profile_photo?overwrite=true"
    headers = {"x-verkada-auth": token}
    files = {"file": ("photo.jpg", photo_bytes, "image/jpeg")}
    resp = requests.put(url, headers=headers, files=files, timeout=60)
    if resp.status_code in (200, 204):
        return True
    logger.error(f"Failed to upload photo for {user_id}: {resp.status_code} {resp.text}")
    return False

@app.timer_trigger(schedule="0 0 2 * * *", arg_name="mytimer", run_on_startup=False)
def photo_sync(mytimer: TimerRequest) -> None:
    """Timer trigger: sync Entra photos to Verkada. Default daily at 02:00 UTC."""
    logger.info("Starting Entra → Verkada photo sync")

    tenant_id = os.environ["TENANT_ID"]
    client_id = os.environ["CLIENT_ID"]
    client_secret = os.environ["CLIENT_SECRET"]
    verkada_api_key = os.environ["VERKADA_API_KEY"]
    region = os.environ.get("VERKADA_REGION", "api")

    try:
        graph_token = get_graph_token(tenant_id, client_id, client_secret)
        verkada_token = get_verkada_token(verkada_api_key, region)
        verkada_users = get_verkada_users(verkada_token, region)

        logger.info(f"Found {len(verkada_users)} Verkada access users")

        synced = 0
        skipped = 0
        errors = 0

        for user in verkada_users:
            email = user.get("email")
            verkada_user_id = user.get("user_id")
            if not email or not verkada_user_id:
                skipped += 1
                continue

            entra_id = get_entra_user_id_by_email(graph_token, email)
            if not entra_id:
                logger.debug(f"No Entra user found for {email}")
                skipped += 1
                continue

            photo = get_entra_photo(graph_token, entra_id)
            if not photo:
                logger.debug(f"No photo in Entra for {email}")
                skipped += 1
                continue

            if upload_verkada_photo(verkada_token, verkada_user_id, photo, region):
                synced += 1
                logger.info(f"Synced photo for {email}")
            else:
                errors += 1

        logger.info(f"Sync complete. Synced: {synced}, Skipped: {skipped}, Errors: {errors}")

    except Exception as e:
        logger.exception(f"Photo sync failed: {e}")
        raise
