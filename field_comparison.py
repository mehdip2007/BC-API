import json
import re
import os
from typing import Dict, Set, List, Tuple
from difflib import SequenceMatcher
import pandas as pd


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


def build_abbreviation_dict(fields_set: Set[str]) -> Dict[str, List[str]]:
    """Build abbreviation dictionary from actual field names"""
    abbreviations = {}
    all_words = set()

    # Extract all words from field names
    for field in fields_set:
        # Split by various delimiters
        words = re.findall(r'[A-Za-z][a-z]*|[A-Z]+(?=[A-Z]|$)', field.replace('_', ' '))
        all_words.update(words)

    # Find potential abbreviations (short forms that match beginnings of longer words)
    word_list = sorted(all_words, key=len, reverse=True)

    for word in word_list:
        if len(word) <= 3:
            continue

        potential_abbrevs = []
        for other_word in word_list:
            if word == other_word:
                continue
            if other_word.lower().startswith(word.lower()[:3]) and len(other_word) > len(word):
                potential_abbrevs.append(other_word)

        if potential_abbrevs:
            abbreviations[word] = potential_abbrevs

    # Add common known abbreviations
    common_abbrevs = {
        'Invoice': ['Inv'],
        'Amount': ['Amt'],
        'Discount': ['Disc'],
        'Number': ['No'],
        'Quantity': ['Qty'],
        'Description': ['Desc'],
        'Customer': ['Cust'],
        'Document': ['Doc'],
    }

    for full, short_forms in common_abbrevs.items():
        if full in abbreviations:
            abbreviations[full].extend(short_forms)
        else:
            abbreviations[full] = short_forms

    return abbreviations


