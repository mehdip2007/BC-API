from lxml import etree

def save_last_response(history, out_path: str):
    """
    Save the last SOAP response envelope for debugging/inspection.
    """
    if history.last_received:
        xml = etree.tostring(
            history.last_received["envelope"],
            pretty_print=True,
            encoding="utf-8"
        ).decode()
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(xml)
        return out_path
    return None

