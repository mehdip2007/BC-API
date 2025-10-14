import os
from requests import Session
from requests_ntlm import HttpNtlmAuth

URL = "http://bc-app.snapp.net:7047/BC140/WS/TEST/Page/SalesInvoice?wsdl"

# Try common username formats
candidates = [
    r"SNAPP\mehdi.pourhadi",              # your current .netrc format
    "mehdi.pourhadi@snapp.local",         # UPN style (adjust domain suffix if needed)
    "mehdi.pourhadi",                      # bare username (occasionally works if server infers domain)
]

def try_user(u):
    s = Session()
    s.trust_env = False  # ignore proxy env vars that can break NTLM
    # Some older servers fail with CBT (channel binding token); try send_cbt=False
    s.auth = HttpNtlmAuth(u, os.environ.get("BC_TEST_PASS", ""), send_cbt=False)
    # Increase visibility
    resp = s.get(URL, allow_redirects=True)
    print(f"\nTrying user: {u}")
    print("Status:", resp.status_code)
    print("WWW-Authenticate:", resp.headers.get("WWW-Authenticate"))
    print("Content-Type:", resp.headers.get("Content-Type"))
    print("First 120 bytes:", resp.content[:120])

if __name__ == "__main__":
    # Export your password temporarily for this probe:
    #   export BC_TEST_PASS='your_password'
    for u in candidates:
        try_user(u)

