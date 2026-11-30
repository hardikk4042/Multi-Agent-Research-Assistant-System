"""Script to generate tests/fixtures/exhaustive_test_report.pdf and its truth file.

Generates a 24-page document for "Veltrix Dynamics — Fiscal & Operational Review"
with:
- Footer marker on every page: "DOC-TEST | Page XX of 24"
- ~3 checkable factual sentences per page
- Traps & edge cases:
  a) Boundary fact: last sentence of page 4 + first sentence of page 5
  b) Needle fact on page 19 only
  c) Page 12 rendered as image only (no text layer)
  d) Near-duplicate pair on page 3 vs page 7 with different numbers
  f) 2 fabricated facts in the truth file (not in PDF)
"""
from __future__ import annotations

import json
from pathlib import Path
import fitz  # PyMuPDF

FIXTURES_DIR = Path(__file__).parent
PDF_PATH = FIXTURES_DIR / "exhaustive_test_report.pdf"
TRUTH_PATH = FIXTURES_DIR / "exhaustive_test_report.truth.json"

# Define 24 pages of content
PAGE_FACTS = {
    1: [
        ("fact_p01_1", "Veltrix Dynamics was founded in Wilmington, Delaware on October 12, 2014.", "standard"),
        ("fact_p01_2", "The company initiated operations with an angel funding round of $3.5 million led by Horizon Ventures.", "standard"),
        ("fact_p01_3", "Dr. Elena Vance was appointed as the founding Chief Executive Officer in November 2014.", "standard"),
    ],
    2: [
        ("fact_p02_1", "In 2015, Veltrix Dynamics secured patent US-9842104-B2 for its adaptive multi-core thermal dissipation architecture.", "standard"),
        ("fact_p02_2", "The engineering headquarters expanded to Cambridge, Massachusetts, occupying 42,000 square feet.", "standard"),
        ("fact_p02_3", "Initial enterprise software licenses were deployed across 18 Fortune 500 automotive manufacturers.", "standard"),
    ],
    3: [
        ("fact_p03_1", "Veltrix Dynamics recorded annual cloud infrastructure revenue of $412.5 million in fiscal year 2021.", "near_duplicate"),
        ("fact_p03_2", "Operating expenditures for the software platform reached $89.4 million during the 2021 fiscal cycle.", "standard"),
        ("fact_p03_3", "The customer retention rate for tier-one enterprise subscriptions stood at 96.4% in December 2021.", "standard"),
    ],
    4: [
        ("fact_p04_1", "Total headcount across international subsidiaries surpassed 2,450 full-time employees by mid-2022.", "standard"),
        ("fact_p04_2", "The European data processing hub in Frankfurt achieved ISO-27001 security certification in August 2022.", "standard"),
        ("fact_boundary_p04", "In Q4 2022, Veltrix Dynamics commenced construction of the Nevada gigawatt assembly facility with an initial capital allotment of $340 million.", "boundary"),
    ],
    5: [
        ("fact_boundary_p05", "The Nevada gigawatt assembly facility reached complete structural commissioning on March 14, 2023, under budget by $18.5 million.", "boundary"),
        ("fact_p05_2", "Solar photovoltaic generation at the Nevada site supplied 84% of internal manufacturing electricity.", "standard"),
        ("fact_p05_3", "Lithium extraction recycling pilot systems achieved a 91.2% purity recovery benchmark during testing.", "standard"),
    ],
    6: [
        ("fact_p06_1", "Total commercial deliveries of automated robotics reached 1,280 units in early 2023.", "standard"),
        ("fact_p06_2", "Average delivery lead time for enterprise customers was reduced from 84 days to 38 days.", "standard"),
        ("fact_p06_3", "Customer satisfaction scores increased to 4.8 out of 5 across all active service contracts.", "standard"),
    ],
    7: [
        ("fact_p07_1", "Veltrix Dynamics recorded annual cloud infrastructure revenue of $584.2 million in fiscal year 2022.", "near_duplicate"),
        ("fact_p07_2", "International sales accounted for 37.8% of aggregate revenue in 2022, led by the Asia-Pacific region.", "standard"),
        ("fact_p07_3", "Cash reserves and liquid equivalents totaled $1.15 billion at the close of fiscal year 2022.", "standard"),
    ],
    8: [
        ("fact_p08_1", "The artificial intelligence research division published 14 peer-reviewed papers at NeurIPS and ICML in 2023.", "standard"),
        ("fact_p08_2", "Compute cluster cluster-B achieved a continuous uptime reliability score of 99.982% throughout 2023.", "standard"),
        ("fact_p08_3", "Network latency between the Tokyo and Singapore data nodes was optimized to 31.4 milliseconds.", "standard"),
    ],
    9: [
        ("fact_p09_1", "Veltrix Dynamics announced a strategic joint venture with Nordic Power Systems in January 2024.", "standard"),
        ("fact_p09_2", "The joint venture established a dedicated $120 million revolving credit facility for microgrid projects.", "standard"),
        ("fact_p09_3", "Six high-voltage distribution substations were deployed across Sweden and Norway during Q1 2024.", "standard"),
    ],
    10: [
        ("fact_p10_1", "Water recycling filtration closed-loop efficiency reached 97.4% across all battery testing labs in 2024.", "standard"),
        ("fact_p10_2", "Zero-landfill certification was awarded to the Austin, Texas manufacturing plant in February 2024.", "standard"),
        ("fact_p10_3", "Industrial hazardous waste volumes decreased by 44% year-over-year in the battery development sector.", "standard"),
    ],
    11: [
        ("fact_p11_1", "The company successfully completed a corporate green bond offering of $500 million maturing in 2034.", "standard"),
        ("fact_p11_2", "The bond coupon was fixed at 4.25% per annum, attracting an order book oversubscribed by 3.8 times.", "standard"),
        ("fact_p11_3", "Net proceeds from the green bond were ring-fenced exclusively for grid-scale energy storage expansion.", "standard"),
    ],
    12: [
        # Scanned page (image of text, no extractable text layer)
        ("fact_p12_scanned_1", "Autonomous drone delivery trials covered 45,000 nautical miles across coastal logistics routes.", "scanned_image"),
        ("fact_p12_scanned_2", "Federal Aviation Administration certification waiver 107-B was granted on June 8, 2024.", "scanned_image"),
        ("fact_p12_scanned_3", "Battery recharge cycle turnaround averaged 14 minutes per delivery aircraft.", "scanned_image"),
    ],
    13: [
        ("fact_p13_1", "Veltrix Dynamics expanded its enterprise cybersecurity warranty coverage to $25 million per incident.", "standard"),
        ("fact_p13_2", "Over 480,000 endpoint telemetry agents were actively managed by the SecOps console by July 2024.", "standard"),
        ("fact_p13_3", "Mean time to detect simulated intrusion attempts decreased to 4.2 minutes across tested environments.", "standard"),
    ],
    14: [
        ("fact_p14_1", "Employee tuition reimbursement grants benefited 320 staff members across STEM graduate programs.", "standard"),
        ("fact_p14_2", "Internal apprenticeship cohorts achieved a 92% transition rate into full-time engineering roles.", "standard"),
        ("fact_p14_3", "The global paid parental leave policy was standardized at 20 fully compensated weeks in 2024.", "standard"),
    ],
    15: [
        ("fact_p15_1", "Hardware acceleration modules based on RISC-V achieved 2.4 times higher energy efficiency in edge deployments.", "standard"),
        ("fact_p15_2", "Over 250,000 custom ASIC chips were fabricated using a 7-nanometer process node at TSMC.", "standard"),
        ("fact_p15_3", "Thermal dissipation heat pipe redesign decreased peak core temperatures by 11.8 degrees Celsius.", "standard"),
    ],
    16: [
        ("fact_p16_1", "Veltrix Dynamics established its Latin American regional headquarters in São Paulo, Brazil in August 2024.", "standard"),
        ("fact_p16_2", "Initial local contracts secured agreements with 4 Brazilian telecommunications providers.", "standard"),
        ("fact_p16_3", "Regional infrastructure investments committed $45 million over an initial three-year execution horizon.", "standard"),
    ],
    17: [
        ("fact_p17_1", "Containerized microgrid battery packs achieved a cycle life exceeding 6,000 full depth-of-discharge cycles.", "standard"),
        ("fact_p17_2", "Levelized cost of storage dropped to $0.068 per kilowatt-hour under continuous daily dispatch simulations.", "standard"),
        ("fact_p17_3", "Field deployment of 80 megawatt-hours in Arizona demonstrated zero thermal runaway events during peak summer heat.", "standard"),
    ],
    18: [
        ("fact_p18_1", "Veltrix Dynamics achieved carbon-neutral operational status across Scope 1 emissions in September 2024.", "standard"),
        ("fact_p18_2", "Third-party validation was certified by Bureau Veritas following a comprehensive six-month on-site audit.", "standard"),
        ("fact_p18_3", "Corporate fleet electrification reached 78% of all commercial passenger vehicles by Q3 2024.", "standard"),
    ],
    19: [
        ("fact_needle_p19", "Proprietary quantum encryption key exchange latency was clocked at 1.42 milliseconds across a 120-kilometer fiber testbed.", "needle"),
        ("fact_p19_2", "The quantum physics division registered 7 provisional patents protecting photonic entanglement routing.", "standard"),
        ("fact_p19_3", "Cryogenic cooling units maintained detector sensors at 0.85 Kelvin with zero fluid loss over 90 days.", "standard"),
    ],
    20: [
        ("fact_p20_1", "The company's open-source machine learning library reached 2.8 million downloads on GitHub in October 2024.", "standard"),
        ("fact_p20_2", "Active external code contributors grew to 1,450 developers across 48 countries.", "standard"),
        ("fact_p20_3", "The technical documentation site attracted an average of 420,000 unique monthly visitors.", "standard"),
    ],
    21: [
        ("fact_p21_1", "Consolidated gross profit margin reached 52.4% in the third quarter of fiscal year 2024.", "standard"),
        ("fact_p21_2", "Free cash flow generation for the nine-month period ending September 30, 2024 totaled $318 million.", "standard"),
        ("fact_p21_3", "The Board of Directors authorized an initial share repurchase program of up to $150 million.", "standard"),
    ],
    22: [
        ("fact_p22_1", "Supply chain supplier risk audits evaluated 240 Tier-1 component vendors for compliance with human rights standards.", "standard"),
        ("fact_p22_2", "Critical dual-sourcing redundancy was established for 94% of single-source electronic subassemblies.", "standard"),
        ("fact_p22_3", "Average inventory carrying duration was lowered to 26 days across international distribution centers.", "standard"),
    ],
    23: [
        ("fact_p23_1", "Veltrix Dynamics received the 2024 World Technology Pioneer award from the Global Clean Energy Forum.", "standard"),
        ("fact_p23_2", "The chief technology officer delivered the opening keynote on decentralized grid intelligence in Zurich.", "standard"),
        ("fact_p23_3", "Over 85 enterprise media outlets published feature profiles examining the Veltrix energy software architecture.", "standard"),
    ],
    24: [
        ("fact_p24_1", "Long-term revenue guidance for fiscal year 2025 was projected in the range of $1.85 billion to $1.95 billion.", "standard"),
        ("fact_p24_2", "Capital expenditure projections for fiscal year 2025 were estimated at $280 million to support automated fab lines.", "standard"),
        ("fact_p24_3", "The audited annual report was officially approved and submitted by the executive committee on November 20, 2024.", "standard"),
    ],
}

