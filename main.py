import os
import yaml
from wsdl_client import zeep_client
from utils.xml_utils import save_last_response

# Operation registries: add new modules here as you support more endpoints
try:
    from calls import sales_invoice as sales_invoice_calls
except ImportError:
    # Try relative import
    from .calls import sales_invoice as sales_invoice_calls

REGISTRY = {
    "sales_invoice": {
        "ReadMultiple": sales_invoice_calls.read_multiple,
        "extract_keys": sales_invoice_calls.extract_keys_from_result,
        # Add more ops if needed, e.g., "Read", "Create", "Update"
    },
    # "customers": { ... }  # when you add a new file in calls/
}

def load_config(path="config.yaml"):
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)

def run_endpoint(ep: dict):
    name = ep["name"]
    wsdl = ep["wsdl"]
    default = ep.get("default_call", {})

    print(f"\n=== Endpoint: {name} ===\n{wsdl}")
    client, history = zeep_client(wsdl)

    # Choose an operation implementation based on registry
    ops = REGISTRY.get(name)
    if not ops:
        print(f"[warn] No call implementations registered for '{name}'. Skipping.")
        return

    op_name = default.get("operation")
    if not op_name or op_name not in ops:
        print(f"[warn] Operation '{op_name}' not implemented for '{name}'. Skipping.")
        return

    # Execute call
    filters = default.get("filters", [])
    set_size = int(default.get("setSize", 10))
    result = ops[op_name](client, filters=filters, set_size=set_size)

    # Extract keys if helper exists
    extract_fn = ops.get("extract_keys")
    if extract_fn:
        keys = extract_fn(result)
        print("Found Keys:")
        for kind, key in keys:
            print(f"  [{kind}] {key}")

    # Save last SOAP response for debugging
    os.makedirs("out", exist_ok=True)
    saved = save_last_response(history, f"out/{name}_last_response.xml")
    if saved:
        print(f"Saved last SOAP response → {saved}")

def main():
    conf = load_config("config.yaml")
    for ep in conf.get("endpoints", []):
        run_endpoint(ep)

if __name__ == "__main__":
    main()

