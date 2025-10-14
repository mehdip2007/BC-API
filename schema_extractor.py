from zeep import Client
from zeep.transports import Transport
from zeep import Settings
from auth import ntlm_session_for
import json


def extract_schema(wsdl_url: str):
    """
    Extract table and field definitions from WSDL without making API calls
    """
    settings = Settings(
        strict=False,
        xsd_ignore_sequence_order=True,
        forbid_dtd=False,
    )

    session = ntlm_session_for(wsdl_url)
    transport = Transport(session=session, timeout=60)

    client = Client(wsdl=wsdl_url, transport=transport, settings=settings)

    schema_info = {
        'complex_types': {},
        'simple_types': {},
        'elements': {},
        'operations': {}
    }

    # Get the types from the WSDL - corrected iteration
    types = client.wsdl.types.types

    # Method 1: Try iterating through the types dictionary
    try:
        for type_name, type_def in types._objects.items():
            process_type_definition(type_name, type_def, schema_info)
    except AttributeError:
        # Method 2: If _objects doesn't exist, try different approach
        try:
            for type_name in types:
                type_def = types[type_name]
                process_type_definition(type_name, type_def, schema_info)
        except Exception as e:
            print(f"Error iterating types: {e}")
            # Method 3: Last resort - get specific known types
            extract_known_types(client, schema_info)

    # Extract available operations
    extract_operations(client, schema_info)

    return schema_info


def process_type_definition(type_name, type_def, schema_info):
    """Process a single type definition and add to schema_info"""
    type_str = str(type_name)

    try:
        if hasattr(type_def, 'elements'):
            # Complex type with fields (table structure)
            schema_info['complex_types'][type_str] = {
                'type': 'complex',
                'fields': {}
            }

            for element_name, element in type_def.elements:
                schema_info['complex_types'][type_str]['fields'][element_name] = {
                    'type': str(element.type),
                    'required': not element.is_optional,
                    'min_occurs': element.min_occurs,
                    'max_occurs': element.max_occurs
                }

        elif hasattr(type_def, 'base_type'):
            # Simple type with restrictions
            schema_info['simple_types'][type_str] = {
                'type': 'simple',
                'base_type': str(type_def.base_type),
                'restrictions': getattr(type_def, 'restrictions', {})
            }
    except Exception as e:
        print(f"Warning: Could not process type {type_str}: {e}")


def extract_known_types(client, schema_info):
    """Extract known Business Central types by name"""
    known_types = [
        'SalesInvoice', 'Sales_Invoice_Line',
        'SalesInvoice_Fields', 'SalesInvoice_List'
    ]

    for type_name in known_types:
        try:
            # Try different namespace variations
            variations = [
                f"ns0:{type_name}",
                type_name,
                f"{type_name}",
                f"urn:microsoft-dynamics-schemas/page/salesinvoice:{type_name}"
            ]

            for variation in variations:
                try:
                    type_def = client.get_type(variation)
                    process_type_definition(variation, type_def, schema_info)
                    break
                except:
                    continue
        except Exception as e:
            print(f"Could not extract known type {type_name}: {e}")


def extract_operations(client, schema_info):
    """Extract available operations from the service"""
    try:
        for service in client.wsdl.services.values():
            for port in service.ports.values():
                for operation_name in port.binding._operations:
                    schema_info['operations'][operation_name] = {
                        'input': str(port.binding._operations[operation_name].input),
                        'output': str(port.binding._operations[operation_name].output)
                    }
    except Exception as e:
        print(f"Warning: Could not extract operations: {e}")


def print_schema_summary(schema_info, endpoint_name: str):
    """Print a readable summary of the schema"""
    print(f"\n=== SCHEMA FOR: {endpoint_name} ===")

    if schema_info['complex_types']:
        print("\n📊 COMPLEX TYPES (Tables):")
        for type_name, type_info in schema_info['complex_types'].items():
            # Filter to show relevant types
            if any(keyword in type_name.lower() for keyword in ['salesinvoice', 'customer', 'item', 'line']):
                print(f"\n  🔹 {type_name}:")
                for field_name, field_info in type_info['fields'].items():
                    req = "🔴" if field_info['required'] else "🟢"
                    print(f"    {req} {field_name}: {field_info['type']}")

    if schema_info['simple_types']:
        print("\n📝 SIMPLE TYPES (Field Definitions):")
        for type_name, type_info in schema_info['simple_types'].items():
            print(f"  • {type_name}: {type_info['base_type']}")

    if schema_info['operations']:
        print("\n🛠️ AVAILABLE OPERATIONS:")
        for op_name, op_info in schema_info['operations'].items():
            print(f"  • {op_name}")


def save_schema_to_file(schema_info, endpoint_name: str):
    """Save schema as JSON file"""
    import os
    os.makedirs("out/schemas", exist_ok=True)
    schema_file = f"out/schemas/{endpoint_name}_schema.json"

    with open(schema_file, 'w', encoding='utf-8') as f:
        json.dump(schema_info, f, indent=2, default=str)

    return schema_file