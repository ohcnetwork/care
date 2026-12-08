"""Departments (facility organizations) per facility.

Names follow the aiims.edu departments page (updated 29 Jan 2026) and the
centre pages. Centres are parent organizations so a role granted at the centre
reaches every department under it, which mirrors how centre chiefs work.
Units and specialty clinics are teams under their department.
"""

from typing import NamedTuple


class Dept(NamedTuple):
    name: str
    description: str
    children: tuple = ()
    org_type: str = "dept"  # dept | team
    source: str = "verified"


def team(name, description, source="verified"):
    return Dept(name, description, org_type="team", source=source)


def units(dept, count, days):
    return tuple(
        team(
            f"{dept} Unit {index}",
            f"{dept} unit {index}: OPD on {days[index - 1]}, admits to its own ward beds.",
        )
        for index in range(1, count + 1)
    )


MEDICINE_OPD_DAYS = ("Monday & Thursday", "Tuesday & Friday", "Wednesday & Saturday")
SURGERY_OPD_DAYS = (
    "Monday & Thursday",
    "Tuesday & Friday",
    "Wednesday & Saturday",
)

MAIN = (
    Dept(
        "Hospital Administration",
        "Medical Superintendent's office: admissions, bed management through the "
        "Centralised Control Room, registration and medical records.",
        (
            team(
                "Registration & UHID Counters",
                "New and follow-up registration, ABHA Scan & Share.",
            ),
            team(
                "Centralised Control Room",
                "Real-time bed and ICU availability across centres.",
            ),
            team(
                "Medical Records", "Case files, discharge summaries and certificates."
            ),
            team(
                "Billing & Accounts",
                "Private ward deposits, procedure charges and refunds.",
            ),
        ),
    ),
    Dept("Nursing Services", "Chief Nursing Officer, ward and ICU nursing officers."),
    Dept(
        "Hospital Pharmacy",
        "Central Medical Stores, ward indents and the 24x7 AMRIT pharmacy counters.",
        source="likely",
    ),
    Dept("Dietetics", "Therapeutic diets and ward kitchens."),
    Dept(
        "Medicine",
        "General medicine OPD in the New RAK OPD Block and the C-2 and D-2 wards.",
        (
            *units("Medicine", 3, MEDICINE_OPD_DAYS),
            team("Infectious Disease Clinic", "ID and travel health clinic."),
            team("Sleep Clinic", "Sleep disorders clinic."),
        ),
    ),
    Dept(
        "Surgical Disciplines",
        "General surgery OPD, afternoon clinics in the Surgical Block and the C-7 and D-7 wards.",
        (
            *units("Surgery", 3, SURGERY_OPD_DAYS),
            team("Breast Clinic", "Breast surgery clinic."),
            team(
                "Endocrine Surgery Clinic", "Thyroid, parathyroid and adrenal surgery."
            ),
        ),
    ),
    Dept(
        "Emergency Medicine",
        "Main Casualty on the AB-wing ground floor, run on the AIIMS Triage Protocol "
        "(red, yellow and green zones).",
    ),
    Dept(
        "Anaesthesiology, Pain Medicine & Critical Care",
        "Main OT complexes, pre-anaesthetic clinic, pain clinic and the AB-8 ICU.",
    ),
    Dept(
        "Obstetrics & Gynaecology",
        "Mother & Child Block labour room, maternity wards and gynaecology.",
        (
            team(
                "High-Risk Pregnancy Clinic",
                "Antenatal clinic for high-risk pregnancies.",
            ),
            team("Gynae-Oncology Clinic", "Gynaecological cancer clinic."),
        ),
    ),
    Dept(
        "Pediatrics",
        "Paediatric wards, PICU and NICU in the Mother & Child Block.",
        (
            team("Division of Neonatology", "NICU and newborn follow-up."),
            team("Division of Genetics", "Genetics and birth defects clinic."),
        ),
    ),
    Dept(
        "Paediatric Surgery",
        "Ward 6B and the paediatric surgery OT in the Mother & Child Block.",
    ),
    Dept("Orthopaedics", "AB-1 ward, fracture and joint replacement lists."),
    Dept(
        "Otorhinolaryngology",
        "ENT OPD, D-4 ward, vertigo, voice and cochlear implant clinics.",
    ),
    Dept("Dermatology & Venereology", "Skin and STI clinics and the D-1 ward."),
    Dept("Psychiatry", "Psychiatry OPD and the C-1 ward."),
    Dept(
        "Endocrinology, Metabolism & Diabetes",
        "Diabetes, thyroid and paediatric endocrine clinics; AB-6 ward.",
    ),
    Dept(
        "Gastroenterology & Human Nutrition",
        "Liver, pancreas and IBD clinics, endoscopy suite and AB-2 ward.",
    ),
    Dept(
        "Gastrointestinal Surgery & Liver Transplantation",
        "HPB and liver transplant surgery.",
    ),
    Dept("Nephrology", "AB-4 ward and the haemodialysis unit."),
    Dept("Urology", "C-4 ward, stone and uro-oncology lists."),
    Dept("Rheumatology", "Rheumatology OPD and biologics day care."),
    Dept("Haematology", "Haematology OPD and day care in AB-2."),
    Dept(
        "Pulmonary, Critical Care & Sleep Medicine",
        "Chest clinic, bronchoscopy and respiratory ICU.",
    ),
    Dept(
        "Geriatric Medicine",
        "National Centre for Ageing: geriatric wards, MICU and the memory clinic.",
        (team("Memory Clinic", "Cognitive assessment clinic, Wednesdays."),),
    ),
    Dept(
        "Physical Medicine & Rehabilitation", "PMR OPD, physiotherapy and prosthetics."
    ),
    Dept(
        "Cardiothoracic Sciences Centre",
        "Cardio-Neuro Centre: cardiac wards, CCU, CTVS ICUs and five cath labs.",
        (
            Dept(
                "Cardiology",
                "Cardiology OPD, CCU, cath labs and the Thursday heart failure clinic.",
                (team("Heart Failure Clinic", "Thursday afternoon clinic."),),
            ),
            Dept("Cardiothoracic & Vascular Surgery", "CTVS wards, ICU-A and ICU-B."),
            Dept("Cardiac Anaesthesia & Critical Care", "Cardiac OTs and CTVS ICUs."),
            Dept(
                "Cardiovascular Radiology & Endovascular Interventions",
                "Cardiac CT and MRI, peripheral interventions.",
            ),
        ),
    ),
    Dept(
        "Neurosciences Centre",
        "Cardio-Neuro Centre: neurology and neurosurgery wards and neuro ICUs.",
        (
            Dept(
                "Neurology",
                "NS-4 and NS-5 wards, stroke, epilepsy and movement disorder clinics.",
                (team("Stroke Clinic", "Acute stroke pathway and follow-up."),),
            ),
            Dept("Neurosurgery", "NS-2 and NS-3 wards and neurosurgery OTs."),
            Dept("Neuroanaesthesiology & Neurocritical Care", "NSICU-A, B and C."),
            Dept(
                "Neuroimaging & Interventional Neuroradiology",
                "Two DSA labs, 1.5T MRI and 128-slice CT.",
            ),
        ),
    ),
    Dept(
        "Dr. R.P. Centre for Ophthalmic Sciences",
        "National apex eye centre with a 24x7 Eye Casualty and eye bank.",
        (
            Dept(
                "Ophthalmology",
                "Eye OPD and wards.",
                (
                    team("Cornea Clinic", "Cornea and ocular surface."),
                    team("Glaucoma Clinic", "Glaucoma diagnosis and follow-up."),
                    team(
                        "Retina Clinic",
                        "Medical retina, diabetic retinopathy, vitreoretinal surgery.",
                    ),
                    team(
                        "Squint, Paediatric & ROP Clinic",
                        "Strabismus, paediatric eye and ROP screening.",
                    ),
                    team(
                        "Oculoplasty & Ocular Oncology Clinic",
                        "Lids, orbit and eye tumours.",
                    ),
                    team(
                        "Neuro-ophthalmology Clinic", "Optic nerve and visual pathway."
                    ),
                ),
            ),
            Dept("Eye Casualty", "24x7 ophthalmic emergency."),
        ),
    ),
    Dept(
        "Dr. B.R.A. Institute Rotary Cancer Hospital",
        "IRCH: radiation, medical and surgical oncology on the main campus.",
        (
            Dept("Medical Oncology", "Chemotherapy day care and oncology wards."),
            Dept(
                "Radiation Oncology", "LINAC, brachytherapy and radiotherapy planning."
            ),
            Dept("Surgical Oncology", "48-bed surgical oncology ward and 4 OTs."),
            Dept("Onco-Anaesthesia & Palliative Medicine", "Pain and palliative care."),
        ),
    ),
    Dept(
        "Centre for Dental Education & Research",
        "CDER: dental OPD, oral surgery and the CBCT facility.",
        (
            team(
                "Oral & Maxillofacial Surgery",
                "Oral surgery and facial trauma.",
                "likely",
            ),
            team("Orthodontics", "Orthodontics.", "likely"),
            team("Prosthodontics", "Prosthodontics.", "likely"),
            team(
                "Conservative Dentistry & Endodontics",
                "Restorative and root canal treatment.",
                "likely",
            ),
            team("Periodontics", "Gum disease.", "likely"),
            team("Pedodontics", "Children's dentistry.", "likely"),
        ),
    ),
    Dept(
        "Laboratory Medicine",
        "SmartLab in the New RAK OPD Block and the 24x7 emergency lab.",
    ),
    Dept("Pathology", "Histopathology and cytology."),
    Dept("Microbiology", "Culture, serology and molecular diagnostics."),
    Dept("Radio Diagnosis", "X-ray, ultrasound, CT and MRI for the main hospital."),
    Dept("Nuclear Medicine", "PET/CT, SPECT/CT, gamma cameras and the cyclotron."),
    Dept("Transfusion Medicine", "Main Hospital Blood Centre with apheresis."),
)

