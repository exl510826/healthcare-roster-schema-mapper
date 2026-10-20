"""Versioned label clues for row detection, independent of mapping eligibility."""

from app.normalization.headers import normalize_header

LABEL_VERSION = "us-healthcare-labels-v2"
# Whole labels only. A sentence containing "NPI" is not an NPI label.
HEALTHCARE_LABELS = frozenset(
    normalize_header(label)
    for group in (
        "NPI|NPI Number|NPI 1|NPI 2|NPI Type 1|NPI Type 2|National Provider Identifier|"
        "Rendering NPI|Billing NPI|Individual NPI|Group NPI|Provider NPI",
        "Medicaid ID|Medicaid Provider ID|Medicaid Number|Medicare ID|Medicare Provider ID|"
        "Medicare Number|PTAN|SSN|Social Security Number|TIN|Tax ID|Tax Identification Number|"
        "EIN|Federal Tax ID|State Provider ID|MMIS ID|MMIS Provider ID|Provider ID|Member ID|"
        "Subscriber ID|Beneficiary ID|MBI|Medicare Beneficiary Identifier|NCPDP ID|CCN",
        "Name|First Name|Middle Name|Last Name|Full Name|Provider Name|Member Name|"
        "Provider First Name|Provider Last Name|DOB|Date of Birth|Birth Date|Age|Gender|Sex|"
        "Prefix|Suffix|Credentials|Degree|Provider Type|Entity Type|Organization Name|"
        "Group Name|Practice Name|Facility Name|Legal Name",
        "Specialty|Provider Specialty|Taxonomy|Taxonomy Code|Language|Provider Language|"
        "Language Spoken|Spoken Language|License|License Number|License State|DEA Number|"
        "CAQH ID|Board Certified|Accepting New Patients",
        "Address|Address Line 1|Address Line 2|Practice Address|Billing Address|"
        "City|State|ZIP|ZIP Code|Postal Code|County|Country|Phone|Phone Number|Fax|"
        "Email|Email Address|Practice Phone|Billing Phone|Practice Fax|Billing Fax|"
        "Practice City|Practice State|Practice ZIP|Billing City|Billing State|Billing ZIP",
        "Effective Date|Termination Date|Start Date|End Date|Enrollment Date|Status|Active|"
        "Action|Change Type|Office Hours|Facility Hours Open|Facility Hours Close",
        "Medicaid Enrollment Identifier|State Medicaid Enrollment Identifier|"
        "Service Location Street Address|Street Address|Provider Phone|"
        "Postal ZIP Code|Taxonomy Classification Code|Effective Calendar Date|"
        "Termination or End Date|Electronic Mail Contact Address",
    )
    for label in group.split("|")
)
