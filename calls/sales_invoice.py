from typing import List, Tuple

def read_multiple(client, filters=None, set_size=10):
    """
    Calls ReadMultiple on the SalesInvoice page service.
    'filters' is a list of dicts: [{field: "...", criteria: "..."}]
    """
    SalesInvoice_Filter = client.get_type("ns0:SalesInvoice_Filter")
    filter_objs = []
    for f in (filters or []):
        filter_objs.append(SalesInvoice_Filter(Field=f["field"], Criteria=f["criteria"]))

    return client.service.ReadMultiple(
        filter=filter_objs, bookmarkKey=None, setSize=set_size
    )

def extract_keys_from_result(result) -> List[Tuple[str, str]]:
    """
    Returns a list of (entity_type, Key) pairs:
    - ("SalesInvoice", <key>)
    - ("Sales_Invoice_Line", <key>) for each line
    """
    keys = []
    if not result:
        return keys

    for inv in result:
        # Header key
        k = getattr(inv, "Key", None)
        if k:
            keys.append(("SalesInvoice", k))
        # Lines may be nested
        lines = getattr(inv, "SalesLines", None)
        if lines and getattr(lines, "Sales_Invoice_Line", None):
            for ln in lines.Sales_Invoice_Line:
                lk = getattr(ln, "Key", None)
                if lk:
                    keys.append(("Sales_Invoice_Line", lk))
    return keys

