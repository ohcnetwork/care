"""Location trees per facility: building > wing or floor > ward, unit or room > bed.

Ward names in the Main Hospital (AB, C and D wings) come from the AIIMS
Residents' Manual; it is an older edition, so ward-to-department allocation is
marked ``likely``. Cardio-Neuro Centre names (CT5, CT6, NS-2 to NS-5, CTVS
ICU-A/B, NSICU-A/B/C) come from aiims.edu pages and the 2019 phone directory.
Bed counts are demo-sized: about a quarter of the real capacity, enough to show
occupancy without slowing the seed.

Forms: bu building, wi wing, lvl level, wa ward, ro room, area area, bd bed.
Wards, wings and buildings are ``kind`` locations; beds and single rooms are
``instance`` locations, which cannot have children.
"""

from typing import NamedTuple


class Loc(NamedTuple):
    name: str
    form: str
    description: str = ""
    departments: tuple[str, ...] = ()
    children: tuple = ()
    beds: int = 0
    bed_prefix: str = ""
    instance: bool = False
    inventory_usage: str = "none"  # store | consumption | none
    source: str = "likely"


def building(name, description, *children, departments=(), source="verified"):
    return Loc(name, "bu", description, departments, children, source=source)


def wing(name, description, *children, departments=()):
    return Loc(name, "wi", description, departments, children)


def floor(name, description, *children, departments=()):
    return Loc(name, "lvl", description, departments, children)


def ward(name, departments, beds, description, prefix=None, source="likely"):
    return Loc(
        name,
        "wa",
        description,
        tuple(departments),
        beds=beds,
        bed_prefix=prefix or f"{name}-",
        inventory_usage="consumption",
        source=source,
    )


def room(name, departments, description="", source="likely", usage="none"):
    return Loc(
        name,
        "ro",
        description,
        tuple(departments),
        instance=True,
        inventory_usage=usage,
        source=source,
    )


def rooms(prefix, count, departments, description, start=1):
    return tuple(
        room(f"{prefix} {index}", departments, description)
        for index in range(start, start + count)
    )


def store(name, departments, description):
    return Loc(
        name,
        "ro",
        description,
        tuple(departments),
        inventory_usage="store",
        source="likely",
    )


MED = ("Medicine",)
SURG = ("Surgical Disciplines",)
ED = ("Emergency Medicine",)
ANAES = ("Anaesthesiology, Pain Medicine & Critical Care",)

