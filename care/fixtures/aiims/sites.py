"""Geography, facilities and suppliers for the AIIMS New Delhi demo.

Facility modelling: the Ansari Nagar and Masjid Moth campuses share one UHID,
one formulary and one billing system, so they are one CARE facility with each
centre or block as a building in the location tree. Physically separate
campuses with their own registration and emergency are separate facilities.

Sources: aiims.edu centre pages, the 18 Mar 2026 Parliamentary Standing
Committee report (via PRS) and press coverage, as summarised in the data plan.
"""

from typing import NamedTuple


class GeoArea(NamedTuple):
    key: str
    name: str
    level: str  # state | district
    children_level: str
    parent: str | None = None


GEO_AREAS = (
    GeoArea("delhi", "Delhi", "state", "district"),
    GeoArea("new-delhi", "New Delhi", "district", "local_body", parent="delhi"),
    GeoArea("haryana", "Haryana", "state", "district"),
    GeoArea("jhajjar", "Jhajjar", "district", "local_body", parent="haryana"),
    GeoArea("faridabad", "Faridabad", "district", "local_body", parent="haryana"),
)


class Site(NamedTuple):
    key: str
    name: str
    geo: str
    facility_type: str
    description: str
    address: str
    pincode: int
    latitude: float
    longitude: float
    features: tuple[str, ...]
    beds_real: str
    source: str


ALL_FEATURES = (
    "CT Scan Facility",
    "Maternity Care",
    "X-Ray Facility",
    "Neonatal Care",
    "Operation Theater",
    "Blood Bank",
)

SITES = (
    Site(
        key="main",
        name="AIIMS New Delhi",
        geo="new-delhi",
        facility_type="Govt Medical College Hospitals",
        description=(
            "Main hospital and centres on the Ansari Nagar East and Masjid Moth "
            "campuses: the Main Hospital, Cardio-Neuro Centre, Dr. R.P. Centre "
            "for Ophthalmic Sciences, Dr. B.R.A. Institute Rotary Cancer Hospital, "
            "Mother & Child Block, Surgical Block, National Centre for Ageing, "
            "Centre for Dental Education & Research and the New RAK OPD Block."
        ),
        address="Sri Aurobindo Marg, Ansari Nagar East, New Delhi",
        pincode=110029,
        latitude=28.5672,
        longitude=77.2100,
        features=ALL_FEATURES,
        beds_real="About 4,178 beds institution-wide, 433 ICU beds, 112 major OTs",
        source="verified",
    ),
    Site(
        key="trauma",
        name="JPN Apex Trauma Centre, AIIMS",
        geo="new-delhi",
        facility_type="Govt Medical College Hospitals",
        description=(
            "Jai Prakash Narayan Apex Trauma Centre on Ring Road, Raj Nagar, linked "
            "to the main campus by a tunnel, with the adjoining Burns & Plastic "
            "Surgery Block and its Burns Emergency."
        ),
        address="Ring Road, Raj Nagar, opposite Safdarjung Hospital, New Delhi",
        pincode=110029,
        latitude=28.5690,
        longitude=77.2000,
        features=(
            "CT Scan Facility",
            "X-Ray Facility",
            "Operation Theater",
            "Blood Bank",
        ),
        beds_real="264 beds incl. 38 ICU (2021); BPS block 100 beds incl. 30 ICU",
        source="verified",
    ),
    Site(
        key="nci",
        name="National Cancer Institute, AIIMS Jhajjar",
        geo="jhajjar",
        facility_type="Govt Medical College Hospitals",
        description=(
            "AIIMS second campus at Badsa, Jhajjar. 710-bed cancer hospital with "
            "radiation, medical and surgical oncology, onco-imaging, nuclear "
            "medicine and its own blood centre."
        ),
        address="Badsa village, Jhajjar, Haryana",
        pincode=124105,
        latitude=28.6060,
        longitude=76.6560,
        features=(
            "CT Scan Facility",
            "X-Ray Facility",
            "Operation Theater",
            "Blood Bank",
        ),
        beds_real="710 beds, 50 ICU",
        source="verified (PIN code and coordinates approximate)",
    ),
    Site(
        key="ballabgarh",
        name="CRHSP Ballabgarh (Centre for Community Medicine, AIIMS)",
        geo="faridabad",
        facility_type="Taluk Hospitals",
        description=(
            "Comprehensive Rural Health Services Project, run by AIIMS since 1965. "
            "Sub-district hospital with 24-hour emergency, obstetric and neonatal "
            "care that refers patients on to AIIMS New Delhi."
        ),
        address="Sub-District Hospital, Ballabgarh, Faridabad, Haryana",
        pincode=121004,
        latitude=28.3410,
        longitude=77.3240,
        features=("Maternity Care", "Neonatal Care", "X-Ray Facility"),
        beds_real="50-bed hospital plus PHCs at Dayalpur and Chhainsa (6 beds each)",
        source="verified (coordinates approximate)",
    ),
)

# Fictional distributors. Real procurement goes through AIIMS tenders and HLL's
# AMRIT outlets; the demo does not name real vendors.
SUPPLIERS = (
    "Yamuna Pharma Distributors",
    "Indraprastha Surgicals",
    "Northern Diagnostics Supply Co.",
)
