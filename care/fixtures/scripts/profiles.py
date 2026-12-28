"""Fictional people and places used by the stock development fixtures."""

from datetime import date
from typing import NamedTuple

from care.facility.models.facility import FacilityFeature

# Contacts use Ofcom's reserved London drama numbers. Real subscribers in Kerala
# should never receive calls intended for these fictional staff or patients.
PRIMARY_SITE = {
    "name": "OHC General Hospital",
    "description": "Community hospital in Kadavanthra, Ernakulam, with emergency, medical, surgical, maternity and paediatric wards, intensive care, a laboratory and a pharmacy.",
    "address": "18 Rain Tree Lane, Kadavanthra, Kochi, Ernakulam, Kerala",
    "pincode": 682020,
    "latitude": 9.9663,
    "longitude": 76.3015,
    "phone_number": "+442079460740",
    "is_public": True,
    "features": [
        FacilityFeature.X_RAY_FACILITY,
        FacilityFeature.MATERNITY_CARE,
        FacilityFeature.OPERATION_THEATER,
    ],
}
REFERRAL_SITE = {
    "name": "OHC Specialty Hospital",
    "description": "Specialty referral centre in Kakkanad, Ernakulam. The receiving team coordinates cardiology, diagnostic imaging and rehabilitation consultations.",
    "address": "42 Cassia Crescent, Kakkanad, Kochi, Ernakulam, Kerala",
    "pincode": 682030,
    "latitude": 10.0165,
    "longitude": 76.3417,
    "phone_number": "+442079460741",
    "is_public": True,
    "features": [FacilityFeature.CT_SCAN_FACILITY, FacilityFeature.X_RAY_FACILITY],
}
FAMILY_CLINIC = {
    "name": "OHC Family Clinic",
    "description": "Family medicine clinic in Mattancherry providing chronic disease reviews, immunization and follow-up after hospital discharge.",
    "address": "20 Harbour Garden Lane, Mattancherry, Kochi, Ernakulam, Kerala",
    "pincode": 682002,
    "latitude": 9.9588,
    "longitude": 76.2603,
    "phone_number": "+442079460742",
}

KERALA = {
    "country": "India",
    "govt_org_type": "state",
    "govt_org_children_type": "district",
}
ERNAKULAM = {
    "country": "India",
    "govt_org_type": "district",
    "govt_org_children_type": "local_body",
}

SUPPLIERS = (
    "Periyar Medical Distribution",
    "Malabar Diagnostic Supplies",
    "Cochin Ward Stores Cooperative",
)

DEPARTMENT_PROFILES = {
    "Administration": "Registration, bed coordination and discharge administration.",
    "General Medicine": "First assessments, chronic disease follow-up and Ward A rounds.",
    "General Surgery": "Emergency surgical assessment, operating theatre lists and postoperative ward rounds.",
    "Emergency": "Triage, urgent assessment and stabilization before transfer to a ward.",
    "Laboratory": "Phlebotomy, specimen reception, biochemistry and haematology reporting.",
    "Pharmacy": "Prescription review, outpatient dispensing and ward stock replenishment.",
    "Cardiology": "Blood pressure clinics, ECG review and cardiac referral triage.",
    "Neurology": "Headache and seizure clinics and outpatient neurological assessment.",
    "Orthopedics": "Joint and injury assessment, fracture follow-up and rehabilitation referrals.",
    "Pediatrics": "Child health visits, growth monitoring and immunization follow-up.",
    "Obstetrics & Gynecology": "Antenatal visits, maternity triage and postnatal review.",
    "Dermatology": "General dermatology clinics and follow-up for chronic skin conditions.",
    "Ophthalmology": "Vision assessment and diabetic eye screening referrals.",
    "ENT": "Ear, nose and throat assessments and hearing clinic referrals.",
    "Radiology": "Plain radiography, ultrasound appointments and imaging report review.",
    "Oncology": "Specialist follow-up and coordination of care between treatment visits.",
    "Psychiatry": "Outpatient mental health reviews and liaison with the ward team.",
    "Nephrology": "Kidney function review and follow-up for chronic kidney disease.",
    "Pulmonology": "Respiratory clinics and review after acute exacerbations.",
    "Gastroenterology": "Liver and digestive disease assessment and follow-up.",
    "Urology": "Outpatient urinary tract assessment and post-procedure review.",
    "Endocrinology": "Diabetes, thyroid and metabolic follow-up clinics.",
    "Central Stores": "Receives supplier deliveries and issues replenishment stock to departments.",
}