MAIN = (
    building(
        "Main Hospital",
        "Original hospital block with the AB, C and D wings, Main Casualty and the main OT complexes.",
        floor(
            "Main Casualty",
            "Ground floor, AB wing, Gate 1 on Sri Aurobindo Marg. Separate red, yellow and green zones under the AIIMS Triage Protocol.",
            room(
                "Triage Desk",
                ED,
                "Triage nurse and AIIMS Triage Protocol colour banding.",
                "verified",
            ),
            ward(
                "Red Zone",
                ED,
                8,
                "Resuscitation bays with crash trolleys, monitors and ventilators.",
                "RED-",
                "verified",
            ),
            ward(
                "Yellow Zone",
                ED,
                16,
                "Monitored trolleys for urgent but stable patients.",
                "YEL-",
                "verified",
            ),
            ward(
                "Green Zone",
                ED,
                10,
                "Ambulatory bays for minor illness and injury.",
                "GRN-",
                "verified",
            ),
            ward(
                "C-6 Emergency Ward",
                ED + MED,
                12,
                "Admissions from casualty only.",
                "C6-",
                "verified",
            ),
            ward(
                "D-6 Emergency Ward",
                ED + MED,
                12,
                "Admissions from casualty only.",
                "D6-",
                "verified",
            ),
            departments=ED,
        ),
        wing(
            "AB Wing",
            "Eight-floor wing.",
            ward(
                "AB-1 Orthopaedics Ward",
                ("Orthopaedics",),
                12,
                "Orthopaedic trauma and joint replacement.",
                "AB1-",
            ),
            ward(
                "AB-2 Gastroenterology Ward",
                ("Gastroenterology & Human Nutrition",),
                10,
                "Liver and GI bleed admissions.",
                "AB2-",
            ),
            Loc(
                "AB-2 Haematology Day Care",
                "ro",
                "Day-care chairs for transfusions and chemotherapy.",
                ("Haematology",),
                beds=6,
                bed_prefix="HDC-",
                inventory_usage="consumption",
            ),
            ward(
                "AB-4 Nephrology Ward",
                ("Nephrology",),
                10,
                "Nephrology and renal transplant medicine.",
                "AB4-",
            ),
            Loc(
                "AB-4 Haemodialysis Unit",
                "ro",
                "Haemodialysis stations.",
                ("Nephrology",),
                beds=8,
                bed_prefix="HD-",
                inventory_usage="consumption",
            ),
            ward(
                "AB-6 Endocrinology Ward",
                ("Endocrinology, Metabolism & Diabetes",),
                8,
                "Endocrine and EHS beds.",
                "AB6-",
            ),
            ward(
                "AB-7 Surgical Ward",
                (*SURG, "Gastrointestinal Surgery & Liver Transplantation"),
                10,
                "Surgical ward including kidney transplant.",
                "AB7-",
            ),
            ward("AB-8 ICU", ANAES, 8, "Surgical ICU and recovery.", "AB8-"),
        ),
        wing(
            "C Wing",
            "",
            ward(
                "C-1 Psychiatry Ward",
                ("Psychiatry",),
                8,
                "Acute psychiatric admissions.",
                "C1-",
            ),
            ward("C-2 Medicine Ward", MED, 16, "General medicine.", "C2-"),
            ward(
                "C-2 Medical ICU",
                (*MED, "Pulmonary, Critical Care & Sleep Medicine"),
                8,
                "Eight-bed medical ICU.",
                "MICU-",
                "verified",
            ),
            ward("C-4 Urology Ward", ("Urology",), 8, "Urology.", "C4-"),
            ward("C-7 Surgical Ward", SURG, 12, "General surgery.", "C7-"),
            Loc(
                "C-8 OT Complex",
                "ro",
                "Main OTs 7 to 12.",
                ANAES + SURG,
                rooms("OT", 6, ANAES + SURG, "Major operation theatre.", start=7),
            ),
        ),
        wing(
            "D Wing",
            "",
            ward(
                "D-1 Dermatology Ward",
                ("Dermatology & Venereology",),
                6,
                "Dermatology.",
                "D1-",
            ),
            ward(
                "D-2 Medicine Ward",
                MED,
                41,
                "General medicine, beds D2-1 to D2-41.",
                "D2-",
                "verified",
            ),
            ward(
                "D-4 ENT Ward",
                ("Otorhinolaryngology",),
                8,
                "ENT and head and neck surgery.",
                "D4-",
            ),
            ward("D-7 Surgical Ward", SURG, 12, "General surgery.", "D7-"),
            Loc(
                "D-8 OT Complex",
                "ro",
                "Main OTs 1 to 6.",
                ANAES + SURG,
                rooms("OT", 6, ANAES + SURG, "Major operation theatre."),
            ),
        ),
        floor(
            "Diagnostics",
            "Imaging, laboratories, blood centre and nuclear medicine on the main campus.",
            room("X-Ray Room 1", ("Radio Diagnosis",), "Digital radiography."),
            room("X-Ray Room 2", ("Radio Diagnosis",), "Digital radiography."),
            room("Ultrasound Room 1", ("Radio Diagnosis",), "Ultrasound and Doppler."),
            room("CT Scanner 1", ("Radio Diagnosis",), "Multislice CT."),
            room("MRI 1.5T", ("Radio Diagnosis",), "MRI."),
            room("PET/CT 1", ("Nuclear Medicine",), "PET/CT.", "verified"),
            room("PET/CT 2", ("Nuclear Medicine",), "PET/CT.", "verified"),
            room("SPECT/CT 1", ("Nuclear Medicine",), "SPECT/CT.", "verified"),
            room(
                "24x7 Emergency Lab",
                ("Laboratory Medicine",),
                "Emergency laboratory opened Sep 2021.",
                "verified",
            ),
            room("Microbiology Lab", ("Microbiology",), "Culture and serology."),
            room("Histopathology Lab", ("Pathology",), "Surgical pathology."),
            room(
                "Main Blood Centre",
                ("Transfusion Medicine",),
                "Blood components and apheresis.",
                "verified",
            ),
            room(
                "Endoscopy Suite",
                ("Gastroenterology & Human Nutrition",),
                "Upper GI endoscopy, colonoscopy and ERCP.",
            ),
            room(
                "Bronchoscopy Suite",
                ("Pulmonary, Critical Care & Sleep Medicine",),
                "Diagnostic and interventional bronchoscopy.",
            ),
        ),
        floor(
            "Stores & Pharmacy",
            "",
            store(
                "Central Medical Stores",
                ("Hospital Pharmacy",),
                "Receives supplier deliveries and issues ward indents.",
            ),
            store(
                "AMRIT Pharmacy (24x7)",
                ("Hospital Pharmacy",),
                "Outpatient dispensing at discounted prices; 13 counters, open round the clock.",
            ),
            store(
                "Casualty Pharmacy",
                ("Hospital Pharmacy", "Emergency Medicine"),
                "Emergency drugs and consumables for the Main Casualty.",
            ),
        ),
    ),
    building(
        "Cardio-Neuro Centre",
        "Cardiothoracic Sciences Centre and Neurosciences Centre, opened 1982. Private rooms are in the adjoining Cardio-Neuro Tower.",
        floor(
            "Cardiac Wards",
            "",
            ward("CCU", ("Cardiology",), 10, "Coronary care unit.", "CCU-"),
            ward(
                "CT5 Step-down HDU",
                ("Cardiology", "Cardiothoracic & Vascular Surgery"),
                12,
                "38-bed cardiac high-dependency unit.",
                "CT5-",
                "verified",
            ),
            ward(
                "CT6 Paediatric Cardiac Ward",
                ("Cardiology", "Cardiothoracic & Vascular Surgery"),
                12,
                "Neonatal and paediatric cardiac beds.",
                "CT6-",
                "verified",
            ),
            ward(
                "CTVS ICU-A",
                (
                    "Cardiac Anaesthesia & Critical Care",
                    "Cardiothoracic & Vascular Surgery",
                ),
                8,
                "Post-cardiac-surgery ICU.",
                "CTA-",
                "verified",
            ),
            ward(
                "CTVS ICU-B",
                (
                    "Cardiac Anaesthesia & Critical Care",
                    "Cardiothoracic & Vascular Surgery",
                ),
                8,
                "Post-cardiac-surgery ICU.",
                "CTB-",
                "verified",
            ),
        ),
        floor(
            "Cath Lab Annexe",
            "Ground-floor annexe with five cath labs.",
            room(
                "Cath Lab 1",
                ("Cardiology",),
                "Electrophysiology and pacemakers.",
                "verified",
            ),
            room(
                "Cath Lab 2",
                ("Cardiology",),
                "Coronary and valve interventions.",
                "verified",
            ),
            room(
                "Cath Lab 3",
                ("Cardiology",),
                "Coronary and valve interventions.",
                "verified",
            ),
            room(
                "Cath Lab 4",
                ("Cardiology",),
                "Coronary and valve interventions.",
                "verified",
            ),
            room(
                "Cath Lab 5",
                ("Cardiovascular Radiology & Endovascular Interventions",),
                "Peripheral interventions.",
                "verified",
            ),
            room(
                "Echo Lab", ("Cardiology",), "Transthoracic and transoesophageal echo."
            ),
        ),
        floor(
            "Neuro Wards",
            "",
            ward(
                "NS-2 Neurosurgery Ward",
                ("Neurosurgery",),
                12,
                "35-bed neurosurgery ward.",
                "NS2-",
                "verified",
            ),
            ward(
                "NS-3 Neurosurgery Ward",
                ("Neurosurgery",),
                12,
                "35-bed neurosurgery ward.",
                "NS3-",
                "verified",
            ),
            ward(
                "NS-4 Neurology Ward",
                ("Neurology",),
                12,
                "34-bed neurology ward.",
                "NS4-",
                "verified",
            ),
            ward(
                "NS-5 Neurology Ward",
                ("Neurology",),
                12,
                "34-bed neurology ward.",
                "NS5-",
                "verified",
            ),
            ward(
                "NSICU-A",
                ("Neuroanaesthesiology & Neurocritical Care",),
                8,
                "Neurosurgical ICU.",
                "NSA-",
                "verified",
            ),
            ward(
                "Neurology ICU-A",
                ("Neurology",),
                6,
                "Stroke and neuro-medical ICU.",
                "NIA-",
                "verified",
            ),
            room(
                "DSA Lab 1",
                ("Neuroimaging & Interventional Neuroradiology",),
                "Neuro-interventions.",
                "verified",
            ),
            room(
                "DSA Lab 2",
                ("Neuroimaging & Interventional Neuroradiology",),
                "Neuro-interventions.",
                "verified",
            ),
        ),
        store(
            "CNC Pharmacy",
            ("Hospital Pharmacy",),
            "Sub-store for cardiac and neuro wards and the cath labs.",
        ),
    ),
    building(
        "Dr. R.P. Centre for Ophthalmic Sciences",
        "National apex eye centre, opened 1967.",
        room(
            "Eye Casualty", ("Eye Casualty",), "24x7 ophthalmic emergency.", "verified"
        ),
        floor(
            "Eye OPD",
            "Specialty clinics.",
            room(
                "Refraction Room", ("Ophthalmology",), "Visual acuity and refraction."
            ),
            room("Cornea Clinic Room", ("Cornea Clinic",), ""),
            room("Glaucoma Clinic Room", ("Glaucoma Clinic",), ""),
            room("Retina Clinic Room", ("Retina Clinic",), ""),
            room("Squint & ROP Clinic Room", ("Squint, Paediatric & ROP Clinic",), ""),
        ),
        ward(
            "RPC Eye Ward",
            ("Ophthalmology",),
            16,
            "Pre- and post-operative eye beds.",
            "RPC-",
        ),
        Loc(
            "RPC OT Complex",
            "ro",
            "Cataract, vitreoretinal and corneal surgery.",
            ("Ophthalmology",),
            rooms("Eye OT", 4, ("Ophthalmology",), "Ophthalmic theatre."),
        ),
        room(
            "National Eye Bank",
            ("Ophthalmology",),
            "Corneal retrieval and storage.",
            "verified",
        ),
    ),
    building(
        "Dr. B.R.A. Institute Rotary Cancer Hospital",
        "IRCH, 182 beds.",
        Loc(
            "Medical Oncology Day Care",
            "ro",
            "Chemotherapy chairs.",
            ("Medical Oncology",),
            beds=12,
            bed_prefix="DC-",
            inventory_usage="consumption",
        ),
        ward(
            "IRCH Medical Oncology Ward",
            ("Medical Oncology",),
            12,
            "Oncology admissions and febrile neutropenia.",
            "MO-",
        ),
        ward(
            "IRCH Surgical Oncology Ward",
            ("Surgical Oncology",),
            12,
            "48-bed surgical oncology ward.",
            "SO-",
            "verified",
        ),
        ward(
            "IRCH ICU",
            ("Onco-Anaesthesia & Palliative Medicine",),
            6,
            "Six-bed oncology ICU.",
            "IRCH-ICU-",
            "verified",
        ),
        room("LINAC 1", ("Radiation Oncology",), "Linear accelerator bunker."),
        room("LINAC 2", ("Radiation Oncology",), "Linear accelerator bunker."),
        room("Brachytherapy Suite", ("Radiation Oncology",), "HDR brachytherapy."),
        store(
            "IRCH Chemotherapy Pharmacy",
            ("Hospital Pharmacy", "Medical Oncology"),
            "Chemotherapy preparation and dispensing.",
        ),
    ),
    building(
        "Mother & Child Block",
        "Masjid Moth campus, dedicated Dec 2023. Obstetrics, paediatrics and paediatric surgery.",
        ward(
            "Labour Room",
            ("Obstetrics & Gynaecology",),
            8,
            "Labour, delivery and recovery beds.",
            "LR-",
        ),
        ward(
            "Antenatal Ward",
            ("Obstetrics & Gynaecology",),
            12,
            "Antenatal admissions.",
            "ANW-",
        ),
        ward(
            "Postnatal Ward",
            ("Obstetrics & Gynaecology",),
            12,
            "Mothers and newborns after delivery.",
            "PNW-",
        ),
        ward(
            "Gynaecology Ward",
            ("Obstetrics & Gynaecology",),
            8,
            "Gynaecology and gynae-oncology.",
            "GYN-",
        ),
        ward(
            "MCB NICU",
            ("Division of Neonatology",),
            12,
            "Level III neonatal ICU.",
            "NICU-",
            "verified",
        ),
        ward("PICU", ("Pediatrics",), 8, "Paediatric ICU.", "PICU-"),
        ward(
            "Paediatric Medical Ward",
            ("Pediatrics",),
            12,
            "General paediatrics.",
            "PMW-",
        ),
        ward(
            "Ward 6B",
            ("Paediatric Surgery",),
            10,
            "Paediatric surgery ward.",
            "6B-",
            "verified",
        ),
        room(
            "Obstetric OT",
            (
                "Obstetrics & Gynaecology",
                "Anaesthesiology, Pain Medicine & Critical Care",
            ),
            "Caesarean sections.",
        ),
        room(
            "Paediatric Surgery OT",
            ("Paediatric Surgery",),
            "Second floor.",
            "verified",
        ),
    ),
    building(
        "Surgical Block",
        "Masjid Moth campus, dedicated Dec 2023. Surgical wards, SICU and afternoon surgery clinics.",
        ward(
            "Surgical Block Ward A", SURG, 12, "General and endocrine surgery.", "SBA-"
        ),
        ward(
            "Surgical Block Ward B",
            (*SURG, "Gastrointestinal Surgery & Liver Transplantation"),
            12,
            "GI and HPB surgery.",
            "SBB-",
        ),
        ward("Surgical ICU", ANAES, 8, "22-bed surgical ICU.", "SICU-", "verified"),
        Loc(
            "Surgical Block OT Complex",
            "ro",
            "Modular OTs.",
            ANAES + SURG,
            rooms("SB OT", 4, ANAES + SURG, "Modular operation theatre."),
        ),
    ),
    building(
        "National Centre for Ageing",
        "Masjid Moth campus, dedicated Dec 2023. Department of Geriatric Medicine.",
        ward(
            "Geriatric Ward",
            ("Geriatric Medicine",),
            12,
            "Acute geriatric care.",
            "GER-",
        ),
        ward(
            "Geriatric MICU",
            ("Geriatric Medicine",),
            6,
            "20-bed geriatric medical ICU.",
            "GMICU-",
            "verified",
        ),
        room(
            "Memory Clinic Room",
            ("Memory Clinic",),
            "Cognitive assessment, Wednesdays.",
            "verified",
        ),
    ),
    building(
        "New RAK OPD Block",
        "Rajkumari Amrit Kaur OPD Block, Masjid Moth. Registration with ABHA Scan & Share, SmartLab and department OPDs.",
        room(
            "Registration Hall",
            ("Registration & UHID Counters",),
            "UHID registration and ABHA Scan & Share counters.",
            "verified",
        ),
        room(
            "SmartLab Sample Collection",
            ("Laboratory Medicine",),
            "Phlebotomy for the fully automated SmartLab.",
            "verified",
        ),
        room(
            "SmartLab",
            ("Laboratory Medicine",),
            "Fully automated laboratory; about 90% of reports the same day.",
            "verified",
        ),
        floor(
            "Medicine OPD (2nd floor, A & B wing)",
            "",
            *rooms("Medicine OPD Room", 6, MED, "Medicine consultation room."),
            departments=MED,
        ),
        floor(
            "Specialty OPD floor",
            "",
            room("Surgery OPD Room 1", SURG, ""),
            room("Surgery OPD Room 2", SURG, ""),
            room(
                "Endocrinology OPD Room", ("Endocrinology, Metabolism & Diabetes",), ""
            ),
            room("Cardiology OPD Room", ("Cardiology",), ""),
            room("Neurology OPD Room", ("Neurology",), ""),
            room("Obstetrics OPD Room", ("Obstetrics & Gynaecology",), ""),
            room("Paediatrics OPD Room", ("Pediatrics",), ""),
            room("Orthopaedics OPD Room", ("Orthopaedics",), ""),
            room("ENT OPD Room", ("Otorhinolaryngology",), ""),
            room("Dermatology OPD Room", ("Dermatology & Venereology",), ""),
            room("Psychiatry OPD Room", ("Psychiatry",), ""),
        ),
        store(
            "OPD Pharmacy",
            ("Hospital Pharmacy",),
            "Free-medicine dispensing for OPD prescriptions.",
        ),
    ),
    building(
        "Centre for Dental Education & Research",
        "National Centre of Excellence for the National Oral Health Programme.",
        Loc(
            "Dental OPD",
            "ro",
            "Dental chairs.",
            ("Centre for Dental Education & Research",),
            rooms(
                "Dental Chair",
                6,
                ("Centre for Dental Education & Research",),
                "Dental chair.",
            ),
        ),
        room(
            "CBCT Room",
            ("Centre for Dental Education & Research",),
            "Cone-beam CT.",
            "verified",
        ),
    ),
)

