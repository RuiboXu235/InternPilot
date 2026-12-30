"""Personal Outlook.com, delegated read-only access. Windows user-bound cache."""

import os, re
from datetime import datetime, timezone, timedelta
from urllib.parse import urlsplit

SCOPE = ["https://graph.microsoft.com/Mail.Read"]
BASE = "https://graph.microsoft.com/v1.0/me/mailFolders/inbox/messages"


def client(home, app_id):
    if os.name != "nt" or not re.fullmatch(
        r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}", app_id
    ):
        raise ValueError("请在 Windows 输入有效的应用程序客户端 ID")
    import msal
    from msal_extensions import PersistedTokenCache, FilePersistenceWithDataProtection

    cache = PersistedTokenCache(
        FilePersistenceWithDataProtection(str(home / "outlook.dpapi"))
    )
    return msal.PublicClientApplication(
        app_id,
        authority="https://login.microsoftonline.com/consumers",
        token_cache=cache,
        timeout=15,
    )


def connect(home, app_id):
    app = client(home, app_id)
    result = app.acquire_token_interactive(
        scopes=SCOPE, prompt="select_account", timeout=150
    )
    if not result.get("access_token"):
        raise ValueError("登录未完成，请检查 Mail.Read、个人账户和桌面重定向地址")
    claims = result.get("id_token_claims", {})
    user = claims.get("preferred_username", "")
    if not user or not app.get_accounts(username=user):
        raise ValueError("无法识别该个人账户")
    return user


def pages(token, since, get):
    url = BASE
    params = {
        "$top": 50,
        "$orderby": "receivedDateTime desc",
        "$filter": "receivedDateTime ge " + since,
        "$select": "id,subject,body,from,receivedDateTime",
    }
    for _ in range(20):
        u = urlsplit(url)
        if (
            u.scheme != "https"
            or u.netloc != "graph.microsoft.com"
            or u.path.lower() != urlsplit(BASE).path.lower()
        ):
            raise ValueError("分页地址异常")
        response = get(
            url,
            params=params,
            headers={"Authorization": "Bearer " + token},
            timeout=20,
            allow_redirects=False,
        )
        if response.status_code != 200:
            raise RuntimeError("Graph HTTP " + str(response.status_code))
        data = response.json()
        for m in data["value"]:
            b = m.get("body") or {}
            yield dict(
                subject=m.get("subject") or "",
                sender=((m.get("from") or {}).get("emailAddress") or {}).get(
                    "address", ""
                ),
                body=b.get("content", "")[:500000],
                html=b.get("contentType", "").lower() == "html",
                day=m["receivedDateTime"][:10],
                uid=m["id"],
            )
        url = data.get("@odata.nextLink")
        if not url:
            return
        params = None
    raise RuntimeError("请缩短回溯时间")


def fetch(home, cfg):
    import requests

    app = client(home, cfg["graph_id"])
    accounts = app.get_accounts(username=cfg["graph_user"])
    if len(accounts) != 1:
        raise ValueError("需重新登录 Outlook")
    res = app.acquire_token_silent(SCOPE, account=accounts[0])
    if not res or "access_token" not in res:
        raise ValueError("授权失效，请重新登录")
    since = cfg.get("graph_since") or (
        datetime.now(timezone.utc) - timedelta(days=cfg.get("lookback", 14))
    ).strftime("%Y-%m-%dT%H:%M:%SZ")
    return list(pages(res["access_token"], since, requests.get))
