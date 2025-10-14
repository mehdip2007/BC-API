import json
import re
from typing import Dict, Set, List, Tuple
from difflib import SequenceMatcher


def load_json_file(file_path: str) -> Dict:
    """Load JSON file with UTF-8-sig encoding to handle BOM"""
    try:
        with open(file_path, 'r', encoding='utf-8-sig') as f:
            return json.load(f)
    except UnicodeDecodeError:
        with open(file_path, 'r', encoding='utf-8') as f:
            return json.load(f)


def extract_fields_from_odata(odata_dict: Dict) -> Set[str]:
    """Extract field names from OData JSON, excluding metadata fields"""
    metadata_fields = {'@odata.context', '@odata.etag', '@odata.id'}
    return {key for key in odata_dict.keys() if key not in metadata_fields}


def extract_fields_from_soap_schema(soap_schema: Dict, type_name: str) -> Set[str]:
    """Extract field names from SOAP schema for a specific type"""
    fields = set()

    type_variations = [
        type_name,
        f"ns0:{type_name}",
        f"urn:microsoft-dynamics-schemas/page/salesinvoice:{type_name}"
    ]

    for variation in type_variations:
        if variation in soap_schema.get('complex_types', {}):
            type_info = soap_schema['complex_types'][variation]
            if 'fields' in type_info:
                fields = set(type_info['fields'].keys())
                break

    return fields


def normalize_field_name(field_name: str) -> str:
    """Normalize field names while preserving semantics"""
    if not field_name:
        return ""

    # Convert to lowercase and remove underscores
    normalized = field_name.lower().replace('_', '')

    # Standardize common abbreviations but preserve semantics
    replacements = {
        'no': 'number',
        'id': 'id',  # Keep as is
        'amt': 'amount',
        'qty': 'quantity',
        'desc': 'description',
        'cust': 'customer',
        'inv': 'invoice',
        'doc': 'document',
    }

    for old, new in replacements.items():
        normalized = normalized.replace(old, new)

    return normalized


def semantic_similarity(field1: str, field2: str) -> float:
    """Calculate semantic similarity between two field names"""
    norm1 = normalize_field_name(field1)
    norm2 = normalize_field_name(field2)

    # Exact match after normalization
    if norm1 == norm2:
        return 1.0

    # Sequence similarity
    seq_similarity = SequenceMatcher(None, norm1, norm2).ratio()

    # Word-based similarity
    words1 = set(re.findall(r'[a-z]+', norm1))
    words2 = set(re.findall(r'[a-z]+', norm2))

    if words1 and words2:
        word_similarity = len(words1.intersection(words2)) / len(words1.union(words2))
    else:
        word_similarity = 0

    # Combined score (weighted)
    combined_score = (seq_similarity * 0.4) + (word_similarity * 0.6)

    # Penalize mismatched prefixes
    prefixes = ['sell', 'bill', 'ship']
    prefix1 = next((p for p in prefixes if norm1.startswith(p)), None)
    prefix2 = next((p for p in prefixes if norm2.startswith(p)), None)

    if prefix1 and prefix2 and prefix1 != prefix2:
        combined_score *= 0.3  # Heavy penalty for wrong prefix

    return combined_score


def find_semantic_matches(soap_fields: Set[str], odata_fields: Set[str], threshold: float = 0.7) -> Dict[
    str, List[Tuple[str, float]]]:
    """Find semantic matches with confidence scores"""
    matches = {}

    for soap_field in soap_fields:
        field_matches = []
        for odata_field in odata_fields:
            similarity = semantic_similarity(soap_field, odata_field)
            if similarity >= threshold:
                field_matches.append((odata_field, similarity))

        # Sort by confidence score (highest first)
        field_matches.sort(key=lambda x: x[1], reverse=True)
        if field_matches:
            matches[soap_field] = field_matches

    return matches


