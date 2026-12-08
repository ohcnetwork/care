"""OPD schedules, specialty clinics and token categories.

General OPD registration runs 08:30-11:00 and consultation ends about 13:00;
specialty clinics register 13:00-14:00 and run in the afternoon and need a
referral from a general OPD or another government hospital (verified, AIIMS
citizen charter). Medicine units rotate by day (verified). Day 0 is Monday.
"""

from typing import NamedTuple


class Clinic(NamedTuple):
    name: str
    department: str
    room: str
    days: tuple[int, ...]
    start: str
    end: str
    slot_minutes: int
    tokens_per_slot: int
    source: str = "likely"


MON, TUE, WED, THU, FRI, SAT = range(6)

CLINICS = (
    Clinic(
        "Medicine Unit I OPD",
        "Medicine Unit 1",
        "Medicine OPD Room 1",
        (MON, THU),
        "09:00",
        "13:00",
        10,
        4,
        "verified",
    ),
    Clinic(
        "Medicine Unit II OPD",
        "Medicine Unit 2",
        "Medicine OPD Room 2",
        (TUE, FRI),
        "09:00",
        "13:00",
        10,
        4,
        "verified",
    ),
    Clinic(
        "Medicine Unit III OPD",
        "Medicine Unit 3",
        "Medicine OPD Room 3",
        (WED, SAT),
        "09:00",
        "13:00",
        10,
        4,
        "verified",
    ),
    Clinic(
        "Surgery Unit I OPD",
        "Surgery Unit 1",
        "Surgery OPD Room 1",
        (MON, THU),
        "09:00",
        "13:00",
        10,
        3,
    ),
    Clinic(
        "Surgery Unit II OPD",
        "Surgery Unit 2",
        "Surgery OPD Room 2",
        (TUE, FRI),
        "09:00",
        "13:00",
        10,
        3,
    ),
    Clinic(
        "Diabetes Clinic",
        "Endocrinology, Metabolism & Diabetes",
        "Endocrinology OPD Room",
        (TUE, FRI),
        "14:00",
        "17:00",
        15,
        2,
    ),
    Clinic(
        "Heart Failure Clinic",
        "Heart Failure Clinic",
        "Cardiology OPD Room",
        (THU,),
        "14:00",
        "17:00",
        15,
        2,
        "verified",
    ),
    Clinic(
        "Stroke Clinic",
        "Stroke Clinic",
        "Neurology OPD Room",
        (MON, WED),
        "14:00",
        "17:00",
        15,
        2,
    ),
    Clinic(
        "Memory Clinic",
        "Memory Clinic",
        "Memory Clinic Room",
        (WED,),
        "14:00",
        "17:00",
        20,
        1,
        "verified",
    ),
    Clinic(
        "Glaucoma Clinic",
        "Glaucoma Clinic",
        "Glaucoma Clinic Room",
        (TUE, THU),
        "14:00",
        "17:00",
        15,
        2,
    ),
    Clinic(
        "Retina Clinic",
        "Retina Clinic",
        "Retina Clinic Room",
        (MON, WED, FRI),
        "14:00",
        "17:00",
        15,
        2,
    ),
    Clinic(
        "High-Risk Pregnancy Clinic",
        "High-Risk Pregnancy Clinic",
        "Obstetrics OPD Room",
        (TUE, FRI),
        "14:00",
        "17:00",
        15,
        2,
    ),
    Clinic(
        "Breast Clinic",
        "Breast Clinic",
        "Surgery OPD Room 1",
        (WED,),
        "14:00",
        "17:00",
        15,
        2,
    ),
    Clinic(
        "Family Medicine OPD (Ballabgarh)",
        "Community Medicine",
        "Family Medicine OPD",
        (MON, TUE, WED, THU, FRI, SAT),
        "09:00",
        "14:00",
        10,
        3,
    ),
)

TOKEN_CATEGORIES = (
    ("New patient", "N"),
    ("Follow-up", "F"),
    ("Senior citizen", "SC"),
    ("Divyang", "D"),
    ("Referred", "R"),
)

PATIENT_IDENTIFIERS = (
    {
        "display": "UHID",
        "system": "https://demo.care/aiims/uhid",
        "description": "AIIMS unique health ID, issued once and kept for life.",
        "required": True,
        "unique": True,
        "auto_maintained": True,
        "regex": r"^\d{9}$",
        "note": "Real e-Hospital UHID format not confirmed; demo uses 9 digits.",
    },
    {
        "display": "ABHA number",
        "system": "https://healthid.abdm.gov.in",
        "description": "Ayushman Bharat Health Account number from ABHA Scan & Share.",
        "required": False,
        "unique": True,
        "auto_maintained": False,
        "regex": r"^\d{2}-\d{4}-\d{4}-\d{4}$",
        "note": "Demo patients have no ABHA number, so no real account is used.",
    },
)
