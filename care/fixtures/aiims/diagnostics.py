"""Laboratory, imaging and procedure catalogue with AIIMS-style charges.

Pricing rule (verified): since May 2022 AIIMS New Delhi does not charge
patients for any investigation costing up to Rs 300. ``list_price`` is a
reference rate (CGHS 13 Oct 2025, Tier X NABH, marked ``CGHS``; AIIMS's own
published rate, marked ``AIIMS``; or illustrative, ``i``). ``patient_charge``
applies the waiver. Replace both with AIIMS's internal rate card if shared.

LOINC codes were checked against loinc.org. ``reuse`` names a lab test already
defined in ``care.fixtures.constants.LAB_TESTS`` (specimen, analytes and ranges),
so the seed reuses its definition and only changes title and price.
"""

from typing import NamedTuple

WAIVER_LIMIT = 300


class LabTest(NamedTuple):
    title: str
    service: str
    specimen: str
    container: str
    loinc: str
    analytes: str
    tat: str
    list_price: float
    price_source: str
    reuse: str = ""

    @property
    def patient_charge(self):
        return 0 if self.list_price <= WAIVER_LIMIT else self.list_price


class Procedure(NamedTuple):
    title: str
    classification: str  # imaging | surgical_procedure | counselling
    service: str
    location: str
    list_price: float
    price_source: str
    note: str = ""

    @property
    def patient_charge(self):
        if self.classification == "imaging" and self.list_price <= WAIVER_LIMIT:
            return 0
        return self.list_price


LAV, SST, CIT, FLU, STER = (
    "Lavender (EDTA)",
    "Yellow (SST)",
    "Light blue (3.2% citrate)",
    "Grey (fluoride)",
    "Sterile container",
)