def compare_schemas():
    """Main comparison function"""
    # Load all data sources
    try:
        soap_schema = load_json_file('out/schemas/sales_invoice_schema.json')
        print("✅ Loaded SOAP schema")
    except FileNotFoundError as e:
        print(f"❌ Error loading SOAP schema: {e}")
        return

    try:
        odata_header = load_json_file('salesInvoice_header.json')
        print("✅ Loaded OData header")
    except FileNotFoundError as e:
        print(f"❌ Error loading OData header: {e}")
        odata_header = None

    try:
        odata_lines = load_json_file('salesInvoice_lines.json')
        print("✅ Loaded OData lines")
    except FileNotFoundError as e:
        print(f"❌ Error loading OData lines: {e}")
        odata_lines = None

    print("\n=== SCHEMA COMPARISON RESULTS ===\n")

    # Header comparison
    if odata_header:
        odata_header_fields = extract_fields_from_odata(odata_header)
        soap_header_fields = extract_fields_from_soap_schema(soap_schema, 'SalesInvoice')

        print("📋 HEADER FIELDS COMPARISON")
        print_comparison(soap_header_fields, odata_header_fields, "SOAP", "OData")

        print("\n🔄 HEADER - SEMANTIC FIELD MAPPINGS")
        semantic_matches = find_semantic_matches(soap_header_fields, odata_header_fields, 0.8)
        print_semantic_matches(semantic_matches)
    else:
        print("📋 HEADER FIELDS: OData header not available for comparison")

    # Line comparison
    if odata_lines and 'value' in odata_lines and len(odata_lines['value']) > 0:
        odata_line_fields = extract_fields_from_odata(odata_lines['value'][0])
        soap_line_fields = extract_fields_from_soap_schema(soap_schema, 'Sales_Invoice_Line')

        print("\n📋 LINE FIELDS COMPARISON")
        print_comparison(soap_line_fields, odata_line_fields, "SOAP", "OData")

        print("\n🔄 LINE - SEMANTIC FIELD MAPPINGS")
        semantic_matches = find_semantic_matches(soap_line_fields, odata_line_fields, 0.8)
        print_semantic_matches(semantic_matches)
    else:
        print("\n📋 LINE FIELDS: OData lines not available for comparison")


def print_comparison(set1: Set[str], set2: Set[str], label1: str, label2: str):
    """Print comparison between two field sets"""
    common = set1.intersection(set2)
    only_in_set1 = set1 - set2
    only_in_set2 = set2 - set1

    print(f"Common fields ({len(common)}):")
    for field in sorted(common):
        print(f"  ✅ {field}")

    print(f"\nOnly in {label1} ({len(only_in_set1)}):")
    for field in sorted(only_in_set1):
        print(f"  🔶 {field}")

    print(f"\nOnly in {label2} ({len(only_in_set2)}):")
    for field in sorted(only_in_set2):
        print(f"  🔷 {field}")


def print_semantic_matches(semantic_matches: Dict[str, List[Tuple[str, float]]]):
    """Print semantic matches with confidence scores"""
    if not semantic_matches:
        print("  No semantic matches found")
        return

    high_confidence = 0
    medium_confidence = 0

    for soap_field, matches in semantic_matches.items():
        best_match, best_score = matches[0]

        if best_score >= 0.95:
            print(f"  ✅ Exact match: '{soap_field}' → '{best_match}' ({best_score:.2f})")
            high_confidence += 1
        elif best_score >= 0.8:
            print(f"  🔷 High confidence: '{soap_field}' → '{best_match}' ({best_score:.2f})")
            high_confidence += 1
        elif best_score >= 0.6:
            print(f"  🔶 Medium confidence: '{soap_field}' → '{best_match}' ({best_score:.2f})")
            medium_confidence += 1

        # Show alternative matches if any
        if len(matches) > 1:
            for alt_match, alt_score in matches[1:3]:  # Show top 3 alternatives
                if alt_score >= 0.6:
                    print(f"      ↳ Alternative: '{alt_match}' ({alt_score:.2f})")

    print(f"  Found {high_confidence} high-confidence and {medium_confidence} medium-confidence matches")


