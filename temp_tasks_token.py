import os, requests, sys
from common import set_deger
r = requests.post("https://oauth2.googleapis.com/token", data={
    "code": os.environ["OAUTH_CODE"], "client_id": os.environ["TASKS_CLIENT_ID"],
    "client_secret": os.environ["TASKS_CLIENT_SECRET"], "redirect_uri": "http://localhost",
    "grant_type": "authorization_code"}, timeout=30)
j = r.json()
if "refresh_token" not in j:
    print("HATA:", r.status_code, j.get("error"), j.get("error_description")); sys.exit(1)
set_deger("tasks_refresh_token", j["refresh_token"])
print("OK scope:", j.get("scope"))
