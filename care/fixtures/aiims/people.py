"""Demo staff: one sign-in per clinical workspace, plus supporting staff.

All names are invented. Designations follow AIIMS faculty and nursing cadres.
Phone numbers use the Ofcom drama range, as CARE's stock fixture does, so no
real subscriber is contacted. Every persona signs in with ``DEMO_PASSWORD``.
"""

from typing import NamedTuple

DEMO_PASSWORD = "Aiims@2026"


class Persona(NamedTuple):
    username: str
    name: str
    gender: str
    role: str  # CARE role: Doctor | Nurse | Staff | Pharmacist | Facility Admin | Administrator
    designation: str
    facility: str
    department: str
    workspace: str | None
    story: str


PERSONAS = (
    Persona(
        "aiims-admin",
        "Dr Meenakshi Rao",
        "female",
        "Facility Admin",
        "Medical Superintendent (demo)",
        "main",
        "Hospital Administration",
        None,
        "Sets up departments, locations, forms and workspaces; reviews bed occupancy across centres.",
    ),
    Persona(
        "aiims-casualty",
        "Dr Arjun Mehta",
        "male",
        "Doctor",
        "Senior Resident, Emergency Medicine",
        "main",
        "Emergency Medicine",
        "emergency-triage",
        "Triages a crowded winter casualty: COPD exacerbations, a krait bite and a chest pain that goes to the cath lab.",
    ),
    Persona(
        "aiims-casualty-nurse",
        "Rekha Yadav",
        "female",
        "Nurse",
        "Nursing Officer, Main Casualty",
        "main",
        "Emergency Medicine",
        "emergency-triage",
        "Applies the AIIMS Triage Protocol at the desk and moves patients to red, yellow or green zones.",
    ),
    Persona(
        "aiims-medicine",
        "Dr Kavita Sharma",
        "female",
        "Doctor",
        "Professor, Medicine Unit II",
        "main",
        "Medicine",
        "opd-consultation",
        "Runs the Tuesday Medicine Unit II OPD and the D-2 ward round.",
    ),
    Persona(
        "aiims-medicine-jr",
        "Dr Rohan Gupta",
        "male",
        "Doctor",
        "Junior Resident, Medicine",
        "main",
        "Medicine",
        "ward-round",
        "Writes the daily SOAP notes on D-2 and C-2 and chases pending investigations.",
    ),
    Persona(
        "aiims-icu",
        "Dr Farhan Qureshi",
        "male",
        "Doctor",
        "Associate Professor, Anaesthesiology & Critical Care",
        "main",
        "Anaesthesiology, Pain Medicine & Critical Care",
        "icu-flowsheet",
        "Rounds on the MICU and SICU with ventilator, ABG and fluid charts.",
    ),
    Persona(
        "aiims-cardiology",
        "Dr Sanjay Iyer",
        "male",
        "Doctor",
        "Additional Professor, Cardiology",
        "main",
        "Cardiology",
        "ccu-cardiology",
        "Takes a STEMI from casualty to Cath Lab 3 and follows the patient in the CCU.",
    ),
    Persona(
        "aiims-oncology",
        "Dr Nandini Bose",
        "female",
        "Doctor",
        "Assistant Professor, Medical Oncology (IRCH)",
        "main",
        "Medical Oncology",
        "oncology-daycare",
        "Clears patients for chemotherapy in IRCH day care after checking counts.",
    ),
    Persona(
        "aiims-obgyn",
        "Dr Priya Malhotra",
        "female",
        "Doctor",
        "Senior Resident, Obstetrics & Gynaecology",
        "main",
        "Obstetrics & Gynaecology",
        "labour-room",
        "Manages the MCB labour room, including a pre-eclampsia referral from Ballabgarh.",
    ),
    Persona(
        "aiims-neonatology",
        "Dr Vikram Chauhan",
        "male",
        "Doctor",
        "Assistant Professor, Neonatology",
        "main",
        "Division of Neonatology",
        "nicu-paediatrics",
        "Rounds on preterm babies in the MCB NICU.",
    ),
    Persona(
        "aiims-eye",
        "Dr Ananya Reddy",
        "female",
        "Doctor",
        "Senior Resident, R.P. Centre",
        "main",
        "Ophthalmology",
        "eye-opd",
        "Sees cataract, glaucoma and diabetic retinopathy patients and lists them for surgery.",
    ),
    Persona(
        "aiims-nephrology",
        "Dr Harpreet Kaur",
        "female",
        "Doctor",
        "Assistant Professor, Nephrology",
        "main",
        "Nephrology",
        "dialysis",
        "Supervises haemodialysis sessions in AB-4.",
    ),
    Persona(
        "aiims-ward-nurse",
        "Sunita Negi",
        "female",
        "Nurse",
        "Senior Nursing Officer, D-2 Medicine",
        "main",
        "Nursing Services",
        "nursing-station",
        "Charts vitals, gives medicines and hands over the D-2 ward.",
    ),
    Persona(
        "aiims-pharmacist",
        "Manoj Tiwari",
        "male",
        "Pharmacist",
        "Pharmacist, Central Medical Stores",
        "main",
        "Hospital Pharmacy",
        None,
        "Receives supplier deliveries, issues ward indents and dispenses at the AMRIT counter.",
    ),
    Persona(
        "aiims-lab",
        "Pooja Saini",
        "female",
        "Staff",
        "Medical Laboratory Technologist, SmartLab",
        "main",
        "Laboratory Medicine",
        None,
        "Collects and receives samples and verifies results in SmartLab.",
    ),
    Persona(
        "aiims-registration",
        "Deepak Kumar",
        "male",
        "Staff",
        "Registration Clerk, New RAK OPD",
        "main",
        "Registration & UHID Counters",
        None,
        "Registers new UHIDs with ABHA Scan & Share and books OPD tokens.",
    ),
    Persona(
        "aiims-trauma",
        "Dr Aditya Rathore",
        "male",
        "Doctor",
        "Senior Resident, Emergency Medicine (JPNATC)",
        "trauma",
        "Emergency Medicine (Trauma)",
        "trauma-resus",
        "Runs the primary survey on a two-wheeler crash in the trauma resuscitation bay.",
    ),
    Persona(
        "nci-oncology",
        "Dr Shalini Verma",
        "female",
        "Doctor",
        "Assistant Professor, Medical Oncology (NCI Jhajjar)",
        "nci",
        "Medical Oncology (NCI)",
        "oncology-daycare",
        "Gives chemoradiation to cervical and head-and-neck cancer patients at Jhajjar.",
    ),
    Persona(
        "ballabgarh-mo",
        "Dr Rakesh Dahiya",
        "male",
        "Doctor",
        "Medical Officer, CRHSP Ballabgarh",
        "ballabgarh",
        "Community Medicine",
        "opd-consultation",
        "Refers a high-risk pregnancy and a suspected TB case up to AIIMS New Delhi.",
    ),
)

# Additional faculty and residents without sign-in, for care teams and OPD schedules.
FACULTY = {
    "Medicine": (
        "Dr Alok Srivastava (Professor, Unit I)",
        "Dr Kavita Sharma (Professor, Unit II)",
        "Dr Sameer Khan (Additional Professor, Unit III)",
    ),
    "Surgical Disciplines": (
        "Dr Rajiv Bansal (Unit I)",
        "Dr Neha Arora (Unit II)",
        "Dr Imran Siddiqui (Unit III)",
    ),
    "Cardiology": ("Dr Sanjay Iyer", "Dr Lata Menon"),
    "Neurology": ("Dr Gaurav Saxena", "Dr Ritu Kapoor"),
    "Endocrinology, Metabolism & Diabetes": ("Dr Smita Joshi",),
    "Geriatric Medicine": ("Dr Prakash Pandey",),
    "Ophthalmology": ("Dr Ananya Reddy", "Dr Suresh Nair"),
    "Obstetrics & Gynaecology": ("Dr Priya Malhotra", "Dr Geeta Rawat"),
    "Medical Oncology": ("Dr Nandini Bose", "Dr Kunal Desai"),
}
