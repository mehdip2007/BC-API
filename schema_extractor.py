from zeep import Client
from zeep.transports import Transport
from zeep import Settings
from auth import ntlm_session_for
import json


def extract_known_types(client, schema_info):
    """Extract known Business Central types by name"""
    known_types = [
        'SalesInvoice', 'Sales_Invoice_Line',
        'SalesInvoice_Fields', 'SalesInvoice_List',
        'CustomerCard', 'CustomerCard_Fields', 'CustomerCard_List'
    ]

    for type_name in known_types:
        try:
            variations = [
                f"ns0:{type_name}",
                type_name,
                f"urn:microsoft-dynamics-schemas/page/salesinvoice:{type_name}",
                f"urn:microsoft-dynamics-schemas/page/customercard:{type_name}"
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

    types = client.wsdl.types.types

    try:
        if hasattr(types, '_objects') and isinstance(types._objects, dict):
            for type_name, type_def in types._objects.items():
                process_type_definition(type_name, type_def, schema_info)
        else:
            # Assume types is iterable of type definitions
            for type_def in types:
                type_name = getattr(type_def, 'name', str(type_def))
                process_type_definition(type_name, type_def, schema_info)
    except Exception as e:
        print(f"Error iterating types: {e}")
        extract_known_types(client, schema_info)

    extract_operations(client, schema_info)

    return schema_info


def format_type(element_type):
    """
    Recursively format the element type into a readable string,
    handling complex types, XSD types, and simple types.
    """
    # If element_type is a Zeep ComplexType object, get its name
    if hasattr(element_type, 'name'):
        base_type = element_type.name
    elif isinstance(element_type, str):
        base_type = element_type
    else:
        try:
            base_type = str(element_type)
        except Exception:
            base_type = 'Unknown'

    # Basic handling for XSD types
    if base_type.startswith('xsd:'):
        friendly_type = base_type.replace('xsd:', '')
        return f"{friendly_type.capitalize()}(value)"

    # Handle complex types to show only type name with value
    if base_type:
        return f"{base_type}(value)"

    return 'Unknown'


def process_type_definition(type_name, type_def, schema_info):
    """Process a single type definition and add to schema_info"""
    type_str = str(type_name)

    try:
        if hasattr(type_def, 'elements'):
            schema_info['complex_types'][type_str] = {
                'type': 'complex',
                'fields': {}
            }

            elems = type_def.elements
            if isinstance(elems, dict):
                items = elems.items()
            elif isinstance(elems, list):
                if all(isinstance(x, tuple) and len(x) == 2 for x in elems):
                    items = elems
                else:
                    items = [(e.name, e) for e in elems]
            else:
                items = []

            for element_name, element in items:
                formatted_type = format_type(getattr(element, 'type', 'Unknown'))

                schema_info['complex_types'][type_str]['fields'][element_name] = {
                    'type': formatted_type,
                    'required': not getattr(element, 'is_optional', False),
                    'min_occurs': getattr(element, 'min_occurs', 0),
                    'max_occurs': getattr(element, 'max_occurs', 1),
                }

        elif hasattr(type_def, 'base_type'):
            schema_info['simple_types'][type_str] = {
                'type': 'simple',
                'base_type': str(type_def.base_type),
                'restrictions': getattr(type_def, 'restrictions', {})
            }
    except Exception as e:
        print(f"Warning: Could not process type {type_str}: {e}")


def extract_operations(client, schema_info):
    """Extract available operations and their input/output details"""

    def get_parts_from_body(body):
        if body is None:
            return None
        parts_info = {}

        # Try to get elements directly
        if hasattr(body, 'elements'):
            for name, elem in body.elements.items():
                parts_info[name] = str(elem.type)
        # Otherwise try to call signature() method to get parameter info
        elif hasattr(body, 'signature'):
            try:
                sig = body.signature()  # Call the method
                if isinstance(sig, (list, tuple)):
                    # signature() returns a tuple/list of parameters
                    parts_info['parameters'] = [str(p) for p in sig]
                else:
                    parts_info['signature'] = str(sig)
            except Exception as e:
                parts_info['error'] = str(e)

        return parts_info if parts_info else None

    try:
        for service in client.wsdl.services.values():
            for port in service.ports.values():
                for op_name, operation in port.binding._operations.items():
                    input_body = getattr(operation.input, 'body', None)
                    output_body = getattr(operation.output, 'body', None)

                    schema_info['operations'][op_name] = {
                        'input': get_parts_from_body(input_body),
                        'output': get_parts_from_body(output_body)
                    }
    except Exception as e:
        print(f"Warning: Could not extract operations: {e}")


def print_schema_summary(schema_info, endpoint_name: str):
    """Print a readable summary of the schema"""
    print(f"\n=== SCHEMA FOR: {endpoint_name} ===")

    if schema_info['complex_types']:
        print("\n📊 COMPLEX TYPES (Tables):")
        for type_name, type_info in schema_info['complex_types'].items():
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