LAB_TESTS = (
    # Haematology and coagulation
    LabTest(
        "Complete Blood Count (CBC)",
        "SmartLab",
        "Whole blood",
        LAV,
        "58410-2",
        "Hb, PCV, indices, TLC, DLC, platelets",
        "1-2 h",
        300,
        "CGHS",
        "Complete Blood Count (CBC) Panel",
    ),
    LabTest(
        "ESR (Westergren)",
        "SmartLab",
        "Whole blood",
        "Black (3.8% citrate)",
        "4537-7",
        "ESR",
        "1-2 h",
        50,
        "i",
        "Erythrocyte sedimentation rate",
    ),
    LabTest(
        "Peripheral smear for malaria parasite",
        "SmartLab",
        "Whole blood",
        LAV,
        "",
        "Smear",
        "1-2 h",
        50,
        "i",
    ),
    LabTest(
        "Blood group and Rh(D)",
        "Main Blood Centre",
        "Whole blood",
        LAV,
        "",
        "ABO, Rh(D)",
        "1 h",
        100,
        "i",
    ),
    LabTest(
        "PT / INR",
        "SmartLab",
        "Citrated plasma",
        CIT,
        "5902-2",
        "PT, INR",
        "1-2 h",
        250,
        "i",
        "Prothrombin time and INR",
    ),
    LabTest(
        "aPTT", "SmartLab", "Citrated plasma", CIT, "14979-9", "aPTT", "1-2 h", 300, "i"
    ),
    # Biochemistry
    LabTest(
        "Fasting plasma glucose",
        "SmartLab",
        "Plasma",
        FLU,
        "1558-6",
        "Glucose",
        "1-2 h",
        50,
        "i",
        "Fasting Blood Glucose",
    ),
    LabTest(
        "HbA1c",
        "SmartLab",
        "Whole blood",
        LAV,
        "4548-4",
        "HbA1c (HPLC)",
        "Same day",
        300,
        "CGHS",
        "Hemoglobin A1c",
    ),
    LabTest(
        "Liver function test (LFT)",
        "SmartLab",
        "Serum",
        SST,
        "24325-3",
        "Bilirubin, ALT, AST, ALP, albumin",
        "2-4 h",
        500,
        "CGHS",
        "Liver function panel",
    ),
    LabTest(
        "Kidney function test (KFT)",
        "SmartLab",
        "Serum",
        SST,
        "24362-6",
        "Urea, creatinine, Na, K",
        "2-4 h",
        300,
        "CGHS",
        "Basic metabolic panel",
    ),
    LabTest(
        "Lipid profile",
        "SmartLab",
        "Serum",
        SST,
        "57698-3",
        "TC, TG, HDL, LDL",
        "Same day",
        490,
        "CGHS",
        "Lipid Panel",
    ),
    LabTest(
        "C-reactive protein",
        "SmartLab",
        "Serum",
        SST,
        "1988-5",
        "CRP",
        "2 h",
        300,
        "i",
        "C-reactive protein",
    ),
    LabTest(
        "Procalcitonin",
        "24x7 Emergency Lab",
        "Serum",
        SST,
        "33959-8",
        "PCT",
        "2-4 h",
        1200,
        "i",
    ),
    LabTest(
        "TSH",
        "SmartLab",
        "Serum",
        SST,
        "3016-3",
        "TSH",
        "Same day",
        200,
        "CGHS",
        "Thyroid stimulating hormone",
    ),
    LabTest(
        "hs-Troponin I",
        "24x7 Emergency Lab",
        "Serum",
        SST,
        "89579-7",
        "hs-TnI",
        "1 h",
        1000,
        "i",
        "Troponin I, high sensitivity",
    ),
    LabTest(
        "NT-proBNP",
        "24x7 Emergency Lab",
        "Serum",
        SST,
        "33762-6",
        "NT-proBNP",
        "2 h",
        2000,
        "i",
    ),
    LabTest(
        "Arterial blood gas with lactate",
        "24x7 Emergency Lab",
        "Arterial blood",
        "Heparinised syringe on ice",
        "24336-0",
        "pH, pCO2, pO2, HCO3, lactate",
        "15 min",
        560,
        "CGHS",
    ),
    LabTest(
        "Urine routine and microscopy",
        "SmartLab",
        "Urine",
        STER,
        "24356-8",
        "Dipstick and microscopy",
        "1-2 h",
        50,
        "i",
        "Urinalysis",
    ),
    LabTest(
        "CSF analysis",
        "24x7 Emergency Lab",
        "CSF",
        "3 sterile tubes",
        "2342-4",
        "Cells, glucose, protein, Gram stain, ADA",
        "2 h",
        500,
        "i",
    ),
    # Infection serology and microbiology
    LabTest(
        "Dengue NS1 antigen",
        "Microbiology Lab",
        "Serum",
        SST,
        "75377-2",
        "NS1",
        "Same day",
        400,
        "CGHS",
        "Dengue NS1 antigen",
    ),
    LabTest(
        "Dengue IgM (MAC-ELISA)",
        "Microbiology Lab",
        "Serum",
        SST,
        "29663-2",
        "IgM",
        "24 h",
        500,
        "i",
    ),
    LabTest(
        "Malaria antigen (Pf/Pan)",
        "SmartLab",
        "Whole blood",
        LAV,
        "",
        "HRP2, pLDH",
        "30 min",
        150,
        "i",
    ),
    LabTest(
        "Scrub typhus IgM ELISA",
        "Microbiology Lab",
        "Serum",
        SST,
        "",
        "IgM",
        "24-48 h",
        600,
        "i",
    ),
    LabTest(
        "Widal",
        "Microbiology Lab",
        "Serum",
        SST,
        "",
        "O and H titres",
        "Same day",
        150,
        "i",
    ),
    LabTest(
        "HIV-1/2 (4th generation)",
        "Microbiology Lab",
        "Serum",
        SST,
        "56888-1",
        "Ag/Ab",
        "Same day",
        200,
        "i",
    ),
    LabTest(
        "HBsAg",
        "Microbiology Lab",
        "Serum",
        SST,
        "5196-1",
        "HBsAg",
        "Same day",
        200,
        "i",
    ),
    LabTest(
        "Anti-HCV",
        "Microbiology Lab",
        "Serum",
        SST,
        "13955-0",
        "Anti-HCV",
        "Same day",
        300,
        "i",
    ),
    LabTest(
        "Blood culture and sensitivity",
        "Microbiology Lab",
        "Blood",
        "Aerobic bottle x 2 sets",
        "",
        "Culture, ID, AST",
        "48-96 h",
        800,
        "i",
    ),
    LabTest(
        "Urine culture and sensitivity",
        "Microbiology Lab",
        "Urine",
        STER,
        "630-4",
        "Culture, AST",
        "48-72 h",
        400,
        "i",
    ),
    LabTest(
        "Xpert MTB/RIF (CBNAAT)",
        "Microbiology Lab",
        "Sputum",
        "Falcon tube",
        "",
        "MTB, rifampicin resistance",
        "Same day",
        0,
        "NTEP",
    ),
)

LAB_NOTE = "CBNAAT is free under the National TB Elimination Programme."