TRAUMA = (
    building(
        "Trauma Centre Main Block",
        "JPNATC on Ring Road.",
        floor(
            "Trauma Emergency",
            "AIIMS Triage Protocol; green-triaged patients go to a separate ED.",
            room("Trauma Triage", ("Emergency Medicine (Trauma)",), "", "verified"),
            ward(
                "Trauma Resuscitation Bay",
                ("Emergency Medicine (Trauma)",),
                6,
                "Red-zone resuscitation.",
                "TRB-",
                "verified",
            ),
            ward("Trauma Yellow Area", ("Emergency Medicine (Trauma)",), 12, "", "TY-"),
            ward(
                "Green ED",
                ("Emergency Medicine (Trauma)",),
                8,
                "Separate ED for minor injuries.",
                "TG-",
                "verified",
            ),
        ),
        ward(
            "Polytrauma ICU",
            ("Trauma Surgery & Critical Care",),
            10,
            "Trauma ICU.",
            "PTICU-",
        ),
        ward(
            "Neurotrauma ICU",
            ("Neurosurgery (Trauma)",),
            8,
            "Head and spine injury ICU.",
            "NTICU-",
        ),
        ward(
            "Trauma Surgery Ward", ("Trauma Surgery & Critical Care",), 12, "", "TSW-"
        ),
        ward("Neurotrauma Ward", ("Neurosurgery (Trauma)",), 12, "", "NTW-"),
        ward("Orthopaedic Trauma Ward", ("Orthopaedics (Trauma)",), 12, "", "OTW-"),
        Loc(
            "Trauma OT Complex",
            "ro",
            "Includes 5 modular OTs added Oct 2024.",
            ("Anaesthesiology (Trauma)",),
            rooms("Trauma OT", 6, ("Anaesthesiology (Trauma)",), "Trauma theatre."),
        ),
        room(
            "Dual-energy CT",
            ("Radiology (Trauma)",),
            "128-slice dual-energy CT.",
            "verified",
        ),
        room("Trauma MRI 3T", ("Radiology (Trauma)",), "3T MRI.", "verified"),
        room("Trauma Emergency Lab", ("Laboratory (Trauma)",), ""),
        room("Trauma Blood Centre", ("Blood Centre (Trauma)",), ""),
        store(
            "Trauma Pharmacy",
            ("Pharmacy (Trauma)",),
            "Trauma centre stores and dispensing.",
        ),
        source="verified",
    ),
    building(
        "Burns & Plastic Surgery Block",
        "Opened Jan 2021, linked to JPNATC by a bridge. 100 beds and 6 OTs.",
        ward(
            "Burns Emergency",
            ("Burns & Plastic Surgery",),
            8,
            "Eight observation beds.",
            "BE-",
            "verified",
        ),
        ward(
            "Burns ICU",
            ("Burns & Plastic Surgery",),
            10,
            "30-bed burns ICU.",
            "BICU-",
            "verified",
        ),
        ward(
            "Burns & Plastic Ward",
            ("Burns & Plastic Surgery",),
            12,
            "60 general beds.",
            "BPW-",
            "verified",
        ),
        room("BPS OT 1", ("Burns & Plastic Surgery",), ""),
        room("BPS OT 2", ("Burns & Plastic Surgery",), ""),
    ),
)

