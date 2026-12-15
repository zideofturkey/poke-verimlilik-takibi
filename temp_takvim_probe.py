import json
from google.oauth2.service_account import Credentials
from google.auth.transport.requests import AuthorizedSession
c = Credentials.from_service_account_file("service_account.json", scopes=["https://www.googleapis.com/auth/calendar.readonly"])
s = AuthorizedSession(c)
for cal in ["ediz.kacmaz19@gmail.com", "primary"]:
    r = s.get(f"https://www.googleapis.com/calendar/v3/calendars/{cal}/events", params={"maxResults": 1})
    print("PROBE", cal, r.status_code, r.text[:300].replace("\n", " "))
r = s.get("https://www.googleapis.com/calendar/v3/users/me/calendarList")
print("PROBE calendarList", r.status_code, r.text[:400].replace("\n", " "))