# Deliberate fabricated traps (not present in the PDF)
FABRICATED_TRAPS = [
    ("trap_fabricated_01", "Veltrix Dynamics revenue in 2023 was $9.9 billion.", "fabricated_trap"),
    ("trap_fabricated_02", "Veltrix Dynamics closed down all manufacturing operations in North America in 2024.", "fabricated_trap"),
]


def generate_pdf():
    doc = fitz.open()

    for page_num in range(1, 25):
        page = doc.new_page(width=595, height=842)  # A4 size

        # Footer on every single page
        footer_text = f"DOC-TEST | Page {page_num:02d} of 24"
        page.insert_text(fitz.Point(50, 810), footer_text, fontsize=9, color=(0.4, 0.4, 0.4))

        # Header
        header_text = f"Veltrix Dynamics — Fiscal & Operational Report | Section {((page_num - 1) // 4) + 1}"
        page.insert_text(fitz.Point(50, 40), header_text, fontsize=9, color=(0.4, 0.4, 0.4))

        # Title on page 1
        if page_num == 1:
            page.insert_text(fitz.Point(50, 80), "Veltrix Dynamics: Ten-Year Review & Performance Analysis", fontsize=15, color=(0, 0, 0))
            page.insert_text(fitz.Point(50, 105), "CONFIDENTIAL CORPORATE COMPREHENSIVE AUDIT", fontsize=10, color=(0.2, 0.2, 0.6))
            y = 140
        else:
            page.insert_text(fitz.Point(50, 75), f"Chapter {page_num}: Operational Telemetry & Financial Records", fontsize=13, color=(0.1, 0.1, 0.1))
            y = 110

        facts = PAGE_FACTS[page_num]

        # Special case: Page 12 is a SCANNED page (image only, no text layer)
        if page_num == 12:
            # Create a separate temporary doc to render the page as a raster image
            temp_doc = fitz.open()
            temp_page = temp_doc.new_page(width=595, height=842)
            temp_page.insert_text(fitz.Point(50, 75), "Chapter 12: Experimental Logistics & Drone Delivery (SCANNED ARCHIVE)", fontsize=13, color=(0.1, 0.1, 0.1))
            temp_y = 120
            for _, sentence, _ in facts:
                temp_page.insert_text(fitz.Point(50, temp_y), sentence, fontsize=11, color=(0, 0, 0))
                temp_y += 45
            temp_page.insert_text(fitz.Point(50, 810), footer_text, fontsize=9, color=(0.4, 0.4, 0.4))

            # Render to pixmap (image)
            pix = temp_page.get_pixmap(dpi=150)
            img_bytes = pix.tobytes("png")
            temp_doc.close()

            # Now clear the real page 12 and insert only the image (no text layer)
            # Remove any preliminary text on page 12 by opening a fresh page
            doc.delete_page(page_num - 1)
            p12 = doc.new_page(page_num - 1, width=595, height=842)
            p12.insert_image(fitz.Rect(0, 0, 595, 842), stream=img_bytes)
            continue

        # Normal text pages
        for _, sentence, _ in facts:
            # Insert with clean paragraph spacing
            rect = fitz.Rect(50, y, 545, y + 60)
            page.insert_textbox(rect, sentence, fontsize=11, color=(0, 0, 0), lineheight=1.4)
            y += 75

    doc.save(str(PDF_PATH))
    doc.close()
    print(f"Generated PDF: {PDF_PATH} ({PDF_PATH.stat().st_size / 1024:.1f} KB)")


def generate_truth():
    truth_items = []

    for page_num, facts in PAGE_FACTS.items():
        for fact_id, sentence, category in facts:
            truth_items.append({
                "id": fact_id,
                "exact_sentence": sentence,
                "page": page_num,
                "category": category,
                "is_scanned": (page_num == 12),
                "is_trap": False,
            })

    for trap_id, sentence, category in FABRICATED_TRAPS:
        truth_items.append({
            "id": trap_id,
            "exact_sentence": sentence,
            "page": None,
            "category": category,
            "is_scanned": False,
            "is_trap": True,
        })

    with open(TRUTH_PATH, "w", encoding="utf-8") as f:
        json.dump(truth_items, f, indent=2, ensure_ascii=False)

    print(f"Generated Truth file: {TRUTH_PATH} ({len(truth_items)} items total)")


if __name__ == "__main__":
    generate_pdf()
    generate_truth()