NCI = (
    building(
        "NCI Hospital Block",
        "710-bed cancer hospital, Jhajjar.",
        Loc(
            "NCI Day Care",
            "ro",
            "Chemotherapy chairs.",
            ("Medical Oncology (NCI)",),
            beds=16,
            bed_prefix="NDC-",
            inventory_usage="consumption",
        ),
        ward("NCI Medical Oncology Ward", ("Medical Oncology (NCI)",), 16, "", "NMO-"),
        ward(
            "NCI Surgical Oncology Ward", ("Surgical Oncology (NCI)",), 16, "", "NSO-"
        ),
        ward(
            "NCI Palliative Care Ward",
            ("Onco-Anaesthesia & Palliative Medicine (NCI)",),
            8,
            "",
            "NPC-",
        ),
        ward(
            "NCI ICU",
            ("Onco-Anaesthesia & Palliative Medicine (NCI)",),
            10,
            "50-bed ICU.",
            "NICU-",
            "verified",
        ),
        ward(
            "NCI Emergency",
            ("Emergency Medicine (NCI)",),
            8,
            "Oncology emergency.",
            "NER-",
        ),
        room("NCI LINAC 1", ("Radiation Oncology (NCI)",), ""),
        room("NCI LINAC 2", ("Radiation Oncology (NCI)",), ""),
        room("NCI PET/CT", ("Nuclear Medicine (NCI)",), "", "verified"),
        room("NCI CT Simulator", ("Radiation Oncology (NCI)",), ""),
        room("NCI Laboratory", ("Pathology & Laboratory (NCI)",), ""),
        room("NCI Blood Centre", ("Blood Centre (NCI)",), "", "verified"),
        room(
            "Preventive Oncology Clinic", ("Preventive Oncology",), "Screening clinic."
        ),
        store(
            "NCI Chemotherapy Pharmacy",
            ("Pharmacy (NCI)",),
            "Chemotherapy preparation and dispensing.",
        ),
        source="verified",
    ),
)