ROOM_PROFILES = {
    "Main Building": "Clinical services, patient registration and the inpatient observation area.",
    "Ward A": "Five-bed general medicine ward for observation and short inpatient stays.",
    "Outpatient Medicine": "Consultation rooms for routine reviews and same-day reassessments.",
    "Specialty Review": "Consultation room for visiting specialists and referral follow-up.",
    "Chronic Disease Clinic": "Scheduled follow-up for diabetes and other chronic conditions.",
    "Bio-Chemistry Lab": "Specimen reception and processing for chemistry and haematology.",
    "Diagnostic Services": "Specimen collection, order tracking and release of verified results.",
    "Pharmacy": "Dispensing counter and secure working stock for outpatient and ward orders.",
    "Central Stores": "Goods receipt and lot-controlled stock for transfers to the pharmacy.",
}

# Names, genders and role-specific titles are stable across fresh installations.
STAFF = {
    "care-doctor": ("Anjana", "Varma", "female", "Dr", "+442079460720"),
    "care-nurse": ("Nisha", "Joseph", "female", "", "+442079460721"),
    "care-staff": ("Rafiq", "Basheer", "male", "", "+442079460722"),
    "care-admin": ("Leena", "Thomas", "female", "", "+442079460723"),
    "care-volunteer": ("Sanjay", "Das", "male", "", "+442079460724"),
    "care-fac-admin": ("Asha", "Menon", "female", "", "+442079460725"),
    "care-role-admin": ("Nimisha", "Paul", "female", "", "+442079460726"),
    "care-role-manager": ("Arun", "Prasad", "male", "", "+442079460727"),
    "care-role-member": ("Roshni", "Sabu", "female", "", "+442079460728"),
}


def staff_details(username):
    first_name, last_name, gender, prefix, phone = STAFF[username]
    return {
        "first_name": first_name,
        "last_name": last_name,
        "gender": gender,
        "prefix": prefix,
        "phone_number": phone,
    }


class PatientProfile(NamedTuple):
    name: str
    gender: str
    age: int
    birth_month: int
    birth_day: int
    blood_group: str
    street: str
    locality: str
    pincode: int

    def registration(self, clinic_day, index):
        birth_year = clinic_day.year - self.age
        if (clinic_day.month, clinic_day.day) < (self.birth_month, self.birth_day):
            birth_year -= 1
        return {
            "name": self.name,
            "gender": self.gender,
            "date_of_birth": date(
                birth_year, self.birth_month, self.birth_day
            ).isoformat(),
            "blood_group": self.blood_group,
            "address": f"{self.street}, {self.locality}, Kochi, Ernakulam, Kerala",
            "pincode": self.pincode,
            "phone_number": f"+4420794607{index:02}",
        }


# In order of the ten original General Medicine visits and their billing accounts.
PATIENTS = (
    PatientProfile(
        "Latha Kurian",
        "female",
        62,
        2,
        18,
        "O_positive",
        "9 Cassia Lane",
        "Kadavanthra",
        682020,
    ),
    PatientProfile(
        "Suresh Balan",
        "male",
        39,
        7,
        11,
        "A_positive",
        "26 Garden Walk",
        "Kaloor",
        682017,
    ),
    PatientProfile(
        "Fathima Rahman",
        "female",
        48,
        10,
        3,
        "B_positive",
        "12 River Walk",
        "Edappally",
        682024,
    ),
    PatientProfile(
        "Joseph Mathew",
        "male",
        72,
        5,
        21,
        "AB_positive",
        "17 Tamarind Lane",
        "Palarivattom",
        682025,
    ),
    PatientProfile(
        "Deepa Narayanan",
        "female",
        33,
        3,
        17,
        "O_negative",
        "81 Canal Grove",
        "Vyttila",
        682019,
    ),
    PatientProfile(
        "Naveen Raj",
        "male",
        51,
        9,
        9,
        "B_positive",
        "4 Lantern Lane",
        "Fort Kochi",
        682001,
    ),
    PatientProfile(
        "Mary Sebastian",
        "female",
        65,
        12,
        14,
        "A_positive",
        "7 Pepper Lane",
        "Mattancherry",
        682002,
    ),
    PatientProfile(
        "Ameen Latheef",
        "male",
        28,
        1,
        26,
        "O_positive",
        "44 Rain Tree Walk",
        "Kakkanad",
        682030,
    ),
    PatientProfile(
        "Anjali Mohan",
        "female",
        44,
        6,
        6,
        "AB_positive",
        "15 Palm Crescent",
        "Thrippunithura",
        682301,
    ),
    PatientProfile(
        "Gopal Krishnan",
        "male",
        57,
        11,
        22,
        "A_negative",
        "31 Ferry Lane",
        "Thevara",
        682013,
    ),
)

# Registered asset, bedside label and local asset code, in the original equipment order.
EQUIPMENT = (
    ("Portable ECG recorder", "Cardiology ECG cart", "ECG-01"),
    ("Multiparameter patient monitor", "Ward A observation monitor", "MON-01"),
    ("Infusion pump", "Ward A infusion pump", "PMP-01"),
    ("Haematology analyser", "Laboratory blood count analyser", "HAE-01"),
    ("Portable pulse oximeter", "Outpatient triage oximeter", "OXI-01"),
)
