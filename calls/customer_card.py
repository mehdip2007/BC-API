from typing import List, Tuple


def read_multiple(client, filters=None, set_size=10):
    """
    Calls ReadMultiple on the CustomerCard page service.
    'filters' is a list of dicts: [{field: "...", criteria: "..."}]
    """
    CustomerCard_Filter = client.get_type("ns0:CustomerCard_Filter")
    filter_objs = []

    for f in (filters or []):
        filter_objs.append(CustomerCard_Filter(Field=f["field"], Criteria=f["criteria"]))

    return client.service.ReadMultiple(filter=filter_objs, bookmarkKey=None, setSize=set_size)


def extract_keys_from_result(result) -> List[Tuple[str, str]]:
    """
    Extract (entity_type, Key) pairs from CustomerCard response.
    """
    keys = []
    if not result:
        return keys

    for card in result:
        k = getattr(card, "Key", None)
        if k:
            keys.append(("CustomerCard", k))

    return keys
