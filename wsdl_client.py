from zeep import Client, Settings
from zeep.transports import Transport
from zeep.plugins import HistoryPlugin

try:
    from auth import ntlm_session_for
except ImportError:
    from .auth import ntlm_session_for


def zeep_client(wsdl_url: str):
    session = ntlm_session_for(wsdl_url)

    settings = Settings(
        strict=False,  # ignore unknown elements like ShippingOptions
        xsd_ignore_sequence_order=True,  # tolerate field order changes
        forbid_dtd=False,  # (safe to leave; avoids rare DTD issues)
    )

    transport = Transport(session=session, timeout=60)
    history = HistoryPlugin()
    client = Client(wsdl=wsdl_url, transport=transport, settings=settings, plugins=[history])
    return client, history