PROCEDURES = (
    Procedure("X-ray chest PA", "imaging", "Radio Diagnosis", "X-Ray Room 1", 300, "i"),
    Procedure(
        "USG whole abdomen and pelvis",
        "imaging",
        "Radio Diagnosis",
        "Ultrasound Room 1",
        800,
        "CGHS",
    ),
    Procedure(
        "CECT whole abdomen", "imaging", "Radio Diagnosis", "CT Scanner 1", 5175, "CGHS"
    ),
    Procedure(
        "CT head with contrast",
        "imaging",
        "Radio Diagnosis",
        "CT Scanner 1",
        2200,
        "CGHS",
    ),
    Procedure(
        "MRI brain (plain)",
        "imaging",
        "Radio Diagnosis",
        "MRI 1.5T",
        3000,
        "AIIMS",
        "Contrast adds Rs 2,000 for adults (AIIMS NMR charges)",
    ),
    Procedure(
        "CT coronary angiography with calcium score",
        "imaging",
        "Cardiovascular Radiology & Endovascular Interventions",
        "Cath Lab 5",
        9200,
        "CGHS",
    ),
    Procedure(
        "PET/CT whole body", "imaging", "Nuclear Medicine", "PET/CT 1", 12000, "i"
    ),
    Procedure("ECG (12-lead)", "imaging", "Cardiology", "Echo Lab", 175, "CGHS"),
    Procedure("2D echocardiography", "imaging", "Cardiology", "Echo Lab", 1475, "CGHS"),
    Procedure(
        "Treadmill test (TMT)", "imaging", "Cardiology", "Echo Lab", 1120, "CGHS"
    ),
    Procedure(
        "Holter monitoring (24 h)", "imaging", "Cardiology", "Echo Lab", 300, "AIIMS"
    ),
    Procedure(
        "Coronary angiography",
        "surgical_procedure",
        "Cardiology",
        "Cath Lab 2",
        13400,
        "CGHS",
    ),
    Procedure(
        "PTCA with stent",
        "surgical_procedure",
        "Cardiology",
        "Cath Lab 3",
        92000,
        "CGHS",
        "Stent charged separately at the NPPA ceiling",
    ),
    Procedure(
        "Haemodialysis session",
        "surgical_procedure",
        "Nephrology",
        "AB-4 Haemodialysis Unit",
        2500,
        "CGHS",
        "Includes dialyser",
    ),
    Procedure(
        "Phacoemulsification with foldable IOL",
        "surgical_procedure",
        "Ophthalmology",
        "Eye OT 1",
        17000,
        "i",
    ),
    Procedure(
        "Upper GI endoscopy with biopsy",
        "surgical_procedure",
        "Gastroenterology & Human Nutrition",
        "Endoscopy Suite",
        4000,
        "CGHS",
    ),
    Procedure(
        "Colonoscopy with biopsy",
        "surgical_procedure",
        "Gastroenterology & Human Nutrition",
        "Endoscopy Suite",
        6000,
        "CGHS",
    ),
    Procedure(
        "Video bronchoscopy with BAL",
        "surgical_procedure",
        "Pulmonary, Critical Care & Sleep Medicine",
        "Bronchoscopy Suite",
        11000,
        "CGHS",
    ),
    Procedure(
        "Lower segment caesarean section",
        "surgical_procedure",
        "Obstetrics & Gynaecology",
        "Obstetric OT",
        53000,
        "i",
        "Free under JSSK in public hospitals",
    ),
    Procedure(
        "Normal vaginal delivery",
        "surgical_procedure",
        "Obstetrics & Gynaecology",
        "Labour Room",
        35000,
        "i",
        "Free under JSSK in public hospitals",
    ),
)

# Non-clinical charges (verified unless marked).
WARD_CHARGES = (
    ("OPD registration (new UHID)", 10, "likely"),
    ("Private ward, Category A (per day)", 6000, "verified, from 1 Jun 2022"),
    ("Private ward, Category B (per day)", 3000, "verified, from 1 Jun 2022"),
    ("Private ward diet (per day)", 300, "verified"),
    ("General ward bed (per day)", 0, "likely"),
)

# Healthcare services: what each worklist covers and where it runs.
SERVICES = (
    (
        "SmartLab",
        "lab",
        "Laboratory Medicine",
        ("SmartLab", "SmartLab Sample Collection"),
        "Fully automated OPD and ward laboratory in the New RAK OPD Block.",
    ),
    (
        "24x7 Emergency Lab",
        "lab",
        "Laboratory Medicine",
        ("24x7 Emergency Lab",),
        "Emergency and ICU samples round the clock.",
    ),
    (
        "Microbiology Lab",
        "lab",
        "Microbiology",
        ("Microbiology Lab",),
        "Cultures, serology and CBNAAT.",
    ),
    (
        "Main Blood Centre",
        "lab",
        "Transfusion Medicine",
        ("Main Blood Centre",),
        "Grouping, cross-match and component issue.",
    ),
    (
        "Radio Diagnosis",
        "scheduling",
        "Radio Diagnosis",
        (
            "X-Ray Room 1",
            "X-Ray Room 2",
            "Ultrasound Room 1",
            "CT Scanner 1",
            "MRI 1.5T",
        ),
        "Imaging bookings and reporting.",
    ),
    (
        "Cardiac Investigations",
        "scheduling",
        "Cardiology",
        ("Echo Lab", "Cath Lab 1", "Cath Lab 2", "Cath Lab 3", "Cath Lab 4"),
        "ECG, echo, TMT, Holter and cath lab lists.",
    ),
    (
        "Nuclear Medicine",
        "scheduling",
        "Nuclear Medicine",
        ("PET/CT 1", "PET/CT 2", "SPECT/CT 1"),
        "PET/CT and SPECT/CT bookings.",
    ),
    (
        "Central Medical Stores",
        "store",
        "Hospital Pharmacy",
        ("Central Medical Stores",),
        "Supplier receipts and ward indents.",
    ),
    (
        "AMRIT Pharmacy",
        "pharmacy",
        "Hospital Pharmacy",
        ("AMRIT Pharmacy (24x7)", "OPD Pharmacy"),
        "Outpatient dispensing.",
    ),
    (
        "Casualty Pharmacy",
        "pharmacy",
        "Hospital Pharmacy",
        ("Casualty Pharmacy",),
        "Emergency dispensing.",
    ),
)