TRAUMA = (
    Dept(
        "Trauma Administration",
        "Registration, bed management and medical records at JPNATC.",
        source="likely",
    ),
    Dept(
        "Trauma Nursing",
        "Nursing officers for the trauma ED, ICUs and wards.",
        source="likely",
    ),
    Dept(
        "Emergency Medicine (Trauma)",
        "Trauma emergency on the AIIMS Triage Protocol; separate green-zone ED.",
    ),
    Dept(
        "Trauma Surgery & Critical Care",
        "Polytrauma surgery and trauma ICUs.",
        source="likely",
    ),
    Dept("Neurosurgery (Trauma)", "Head and spine injury.", source="likely"),
    Dept(
        "Orthopaedics (Trauma)", "Fracture fixation and limb salvage.", source="likely"
    ),
    Dept(
        "Anaesthesiology (Trauma)",
        "Trauma OTs, including 5 modular OTs added in 2024.",
        source="likely",
    ),
    Dept(
        "Burns & Plastic Surgery",
        "Burns & Plastic Surgery Block: Burns Emergency, burns ICU and wards.",
    ),
    Dept(
        "Radiology (Trauma)", "128-slice dual-energy CT, 64-slice CT, 3T MRI and DSA."
    ),
    Dept("Laboratory (Trauma)", "Trauma emergency laboratory.", source="likely"),
    Dept(
        "Blood Centre (Trauma)", "Blood storage for the trauma centre.", source="likely"
    ),
    Dept(
        "Pharmacy (Trauma)", "Trauma centre pharmacy and ward indents.", source="likely"
    ),
)