def normalize_field_name(field_name: str) -> str:
    """Normalize field names while preserving semantics"""
    if not field_name:
        return ""

    # Convert to lowercase and remove underscores
    normalized = field_name.lower().replace('_', '')

    # Standardize common abbreviations but preserve semantics
    replacements = {
        'no': 'number',
        'amt': 'amount',
        'qty': 'quantity',
        'desc': 'description',
        'cust': 'customer',
        'inv': 'invoice',
        'doc': 'document',
        'disc': 'discount',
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


def stage1_semantic_matches(soap_fields: Set[str], odata_fields: Set[str], threshold: float = 0.7) -> Dict[
    str, List[Tuple[str, float]]]:
    """Stage 1: High-precision semantic matching"""
    matches = {}

    for soap_field in soap_fields:
        field_matches = []
        for odata_field in odata_fields:
            similarity = semantic_similarity(soap_field, odata_field)
            if similarity >= threshold:
                field_matches.append((odata_field, similarity, "semantic"))

        # Sort by confidence score (highest first)
        field_matches.sort(key=lambda x: x[1], reverse=True)
        if field_matches:
            matches[soap_field] = field_matches

    return matches


def stage2_word_stemming_matches(soap_fields: Set[str], odata_fields: Set[str], abbreviation_dict: Dict,
                                 threshold: float = 0.5) -> Dict[str, List[Tuple[str, float]]]:
    """Stage 2: Word stemming and abbreviation matching"""
    matches = {}

    for soap_field in soap_fields:
        field_matches = []

        # Normalize soap field (expand abbreviations)
        normalized_soap = soap_field.lower()
        for full, short_forms in abbreviation_dict.items():
            for short in short_forms:
                if short.lower() in normalized_soap:
                    normalized_soap = normalized_soap.replace(short.lower(), full.lower())

        for odata_field in odata_fields:
            # Normalize odata field (expand abbreviations)
            normalized_odata = odata_field.lower()
            for full, short_forms in abbreviation_dict.items():
                for short in short_forms:
                    if short.lower() in normalized_odata:
                        normalized_odata = normalized_odata.replace(short.lower(), full.lower())

            # Calculate similarity on normalized fields
            similarity = SequenceMatcher(None, normalized_soap, normalized_odata).ratio()

            # Bonus for shared words
            soap_words = set(re.findall(r'[a-z]+', normalized_soap))
            odata_words = set(re.findall(r'[a-z]+', normalized_odata))
            if soap_words and odata_words:
                word_similarity = len(soap_words.intersection(odata_words)) / len(soap_words.union(odata_words))
                similarity = (similarity + word_similarity) / 2

            if similarity >= threshold:
                field_matches.append((odata_field, similarity, "word_stemming"))

        # Sort by confidence score
        field_matches.sort(key=lambda x: x[1], reverse=True)
        if field_matches:
            matches[soap_field] = field_matches

    return matches


def stage3_pattern_matches(soap_fields: Set[str], odata_fields: Set[str], threshold: float = 0.4) -> Dict[
    str, List[Tuple[str, float]]]:
    """Stage 3: Pattern-based matching for discovery"""
    matches = {}

    for soap_field in soap_fields:
        field_matches = []
        soap_normalized = normalize_field_name(soap_field)

        for odata_field in odata_fields:
            odata_normalized = normalize_field_name(odata_field)

            # Check if one contains the other
            if soap_normalized in odata_normalized or odata_normalized in soap_normalized:
                containment_score = max(
                    len(soap_normalized) / len(odata_normalized) if soap_normalized in odata_normalized else 0,
                    len(odata_normalized) / len(soap_normalized) if odata_normalized in soap_normalized else 0
                )
                if containment_score >= threshold:
                    field_matches.append((odata_field, containment_score, "pattern"))

            # Check for shared significant words
            soap_words = set(re.findall(r'[a-z]{4,}', soap_normalized))  # Words with 4+ chars
            odata_words = set(re.findall(r'[a-z]{4,}', odata_normalized))

            if soap_words and odata_words:
                shared_words = soap_words.intersection(odata_words)
                if shared_words:
                    word_score = len(shared_words) / min(len(soap_words), len(odata_words))
                    if word_score >= threshold:
                        field_matches.append((odata_field, word_score, "pattern"))

        # Sort by confidence score
        field_matches.sort(key=lambda x: x[1], reverse=True)
        if field_matches:
            matches[soap_field] = field_matches

    return matches


def combine_matches(stage1_matches: Dict, stage2_matches: Dict, stage3_matches: Dict) -> Dict[
    str, List[Tuple[str, float, str]]]:
    """Combine matches from all stages, removing duplicates and keeping highest confidence"""
    combined = {}

    all_soap_fields = set(stage1_matches.keys()) | set(stage2_matches.keys()) | set(stage3_matches.keys())

    for soap_field in all_soap_fields:
        all_matches = []

        # Add matches from all stages
        if soap_field in stage1_matches:
            all_matches.extend(stage1_matches[soap_field])
        if soap_field in stage2_matches:
            all_matches.extend(stage2_matches[soap_field])
        if soap_field in stage3_matches:
            all_matches.extend(stage3_matches[soap_field])

        # Remove duplicates and keep highest confidence for each odata field
        best_matches = {}
        for match in all_matches:
            odata_field, confidence, stage = match
            if odata_field not in best_matches or confidence > best_matches[odata_field][1]:
                best_matches[odata_field] = (odata_field, confidence, stage)

        # Convert back to list and sort by confidence
        final_matches = list(best_matches.values())
        final_matches.sort(key=lambda x: x[1], reverse=True)

        if final_matches:
            combined[soap_field] = final_matches

    return combined


def categorize_matches(combined_matches: Dict[str, List[Tuple[str, float, str]]]) -> Dict[str, Dict]:
    """Categorize matches by confidence level"""
    categorized = {
        'high_confidence': {},  # >= 0.8
        'medium_confidence': {},  # 0.6 - 0.79
        'low_confidence': {},  # 0.4 - 0.59
        'discovery': {}  # < 0.4
    }

    for soap_field, matches in combined_matches.items():
        for match in matches:
            odata_field, confidence, stage = match

            if confidence >= 0.8:
                category = 'high_confidence'
            elif confidence >= 0.6:
                category = 'medium_confidence'
            elif confidence >= 0.4:
                category = 'low_confidence'
            else:
                category = 'discovery'

            if soap_field not in categorized[category]:
                categorized[category][soap_field] = []

            categorized[category][soap_field].append({
                'odata_field': odata_field,
                'confidence': confidence,
                'stage': stage
            })

    return categorized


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

    print("\n=== MULTI-STAGE SCHEMA COMPARISON ===\n")

    results = {}

    # Header comparison
    if odata_header:
        odata_header_fields = extract_fields_from_odata(odata_header)
        soap_header_fields = extract_fields_from_soap_schema(soap_schema, 'SalesInvoice')

        print("📋 HEADER FIELDS ANALYSIS")
        results['header'] = perform_multi_stage_matching(
            soap_header_fields, odata_header_fields, "Header"
        )
    else:
        print("📋 HEADER FIELDS: OData header not available for comparison")

    # Line comparison
    if odata_lines and 'value' in odata_lines and len(odata_lines['value']) > 0:
        odata_line_fields = extract_fields_from_odata(odata_lines['value'][0])
        soap_line_fields = extract_fields_from_soap_schema(soap_schema, 'Sales_Invoice_Line')

        print("\n📋 LINE FIELDS ANALYSIS")
        results['line'] = perform_multi_stage_matching(
            soap_line_fields, odata_line_fields, "Line"
        )
    else:
        print("\n📋 LINE FIELDS: OData lines not available for comparison")

    return results


def perform_multi_stage_matching(soap_fields: Set[str], odata_fields: Set[str], section: str) -> Dict:
    """Perform multi-stage matching for a section"""
    # Build abbreviation dictionary from actual fields
    all_fields = soap_fields.union(odata_fields)
    abbreviation_dict = build_abbreviation_dict(all_fields)

    # Run all matching stages
    stage1_matches = stage1_semantic_matches(soap_fields, odata_fields, 0.7)
    stage2_matches = stage2_word_stemming_matches(soap_fields, odata_fields, abbreviation_dict, 0.5)
    stage3_matches = stage3_pattern_matches(soap_fields, odata_fields, 0.4)

    # Combine and categorize matches
    combined_matches = combine_matches(stage1_matches, stage2_matches, stage3_matches)
    categorized_matches = categorize_matches(combined_matches)

    # Print results
    print_matching_results(categorized_matches, section)

    return {
        'soap_fields': sorted(soap_fields),
        'odata_fields': sorted(odata_fields),
        'categorized_matches': categorized_matches,
        'abbreviation_dict': abbreviation_dict
    }


def print_matching_results(categorized_matches: Dict, section: str):
    """Print matching results by confidence category"""
    print(f"\n🔄 {section} - FIELD MAPPINGS:")

    # High confidence
    high_count = len(categorized_matches['high_confidence'])
    if high_count > 0:
        print(f"\n  ✅ HIGH CONFIDENCE ({high_count}):")
        for soap_field, matches in categorized_matches['high_confidence'].items():
            best_match = matches[0]
            print(f"     {soap_field} → {best_match['odata_field']} ({best_match['confidence']:.2f})")

    # Medium confidence
    medium_count = len(categorized_matches['medium_confidence'])
    if medium_count > 0:
        print(f"\n  🔷 MEDIUM CONFIDENCE ({medium_count}):")
        for soap_field, matches in categorized_matches['medium_confidence'].items():
            best_match = matches[0]
            print(f"     {soap_field} → {best_match['odata_field']} ({best_match['confidence']:.2f})")

    # Low confidence
    low_count = len(categorized_matches['low_confidence'])
    if low_count > 0:
        print(f"\n  🔶 LOW CONFIDENCE ({low_count}):")
        for soap_field, matches in categorized_matches['low_confidence'].items():
            best_match = matches[0]
            print(f"     {soap_field} → {best_match['odata_field']} ({best_match['confidence']:.2f})")

    # Discovery
    discovery_count = len(categorized_matches['discovery'])
    if discovery_count > 0:
        print(f"\n  🔍 DISCOVERY ({discovery_count} - Manual Review):")
        for soap_field, matches in categorized_matches['discovery'].items():
            best_match = matches[0]
            print(f"     {soap_field} → {best_match['odata_field']} ({best_match['confidence']:.2f})")


def generate_comprehensive_report(results: Dict):
    """Generate comprehensive JSON and Excel reports"""
    print("\n" + "=" * 50)
    print("Generating comprehensive reports...")

    try:
        # Create comprehensive report structure
        report = {
            'summary': {},
            'header_mapping': {},
            'line_mapping': {},
            'statistics': {}
        }

        # Process header results
        if 'header' in results:
            header_data = results['header']
            report['header_mapping'] = {
                'soap_fields': header_data['soap_fields'],
                'odata_fields': header_data['odata_fields'],
                'categorized_matches': header_data['categorized_matches'],
                'abbreviation_dict': header_data['abbreviation_dict']
            }

            # Header statistics
            header_stats = calculate_statistics(header_data['categorized_matches'])
            report['statistics']['header'] = header_stats

        # Process line results
        if 'line' in results:
            line_data = results['line']
            report['line_mapping'] = {
                'soap_fields': line_data['soap_fields'],
                'odata_fields': line_data['odata_fields'],
                'categorized_matches': line_data['categorized_matches'],
                'abbreviation_dict': line_data['abbreviation_dict']
            }

            # Line statistics
            line_stats = calculate_statistics(line_data['categorized_matches'])
            report['statistics']['line'] = line_stats

        # Overall summary
        report['summary'] = create_overall_summary(report['statistics'])

        # Save JSON report
        os.makedirs("out/schemas", exist_ok=True)
        json_report_file = 'out/schemas/comprehensive_mapping_report.json'
        with open(json_report_file, 'w', encoding='utf-8') as f:
            json.dump(report, f, indent=2, ensure_ascii=False)

        print(f"💾 JSON report saved to: {json_report_file}")

        # Generate Excel report
        excel_report_file = generate_excel_report(report)
        print(f"💾 Excel report saved to: {excel_report_file}")

        return report

    except Exception as e:
        print(f"❌ Error generating comprehensive report: {e}")
        return None


def calculate_statistics(categorized_matches: Dict) -> Dict:
    """Calculate statistics for categorized matches"""
    stats = {
        'high_confidence_count': len(categorized_matches['high_confidence']),
        'medium_confidence_count': len(categorized_matches['medium_confidence']),
        'low_confidence_count': len(categorized_matches['low_confidence']),
        'discovery_count': len(categorized_matches['discovery']),
        'total_matches': (
                len(categorized_matches['high_confidence']) +
                len(categorized_matches['medium_confidence']) +
                len(categorized_matches['low_confidence']) +
                len(categorized_matches['discovery'])
        )
    }

    if stats['total_matches'] > 0:
        stats['high_confidence_percentage'] = (stats['high_confidence_count'] / stats['total_matches']) * 100
        stats['medium_confidence_percentage'] = (stats['medium_confidence_count'] / stats['total_matches']) * 100
        stats['low_confidence_percentage'] = (stats['low_confidence_count'] / stats['total_matches']) * 100
        stats['discovery_percentage'] = (stats['discovery_count'] / stats['total_matches']) * 100
    else:
        stats.update({
            'high_confidence_percentage': 0,
            'medium_confidence_percentage': 0,
            'low_confidence_percentage': 0,
            'discovery_percentage': 0
        })

    return stats


def create_overall_summary(statistics: Dict) -> Dict:
    """Create overall summary of the mapping results"""
    summary = {
        'total_high_confidence': 0,
        'total_medium_confidence': 0,
        'total_low_confidence': 0,
        'total_discovery': 0,
        'total_matches': 0
    }

    for section, stats in statistics.items():
        summary['total_high_confidence'] += stats['high_confidence_count']
        summary['total_medium_confidence'] += stats['medium_confidence_count']
        summary['total_low_confidence'] += stats['low_confidence_count']
        summary['total_discovery'] += stats['discovery_count']
        summary['total_matches'] += stats['total_matches']

    if summary['total_matches'] > 0:
        summary['success_rate'] = (
                (summary['total_high_confidence'] + summary['total_medium_confidence']) /
                summary['total_matches'] * 100
        )
    else:
        summary['success_rate'] = 0

    return summary


def generate_excel_report(report: Dict) -> str:
    """Generate Excel report with multiple sheets"""
    excel_file = 'out/schemas/comprehensive_mapping_report.xlsx'

    with pd.ExcelWriter(excel_file, engine='openpyxl') as writer:

        # Summary Sheet
        summary_data = []
        if 'summary' in report:
            summary = report['summary']
            summary_data.append(['Total High Confidence Matches', summary['total_high_confidence']])
            summary_data.append(['Total Medium Confidence Matches', summary['total_medium_confidence']])
            summary_data.append(['Total Low Confidence Matches', summary['total_low_confidence']])
            summary_data.append(['Total Discovery Matches', summary['total_discovery']])
            summary_data.append(['Total Matches', summary['total_matches']])
            summary_data.append(['Overall Success Rate', f"{summary.get('success_rate', 0):.1f}%"])

        pd.DataFrame(summary_data, columns=['Metric', 'Value']).to_excel(
            writer, sheet_name='Summary', index=False
        )

        # Header Sheets
        if 'header_mapping' in report:
            header_data = report['header_mapping']
            generate_section_excel_sheets(writer, header_data, 'Header')

        # Line Sheets
        if 'line_mapping' in report:
            line_data = report['line_mapping']
            generate_section_excel_sheets(writer, line_data, 'Line')

        # Statistics Sheet
        stats_data = []
        if 'statistics' in report:
            for section, stats in report['statistics'].items():
                stats_data.append([
                    section.title(),
                    stats['high_confidence_count'],
                    stats['medium_confidence_count'],
                    stats['low_confidence_count'],
                    stats['discovery_count'],
                    stats['total_matches'],
                    f"{stats.get('high_confidence_percentage', 0):.1f}%",
                    f"{stats.get('medium_confidence_percentage', 0):.1f}%"
                ])

        pd.DataFrame(stats_data, columns=[
            'Section', 'High Confidence', 'Medium Confidence', 'Low Confidence',
            'Discovery', 'Total Matches', 'High %', 'Medium %'
        ]).to_excel(writer, sheet_name='Statistics', index=False)

    return excel_file


def generate_section_excel_sheets(writer, section_data: Dict, section_name: str):
    """Generate Excel sheets for a specific section (Header/Line)"""

    # High Confidence Matches
    high_conf_data = []
    for soap_field, matches in section_data['categorized_matches']['high_confidence'].items():
        for match in matches:
            high_conf_data.append([
                soap_field,
                match['odata_field'],
                match['confidence'],
                match['stage'],
                'Ready to Use'
            ])

    if high_conf_data:
        pd.DataFrame(high_conf_data, columns=[
            'SOAP Field', 'OData Field', 'Confidence', 'Matching Stage', 'Status'
        ]).to_excel(writer, sheet_name=f'{section_name}_High_Confidence', index=False)

    # Medium Confidence Matches
    medium_conf_data = []
    for soap_field, matches in section_data['categorized_matches']['medium_confidence'].items():
        for match in matches:
            medium_conf_data.append([
                soap_field,
                match['odata_field'],
                match['confidence'],
                match['stage'],
                'Review Recommended'
            ])

    if medium_conf_data:
        pd.DataFrame(medium_conf_data, columns=[
            'SOAP Field', 'OData Field', 'Confidence', 'Matching Stage', 'Status'
        ]).to_excel(writer, sheet_name=f'{section_name}_Medium_Confidence', index=False)

    # Low Confidence Matches
    low_conf_data = []
    for soap_field, matches in section_data['categorized_matches']['low_confidence'].items():
        for match in matches:
            low_conf_data.append([
                soap_field,
                match['odata_field'],
                match['confidence'],
                match['stage'],
                'Needs Review'
            ])

    if low_conf_data:
        pd.DataFrame(low_conf_data, columns=[
            'SOAP Field', 'OData Field', 'Confidence', 'Matching Stage', 'Status'
        ]).to_excel(writer, sheet_name=f'{section_name}_Low_Confidence', index=False)

    # Discovery Matches
    discovery_data = []
    for soap_field, matches in section_data['categorized_matches']['discovery'].items():
        for match in matches:
            discovery_data.append([
                soap_field,
                match['odata_field'],
                match['confidence'],
                match['stage'],
                'Manual Review Required'
            ])

    if discovery_data:
        pd.DataFrame(discovery_data, columns=[
            'SOAP Field', 'OData Field', 'Confidence', 'Matching Stage', 'Status'
        ]).to_excel(writer, sheet_name=f'{section_name}_Discovery', index=False)

    # SOAP Only Fields
    soap_only = set(section_data['soap_fields'])
    for category in section_data['categorized_matches'].values():
        soap_only -= set(category.keys())

    if soap_only:
        pd.DataFrame(sorted(soap_only), columns=['SOAP Only Fields']).to_excel(
            writer, sheet_name=f'{section_name}_SOAP_Only', index=False
        )

    # OData Only Fields
    odata_only = set(section_data['odata_fields'])
    for category in section_data['categorized_matches'].values():
        for matches in category.values():
            for match in matches:
                if match['odata_field'] in odata_only:
                    odata_only.remove(match['odata_field'])

    if odata_only:
        pd.DataFrame(sorted(odata_only), columns=['OData Only Fields']).to_excel(
            writer, sheet_name=f'{section_name}_OData_Only', index=False
        )


if __name__ == "__main__":
    # Run the comparison
    results = compare_schemas()

    # Generate comprehensive reports
    if results:
        generate_comprehensive_report(results)

        # Print final summary
        print("\n🎉 COMPREHENSIVE ANALYSIS COMPLETE!")
        print("📊 Reports generated:")
        print("   - JSON: out/schemas/comprehensive_mapping_report.json")
        print("   - Excel: out/schemas/comprehensive_mapping_report.xlsx")
        print("\n📋 Excel contains sheets for:")
        print("   - Summary, Statistics")
        print("   - High/Medium/Low confidence matches")
        print("   - Discovery matches (manual review)")
        print("   - SOAP only and OData only fields")