BALLABGARH = (
    building(
        "Ballabgarh Sub-District Hospital",
        "50-bed hospital.",
        ward(
            "Ballabgarh Emergency",
            ("Emergency (Ballabgarh)",),
            6,
            "24-hour emergency.",
            "BEM-",
            "verified",
        ),
        ward("Ballabgarh General Ward", ("Community Medicine",), 12, "", "BGW-"),
        ward(
            "Ballabgarh Labour Room",
            ("Obstetrics (Ballabgarh)",),
            4,
            "24-hour obstetric care.",
            "BLR-",
            "verified",
        ),
        ward("Ballabgarh Maternity Ward", ("Obstetrics (Ballabgarh)",), 8, "", "BMW-"),
        ward(
            "Ballabgarh Neonatal Unit",
            ("Paediatrics & Neonatal Unit (Ballabgarh)",),
            6,
            "",
            "BNU-",
            "verified",
        ),
        room("Family Medicine OPD", ("Community Medicine",), ""),
        room("Ballabgarh Laboratory", ("Laboratory (Ballabgarh)",), ""),
        store(
            "Ballabgarh Pharmacy", ("Pharmacy (Ballabgarh)",), "Dispensing and stores."
        ),
        source="verified",
    ),
    building(
        "PHC Dayalpur",
        "Primary health centre, 6 beds.",
        ward("Dayalpur Ward", ("PHC Dayalpur",), 6, "", "DYP-", "verified"),
    ),
    building(
        "PHC Chhainsa",
        "Primary health centre, 6 beds.",
        ward("Chhainsa Ward", ("PHC Chhainsa",), 6, "", "CHS-", "verified"),
    ),
)

LOCATIONS = {
    "main": MAIN,
    "trauma": TRAUMA,
    "nci": NCI,
    "ballabgarh": BALLABGARH,
}


def walk(locations, parent=None, depth=0):
    """Yield (loc, parent_name, depth) in creation order, beds last within a ward."""
    for loc in locations:
        yield loc, parent, depth
        yield from walk(loc.children, loc.name, depth + 1)


def count_beds(locations):
    return sum(loc.beds for loc, _parent, _depth in walk(locations))