def generate_field_mapping_report():
    """Generate a detailed mapping report with semantic matches"""
    print("\n" + "=" * 50)
    print("Generating detailed mapping report...")

    try:
        # Load data
        soap_schema = load_json_file('out/schemas/sales_invoice_schema.json')
        odata_header = load_json_file('salesInvoice_header.json')
        odata_lines = load_json_file('salesInvoice_lines.json')

        # Extract fields
        odata_header_fields = extract_fields_from_odata(odata_header)
        odata_line_fields = extract_fields_from_odata(odata_lines['value'][0])
        soap_header_fields = extract_fields_from_soap_schema(soap_schema, 'SalesInvoice')
        soap_line_fields = extract_fields_from_soap_schema(soap_schema, 'Sales_Invoice_Line')

        # Find semantic matches
        header_semantic_matches = find_semantic_matches(soap_header_fields, odata_header_fields, 0.6)
        line_semantic_matches = find_semantic_matches(soap_line_fields, odata_line_fields, 0.6)

        # Create detailed mapping report
        report = {
            'header_mapping': create_detailed_mapping(soap_header_fields, odata_header_fields, header_semantic_matches),
            'line_mapping': create_detailed_mapping(soap_line_fields, odata_line_fields, line_semantic_matches),
            'summary': {
                'header_common_count': len(soap_header_fields.intersection(odata_header_fields)),
                'header_soap_only_count': len(soap_header_fields - odata_header_fields),
                'header_odata_only_count': len(odata_header_fields - soap_header_fields),
                'line_common_count': len(soap_line_fields.intersection(odata_line_fields)),
                'line_soap_only_count': len(soap_line_fields - odata_line_fields),
                'line_odata_only_count': len(odata_line_fields - soap_line_fields),
                'header_semantic_matches_count': len(header_semantic_matches),
                'line_semantic_matches_count': len(line_semantic_matches),
            }
        }

        # Save report
        import os
        os.makedirs("out/schemas", exist_ok=True)
        report_file = 'out/schemas/field_mapping_report.json'
        with open(report_file, 'w', encoding='utf-8') as f:
            json.dump(report, f, indent=2, ensure_ascii=False)

        print(f"💾 Detailed mapping report saved to: {report_file}")

        # Print summary of semantic matches
        print(f"\n📊 SEMANTIC MATCHING SUMMARY:")
        print(f"  Header: {len(header_semantic_matches)} potential mappings found")
        print(f"  Lines: {len(line_semantic_matches)} potential mappings found")

        return report

    except Exception as e:
        print(f"❌ Error generating mapping report: {e}")
        return None


def create_detailed_mapping(soap_fields: Set[str], odata_fields: Set[str], semantic_matches: Dict) -> Dict:
    """Create detailed field mapping between SOAP and OData"""
    common = sorted(soap_fields.intersection(odata_fields))
    soap_only = sorted(soap_fields - odata_fields)
    odata_only = sorted(odata_fields - soap_fields)

    # Convert semantic matches to serializable format
    serializable_matches = {}
    for soap_field, matches in semantic_matches.items():
        serializable_matches[soap_field] = [{"field": match[0], "confidence": match[1]} for match in matches]

    return {
        'common_fields': common,
        'soap_only_fields': soap_only,
        'odata_only_fields': odata_only,
        'semantic_mappings': serializable_matches
    }


    # Exact matches (confidence ≥ 0.95): 'Due_Date' → 'dueDate'
    # High confidence (confidence ≥ 0.8): Fields that are semantically very similar
    # Medium confidence (confidence ≥ 0.6): Fields that share significant similarities
    # Prefix penalty: Heavily penalizes mismatched prefixes like "Sell_to" vs "Ship_to"

if __name__ == "__main__":
    compare_schemas()
    generate_field_mapping_report()
