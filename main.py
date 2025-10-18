import os
import yaml
import argparse
from wsdl_client import zeep_client
from utils.xml_utils import save_last_response
from schema_extractor import extract_schema, print_schema_summary, save_schema_to_file

# Operation registries
from calls import sales_invoice as sales_invoice_calls
from calls import customer_card as customer_card_calls


REGISTRY = {
    "sales_invoice": {
        "ReadMultiple": sales_invoice_calls.read_multiple,
        "extract_keys": sales_invoice_calls.extract_keys_from_result,
    },
    "customer_card": {
        "ReadMultiple": customer_card_calls.read_multiple,
        "extract_keys": customer_card_calls.extract_keys_from_result,
    }
}


def load_config(path="config.yaml"):
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def run_api_mode(ep: dict):
    """Run in API mode - make actual SOAP calls"""
    name = ep["name"]
    wsdl = ep["wsdl"]
    default = ep.get("default_call", {})

    print(f"\n=== API MODE: {name} ===")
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

    # Execute API call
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

    # Save last SOAP response
    os.makedirs("out/responses", exist_ok=True)
    saved = save_last_response(history, f"out/responses/{name}_last_response.xml")
    if saved:
        print(f"Saved SOAP response → {saved}")


def run_schema_mode(ep: dict):
    """Run in Schema mode - extract WSDL structure"""
    name = ep["name"]
    wsdl = ep["wsdl"]

    print(f"\n=== SCHEMA MODE: {name} ===")

    # Extract schema information
    schema_info = extract_schema(wsdl)
    print_schema_summary(schema_info, name)

    # Save schema to file
    schema_file = save_schema_to_file(schema_info, name)
    print(f"💾 Schema saved to: {schema_file}")


def main():
    # Parse command line arguments
    parser = argparse.ArgumentParser(description='BC API Client')
    parser.add_argument('--mode', choices=['api', 'schema'], default='api',
                        help='Operation mode: api (make API calls) or schema (extract structure)')
    args = parser.parse_args()

    conf = load_config("config.yaml")

    for ep in conf.get("endpoints", []):
        if args.mode == 'schema':
            run_schema_mode(ep)
        else:
            run_api_mode(ep)


if __name__ == "__main__":
    main()
