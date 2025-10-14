import os
import netrc
import urllib.parse as urlparse
from requests import Session
from requests_ntlm import HttpNtlmAuth


def host_from_url(url: str) -> str:
    return urlparse.urlparse(url).hostname or ""


def creds_from_netrc(hostname: str):
    path = os.environ.get("NETRC", os.path.expanduser("~/.netrc"))
    print(f"Looking for .netrc at: {path}")
    print(f"Hostname: {hostname}")

    nrc = netrc.netrc(path)
    auth = nrc.authenticators(hostname) or nrc.authenticators("default")

    if not auth:
        raise RuntimeError(f"No .netrc entry for '{hostname}' or 'default' in {path}")

    login, _, password = auth
    print(f"Raw login from netrc: '{login}'")  # See exactly what we get
    print(f"Login length: {len(login)}")

    return login, password


def ntlm_session_for(url: str) -> Session:
    """Match the probe's behavior: ignore proxies + disable CBT."""
    host = host_from_url(url)
    user, pwd = creds_from_netrc(host)

    s = Session()
    s.trust_env = False  # <— IMPORTANT: ignore proxy env vars
    s.auth = HttpNtlmAuth(user, pwd, send_cbt=False)  # <— disable CBT like the probe
    s.headers.update({"Connection": "Keep-Alive"})
    return s
