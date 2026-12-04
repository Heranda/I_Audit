"""Generates sample Banking SOP & National Bank Directive PDFs for testing."""

from __future__ import annotations

import argparse
from pathlib import Path
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer


def build_sample_cash_sop(out_path: Path) -> None:
    doc = SimpleDocTemplate(
        str(out_path),
        pagesize=A4,
        title="Branch Cash and Vault Operations SOP (v3.2)",
    )
    styles = getSampleStyleSheet()
    story = [
        Paragraph("Branch Cash and Vault Operations SOP (v3.2)", styles["Title"]),
        Spacer(1, 12),
        Paragraph("Section 1.1: Purpose and Scope", styles["Heading2"]),
        Paragraph(
            "This Standard Operating Procedure governs physical cash handling, teller drawer limits, "
            "and vault custody controls across all domestic retail branches.",
            styles["BodyText"],
        ),
        Spacer(1, 10),
        Paragraph("Section 4.2: Teller Cash Holding Limits", styles["Heading2"]),
        Paragraph(
            "Each frontline teller shall maintain a maximum intraday cash drawer balance of ETB 500,000. "
            "Any excess cash above ETB 500,000 must be immediately transferred to the main vault under dual control "
            "and recorded in the Core Banking System (CBS). At end-of-day close, teller drawers must be "
            "emptied to zero and locked inside the main vault; tellers are strictly prohibited from holding cash overnight.",
            styles["BodyText"],
        ),
        PageBreak(),
        Paragraph("Section 5.1: Vault Dual Custody Controls", styles["Heading2"]),
        Paragraph(
            "Access to the branch main vault requires strict dual custody at all times. Key Custodian A "
            "(Branch Manager or Operations Manager) holds the primary mechanical key, while Key Custodian B "
            "(Chief Cashier) holds the combination and secondary key. Neither custodian may leave keys "
            "unattended or share combinations. Every vault opening and closing must be logged in the Vault Register "
            "with dual signatures and timestamps.",
            styles["BodyText"],
        ),
        Spacer(1, 10),
        Paragraph("Section 6.3: Surprise Cash Counts", styles["Heading2"]),
        Paragraph(
            "The Branch Manager must conduct unannounced surprise cash counts of all tellers and vault cash "
            "at least once per calendar month and document discrepancies exceeding ETB 1,000 immediately to Internal Audit.",
            styles["BodyText"],
        ),
    ]
    doc.build(story)


def build_sample_nbe_directive(out_path: Path) -> None:
    doc = SimpleDocTemplate(
        str(out_path),
        pagesize=A4,
        title="National Bank Directive No. AML/CDD-14/2025",
    )
    styles = getSampleStyleSheet()
    story = [
        Paragraph("National Bank Directive No. AML/CDD-14/2025", styles["Title"]),
        Spacer(1, 12),
        Paragraph("Article 4: Customer Due Diligence (CDD) Onboarding", styles["Heading2"]),
        Paragraph(
            "Commercial banks shall not open any new deposit or credit account without verifying the customer's "
            "identity using an original valid government-issued national ID or passport, obtaining proof of address, "
            "and screening against national and UN sanctions lists prior to account activation.",
            styles["BodyText"],
        ),
        PageBreak(),
        Paragraph("Article 9: Large Cash Transaction Reporting", styles["Heading2"]),
        Paragraph(
            "Banks shall report all single or structured cash deposits and withdrawals equal to or exceeding "
            "ETB 300,000 (or equivalent in foreign currency) to the Financial Intelligence Center within 24 hours "
            "and retain supporting source-of-funds declarations for at least 10 years.",
            styles["BodyText"],
        ),
    ]
    doc.build(story)


def create_all_samples(target_dir: Path) -> list[Path]:
    target_dir.mkdir(parents=True, exist_ok=True)
    p1 = target_dir / "Branch_Cash_Operations_SOP_v3.2.pdf"
    p2 = target_dir / "National_Bank_Directive_AML_CDD_14_2025.pdf"
    build_sample_cash_sop(p1)
    build_sample_nbe_directive(p2)
    return [p1, p2]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate sample banking PDFs for testing.")
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=Path(__file__).resolve().parent.parent / "knowledge_base",
        help="Output folder for sample PDFs",
    )
    args = parser.parse_args()
    paths = create_all_samples(args.out_dir)
    for p in paths:
        print(f"Created sample PDF: {p}")