NCI = (
    Dept(
        "NCI Administration",
        "Registration, admissions and medical records.",
        source="likely",
    ),
    Dept(
        "NCI Nursing", "Nursing officers for wards, day care and ICU.", source="likely"
    ),
    Dept("Medical Oncology (NCI)", "Day-care chemotherapy and oncology wards."),
    Dept("Radiation Oncology (NCI)", "Radiotherapy planning and delivery."),
    Dept("Surgical Oncology (NCI)", "Cancer surgery."),
    Dept("Onco-Anaesthesia & Palliative Medicine (NCI)", "Pain and palliative care."),
    Dept(
        "Preventive Oncology", "Screening clinics for oral, breast and cervical cancer."
    ),
    Dept("Onco-Radiology", "Cancer imaging."),
    Dept("Nuclear Medicine (NCI)", "PET/CT and SPECT/CT."),
    Dept("Medical Physics", "Radiotherapy physics and dosimetry."),
    Dept(
        "Pathology & Laboratory (NCI)",
        "Histopathology, haematology and biochemistry.",
        source="likely",
    ),
    Dept("Blood Centre (NCI)", "NCI's own blood centre."),
    Dept("Emergency Medicine (NCI)", "Oncology emergency."),
    Dept("Pharmacy (NCI)", "Chemotherapy pharmacy and dispensing.", source="likely"),
)

BALLABGARH = (
    Dept(
        "Hospital Administration (Ballabgarh)",
        "Registration and records.",
        source="likely",
    ),
    Dept(
        "Community Medicine",
        "Family medicine OPD, chronic disease follow-up and outreach.",
    ),
    Dept("Obstetrics (Ballabgarh)", "24-hour obstetric care and labour room."),
    Dept(
        "Paediatrics & Neonatal Unit (Ballabgarh)", "Children's OPD and neonatal unit."
    ),
    Dept("Emergency (Ballabgarh)", "24-hour emergency."),
    Dept(
        "Laboratory (Ballabgarh)",
        "Routine haematology and biochemistry.",
        source="likely",
    ),
    Dept("Pharmacy (Ballabgarh)", "Dispensing and stores.", source="likely"),
    team("PHC Dayalpur", "Primary health centre with 6 beds, refers to Ballabgarh."),
    team("PHC Chhainsa", "Primary health centre with 6 beds, refers to Ballabgarh."),
)

DEPARTMENTS = {
    "main": MAIN,
    "trauma": TRAUMA,
    "nci": NCI,
    "ballabgarh": BALLABGARH,
}


def walk(departments, parent=None, depth=0):
    """Yield (dept, parent_name, depth) in creation order."""
    for dept in departments:
        yield dept, parent, depth
        yield from walk(dept.children, dept.name, depth + 1)
