from typing import NamedTuple

from care.emr.resources.healthcare_service.spec import (
    HealthcareServiceInternalType,  # noqa: F401
)
from care.emr.resources.observation_definition.spec import (
    ObservationCategoryChoices,
)

# Coding constant

UCUM_ML = {
    "code": "mL",
    "system": "http://unitsofmeasure.org",
    "display": "milliliter",
}
UCUM_H = {
    "code": "h",
    "system": "http://unitsofmeasure.org",
    "display": "hours",
}
UCUM_G_DL = {
    "code": "g/dL",
    "system": "http://unitsofmeasure.org",
    "display": "gram per deciliter",
}
UCUM_D = {
    "code": "d",
    "system": "http://unitsofmeasure.org",
    "display": "days",
}
UCUM_PERCENT = {
    "code": "%",
    "system": "http://unitsofmeasure.org",
    "display": "percent",
}
UCUM_MILLION_PER_UL = {
    "code": "10*6/uL",
    "system": "http://unitsofmeasure.org",
    "display": "million per microliter",
}
UCUM_THOUSANDS_PER_UL = {
    "code": "10*3/uL",
    "system": "http://unitsofmeasure.org",
    "display": "Thousands Per MicroLiter",
}
UCUM_YEAR = {
    "code": "a",
    "system": "http://unitsofmeasure.org",
    "display": "year",
}

HL7_BLDV = {
    "code": "BLDV",
    "system": "http://terminology.hl7.org/CodeSystem/v2-0487",
    "display": "Blood venous",
}
HL7_SERUM = {
    "system": "http://terminology.hl7.org/CodeSystem/v2-0487",
    "code": "SER",
    "display": "Serum",
}
HL7_PLASMA = {
    "system": "http://terminology.hl7.org/CodeSystem/v2-0487",
    "code": "PLAS",
    "display": "Plasma",
}
HL7_UR = {
    "code": "UR",
    "system": "http://terminology.hl7.org/CodeSystem/v2-0487",
    "display": "Urine",
}

HL7_GREY_CAP = {
    "code": "grey",
    "system": "http://terminology.hl7.org/CodeSystem/container-cap",
    "display": "grey cap",
}
HL7_LAVENDER_CAP = {
    "code": "lavender",
    "system": "http://terminology.hl7.org/CodeSystem/container-cap",
    "display": "lavender cap",
}
HL7_YELLOW_CAP = {
    "code": "yellow",
    "system": "http://terminology.hl7.org/CodeSystem/container-cap",
    "display": "yellow cap",
}
HL7_LIGHT_BLUE_CAP = {
    "code": "light-blue",
    "system": "http://terminology.hl7.org/CodeSystem/container-cap",
    "display": "light blue cap",
}
HL7_DARK_YELLOW_CAP = {
    "code": "dark-yellow",
    "system": "http://terminology.hl7.org/CodeSystem/container-cap",
    "display": "dark yellow cap",
}

SNOMED_AFTER_FASTING = {
    "code": "726054005",
    "system": "http://snomed.info/sct",
    "display": "After fasting",
}
SNOMED_SAME_DAY_BEFORE = {
    "code": "47531000087108",
    "system": "http://snomed.info/sct",
    "display": "Same day but before procedure",
}
SNOMED_PUNCTURE = {
    "code": "129300006",
    "system": "http://snomed.info/sct",
    "display": "Puncture - action",
}
SNOMED_URINE_CLEAN_CATCH = {
    "code": "73416001",
    "system": "http://snomed.info/sct",
    "display": "Urine specimen collection, clean catch",
}
SNOMED_AUTOMATED_COUNT = {
    "code": "702659008",
    "system": "http://snomed.info/sct",
    "display": "Automated count",
}
SNOMED_URINE_DIPSTICK = {
    "code": "167226008",
    "system": "http://snomed.info/sct",
    "display": "Urine dipstick test",
}
SNOMED_CBC = {
    "code": "26604007",
    "system": "http://snomed.info/sct",
    "display": "Complete blood count",
}
SNOMED_FASTING_GLUCOSE = {
    "code": "271062006",
    "system": "http://snomed.info/sct",
    "display": "Fasting blood glucose measurement",
}
SNOMED_LIPID_PANEL = {
    "code": "16254007",
    "system": "http://snomed.info/sct",
    "display": "Lipid panel",
}
SNOMED_URINE_EVAL = {
    "code": "442564008",
    "system": "http://snomed.info/sct",
    "display": "Evaluation of urine specimen",
}
SNOMED_ORAL_TABLET = {
    "code": "421026006",
    "system": "http://snomed.info/sct",
    "display": "Oral tablet",
}
SNOMED_ORAL_ROUTE = {
    "code": "26643006",
    "system": "http://snomed.info/sct",
    "display": "Oral route",
}
SNOMED_AMOXICILLIN = {
    "code": "27658006",
    "system": "http://snomed.info/sct",
    "display": "Amoxicillin-containing product",
}
SNOMED_PARACETAMOL = {
    "code": "90332006",
    "system": "http://snomed.info/sct",
    "display": "Paracetamol-containing product",
}
SNOMED_IBUPROFEN = {
    "code": "38268001",
    "system": "http://snomed.info/sct",
    "display": "Ibuprofen-containing product",
}

LOINC_FASTING_GLUCOSE = {
    "code": "1558-6",
    "system": "http://loinc.org",
    "display": "Fasting glucose [Mass/volume] in Serum or Plasma",
}
LOINC_CBC_PANEL = {
    "code": "58410-2",
    "system": "http://loinc.org",
    "display": "CBC panel - Blood by Automated count",
}
LOINC_HEMOGLOBIN = {
    "code": "718-7",
    "system": "http://loinc.org",
    "display": "Hemoglobin",
}
LOINC_HEMATOCRIT = {
    "code": "4544-3",
    "system": "http://loinc.org",
    "display": "Hematocrit",
}
LOINC_ERYTHROCYTES = {
    "code": "789-8",
    "system": "http://loinc.org",
    "display": "Erythrocytes",
}
LOINC_PLATELETS = {
    "code": "777-3",
    "system": "http://loinc.org",
    "display": "Platelets",
}
LOINC_LIPID_PANEL = {
    "code": "24331-1",
    "system": "http://loinc.org",
    "display": "Lipid panel - Serum or Plasma",
}
LOINC_URINE = {
    "code": "24357-6",
    "system": "http://loinc.org",
    "display": "Urine",
}


def age_discount_conditions(minimum, maximum):
    return [
        {
            "metric": "patient_age",
            "operation": "in_range",
            "value": {"min": minimum, "max": maximum, "value_type": "years"},
        }
    ]


AGE_DISCOUNT_RULES = {
    "oldage": age_discount_conditions(60, 130),
    "child": age_discount_conditions(0, 17),
}

DEFAULT_PRICE_COMPONENTS = [
    {
        "code": {
            "code": "oldage",
            "system": "http://ohc.network/codes/monetary/discount",
            "display": "Old Age Discount",
        },
        "factor": 10.0,
        "conditions": AGE_DISCOUNT_RULES["oldage"],
        "monetary_component_type": "discount",
    },
]


def build_price_components(base_amount, extra=None, include_defaults=False):
    """Build a full price_components list from base amount + optional extras."""
    components = [{"amount": base_amount, "monetary_component_type": "base"}]
    if extra:
        components.extend(extra)
    if include_defaults:
        components.extend(DEFAULT_PRICE_COMPONENTS)
    return components


def make_range(label, *, low=None, high=None):
    r = {"interpretation": {"display": label}}
    if low is not None:
        r["min"] = low
    if high is not None:
        r["max"] = high
    return r


def simple_ranges(low_max, normal_max, high_min=None):
    high_min = high_min or normal_max
    return [
        {
            "conditions": [],
            "ranges": [
                make_range("Low", high=low_max),
                make_range("Normal", low=low_max, high=normal_max),
                make_range("High", low=high_min),
            ],
        }
    ]


def make_container(
    cap,
    capacity_ml,
    description,
    preparation,
    min_volume_ml,
    is_derived=False,
    preference="preferred",
    single_use=False,
):
    return {
        "cap": cap,
        "capacity": {"unit": UCUM_ML, "value": capacity_ml},
        "description": description,
        "preparation": preparation,
        "minimum_volume": {"quantity": {"unit": UCUM_ML, "value": min_volume_ml}},
    }


def make_type_tested(
    container,
    *,
    is_derived=False,
    preference="preferred",
    single_use=False,
    requirement,
    retention_unit,
    retention_value,
):
    return {
        "container": container,
        "is_derived": is_derived,
        "preference": preference,
        "single_use": single_use,
        "requirement": requirement,
        "retention_time": {"unit": retention_unit, "value": retention_value},
    }


class LabAnalyte(NamedTuple):
    """A reportable result with its UCUM unit, example reference interval and values."""

    code: str
    label: str
    unit: str
    low: float | None
    high: float | None
    values: tuple

    def coding(self):
        return {"system": "http://loinc.org", "code": self.code, "display": self.label}

    def unit_coding(self):
        return {
            "system": "http://unitsofmeasure.org",
            "code": self.unit,
            "display": self.unit,
        }


# A column of each panel represents the same synthetic sample. The red-cell
# measures and calculated LDL therefore remain consistent within each report.
CBC_ANALYTES = (
    LabAnalyte(
        "718-7", "Hemoglobin", "g/dL", 12, 17.5, (13.7, 11.6, 15.1, 14.2, 12.8, 10.8)
    ),
    LabAnalyte("4544-3", "Hematocrit", "%", 36, 52, (41, 35, 45, 43, 38, 33)),
    LabAnalyte(
        "789-8", "Erythrocytes", "10*6/uL", 4, 5.9, (4.6, 4.1, 5.0, 4.8, 4.3, 3.8)
    ),
    LabAnalyte(
        "6690-2", "Leukocytes", "10*3/uL", 4, 11, (6.9, 11.6, 7.1, 5.3, 8.2, 9.1)
    ),
    LabAnalyte(
        "777-3", "Platelets", "10*3/uL", 150, 450, (226, 281, 210, 189, 302, 327)
    ),
)
GLUCOSE_ANALYTES = (
    LabAnalyte(
        "1558-6", "Fasting blood glucose", "mg/dL", 70, 99, (91, 107, 118, 86, 95, 134)
    ),
)
LIPID_ANALYTES = (
    LabAnalyte(
        "2093-3",
        "Total cholesterol",
        "mg/dL",
        None,
        199,
        (178, 201, 218, 154, 192, 239),
    ),
    LabAnalyte(
        "2085-9", "HDL cholesterol", "mg/dL", 40, None, (51, 54, 48, 49, 61, 44)
    ),
    LabAnalyte(
        "2571-8", "Triglycerides", "mg/dL", None, 149, (105, 130, 170, 95, 140, 205)
    ),
    LabAnalyte(
        "13457-7",
        "Calculated LDL cholesterol",
        "mg/dL",
        None,
        99,
        (106, 121, 136, 86, 103, 154),
    ),
)
URINE_ANALYTES = (
    LabAnalyte(
        "5811-5",
        "Urine specific gravity",
        "1",
        1.005,
        1.030,
        (1.015, 1.020, 1.010, 1.025, 1.018, 1.013),
    ),
    LabAnalyte("5803-2", "Urine pH", "[pH]", 5, 8, (6, 6.5, 5.5, 7, 6, 5)),
    LabAnalyte("5799-2", "Urine leukocyte esterase", "", None, None, ("Negative",)),
    LabAnalyte("5802-4", "Urine nitrite", "", None, None, ("Negative",)),
    LabAnalyte("5794-3", "Urine blood", "", None, None, ("Negative",)),
    LabAnalyte(
        "20454-5",
        "Urine protein",
        "",
        None,
        None,
        ("Negative", "Negative", "Trace", "Negative", "Negative", "Negative"),
    ),
)
A1C_ANALYTES = (
    LabAnalyte("4548-4", "Hemoglobin A1c", "%", 4, 5.6, (5.4, 6.2, 7.1, 6.8, 5.5, 8.0)),
)
METABOLIC_ANALYTES = (
    LabAnalyte("2951-2", "Sodium", "mmol/L", 135, 145, (139, 137, 141, 134, 138, 140)),
    LabAnalyte(
        "2823-3", "Potassium", "mmol/L", 3.5, 5.1, (4.2, 4.4, 4.0, 3.4, 4.3, 4.8)
    ),
    LabAnalyte("2075-0", "Chloride", "mmol/L", 98, 107, (103, 101, 105, 98, 102, 106)),
    LabAnalyte(
        "2028-9", "Total carbon dioxide", "mmol/L", 22, 29, (25, 26, 24, 23, 25, 24)
    ),
    LabAnalyte("3094-0", "Urea nitrogen", "mg/dL", 7, 20, (13, 18, 14, 23, 12, 21)),
    LabAnalyte(
        "2160-0", "Creatinine", "mg/dL", 0.6, 1.3, (0.88, 1.04, 0.94, 1.39, 0.79, 1.19)
    ),
    LabAnalyte("2345-7", "Glucose", "mg/dL", 70, 140, (96, 111, 105, 129, 92, 142)),
    LabAnalyte(
        "17861-6", "Calcium", "mg/dL", 8.6, 10.2, (9.4, 9.1, 9.6, 8.8, 9.2, 9.3)
    ),
)
LAB_ANALYTES = {
    "Fasting Blood Glucose": GLUCOSE_ANALYTES,
    "Complete Blood Count (CBC) Panel": CBC_ANALYTES,
    "Lipid Panel": LIPID_ANALYTES,
    "Urinalysis": URINE_ANALYTES,
    "Hemoglobin A1c": A1C_ANALYTES,
    "Basic metabolic panel": METABOLIC_ANALYTES,
}


def analyte_definition(analyte):
    definition = {
        "code": analyte.coding(),
        "permitted_data_type": "string",
        "qualified_ranges": [],
    }
    if analyte.unit:
        definition.update(
            permitted_data_type="quantity",
            permitted_unit=analyte.unit_coding(),
            qualified_ranges=[
                {
                    "conditions": [],
                    "ranges": [
                        make_range("Normal", low=analyte.low, high=analyte.high)
                    ],
                }
            ],
        )
    return definition


def lab_observation(title, code, analytes, description):
    if len(analytes) == 1:
        clinical_fields = analyte_definition(analytes[0])
    else:
        clinical_fields = {
            "code": code,
            "permitted_data_type": "string",
            "qualified_ranges": [],
            "component": [analyte_definition(analyte) for analyte in analytes],
        }
    return {
        "title": title,
        "category": ObservationCategoryChoices.laboratory.value,
        "description": description,
        **clinical_fields,
    }


LAB_TESTS = [
    {
        "specimen": {
            "title": "Blood Glucose Test Specimen",
            "description": (
                "A venous blood specimen collected for the quantitative "
                "measurement of glucose concentration in blood."
            ),
            "type_collected": HL7_BLDV,
            "patient_preparation": [SNOMED_AFTER_FASTING],
            "collection": {"code": SNOMED_PUNCTURE},
            "type_tested": make_type_tested(
                make_container(
                    HL7_GREY_CAP,
                    5.0,
                    "Grey-top collection tube containing "
                    "sodium fluoride/potassium oxalate.",
                    "Label tube immediately after collection. "
                    "Invert gently 8-10 times to mix anticoagulant.",
                    2.0,
                ),
                is_derived=True,
                requirement=(
                    "Refrigerated (2-8°C). Specimen must be centrifuged and "
                    "plasma separated within 2 hours of collection."
                ),
                retention_unit=UCUM_H,
                retention_value=24,
            ),
        },
        "observation": lab_observation(
            "Fasting Blood Glucose",
            LOINC_FASTING_GLUCOSE,
            GLUCOSE_ANALYTES,
            "Fasting plasma glucose measurement.",
        ),
        "charge_item_definition": {
            "title": "Fasting Blood Glucose Test",
            "price_components": build_price_components(600.0, include_defaults=True),
            "description": (
                "Measures the concentration of glucose in plasma "
                "after 8-12 hours of fasting."
            ),
            "purpose": (
                "Measures the concentration of glucose in plasma "
                "after 8-12 hours of fasting."
            ),
        },
        "activity": {
            "title": "Fasting Blood Glucose",
            "code": SNOMED_FASTING_GLUCOSE,
            "description": (
                "Measures the concentration of glucose in plasma "
                "after 8-12 hours of fasting."
            ),
            "usage": (
                "Measures the concentration of glucose in plasma "
                "after 8-12 hours of fasting."
            ),
            "diagnostic_report_codes": [LOINC_FASTING_GLUCOSE],
        },
    },
    {
        "specimen": {
            "title": "CBC Blood Specimen",
            "description": (
                "Whole blood specimen collected via venipuncture "
                "for performing a Complete Blood Count (CBC) test."
            ),
            "type_collected": HL7_BLDV,
            "patient_preparation": [],
            "collection": {"code": SNOMED_PUNCTURE},
            "type_tested": make_type_tested(
                make_container(
                    HL7_LAVENDER_CAP,
                    3.0,
                    "Lavender-top EDTA whole blood tube",
                    "Invert gently 8-10 times immediately after "
                    "collection to mix with anticoagulant.",
                    3.0,
                ),
                single_use=True,
                requirement=(
                    "Collected in EDTA tube to prevent clotting.\n"
                    "Should be processed within 6 hours of collection."
                ),
                retention_unit=UCUM_H,
                retention_value=6,
            ),
        },
        "observation": lab_observation(
            "Complete Blood Count",
            LOINC_CBC_PANEL,
            CBC_ANALYTES,
            "Cell counts and red-cell measurements from venous whole blood.",
        ),
        "charge_item_definition": {
            "title": "Complete Blood Count (CBC) Test",
            "price_components": build_price_components(
                450.0,
                extra=[
                    {
                        "code": {
                            "code": "child",
                            "system": "http://ohc.network/codes/monetary/discount",
                            "display": "Child Discount",
                        },
                        "conditions": AGE_DISCOUNT_RULES["child"],
                        "factor": 5.0,
                        "monetary_component_type": "discount",
                    },
                ],
                include_defaults=True,
            ),
            "description": (
                "A Complete Blood Count (CBC) evaluates overall health "
                "status by measuring multiple blood components."
            ),
            "purpose": (
                "A Complete Blood Count (CBC) evaluates overall health "
                "status by measuring multiple blood components."
            ),
        },
        "activity": {
            "title": "Complete Blood Count (CBC) Panel",
            "code": SNOMED_CBC,
            "description": (
                "A Complete Blood Count (CBC) evaluates overall health "
                "status by measuring multiple blood components."
            ),
            "usage": (
                "Evaluates the overall health status by measuring "
                "multiple blood components."
            ),
            "diagnostic_report_codes": [LOINC_CBC_PANEL],
        },
    },
    {
        "specimen": {
            "title": "Lipid Panel Blood Specimen",
            "description": (
                "Venous blood specimen collected to evaluate cholesterol "
                "levels including total cholesterol, HDL, LDL, and triglycerides."
            ),
            "type_collected": HL7_BLDV,
            "patient_preparation": [SNOMED_AFTER_FASTING],
            "collection": {"code": SNOMED_PUNCTURE},
            "type_tested": make_type_tested(
                make_container(
                    HL7_DARK_YELLOW_CAP,
                    5.0,
                    "Serum separator tube (SST, Gold-top)",
                    "Invert tube gently 5-6 times. Let stand upright "
                    "for clotting. Centrifuge within 1 hour.",
                    2.0,
                ),
                single_use=True,
                is_derived=True,
                requirement=(
                    "Refrigerated (2-8°C). Allow blood to clot at room "
                    "temperature for 30 minutes."
                ),
                retention_unit=UCUM_D,
                retention_value=7,
            ),
        },
        "observation": lab_observation(
            "Lipid Panel Observation",
            LOINC_LIPID_PANEL,
            LIPID_ANALYTES,
            "Total, HDL and calculated LDL cholesterol with triglycerides.",
        ),
        "charge_item_definition": {
            "title": "Lipid Panel Test",
            "price_components": build_price_components(400.0, include_defaults=True),
            "derived_from_uri": "urn:chargeitem:lipid-panel",
            "description": (
                "Comprehensive blood test measuring cholesterol and "
                "triglyceride levels."
            ),
            "purpose": "Billing for lipid panel diagnostic service.",
        },
        "activity": {
            "title": "Lipid Panel",
            "code": SNOMED_LIPID_PANEL,
            "derived_from_uri": "urn:activity:lipid-panel",
            "description": (
                "A comprehensive blood test measuring cholesterol and "
                "triglyceride levels."
            ),
            "usage": (
                "A comprehensive blood test measuring cholesterol and "
                "triglyceride levels."
            ),
            "diagnostic_report_codes": [LOINC_LIPID_PANEL],
        },
    },
    {
        "specimen": {
            "title": "Urinalysis Specimen",
            "description": (
                "Midstream clean-catch urine specimen collected for "
                "analysis of physical, chemical, and microscopic properties."
            ),
            "type_collected": HL7_UR,
            "patient_preparation": [],
            "collection": {"code": SNOMED_URINE_CLEAN_CATCH},
            "type_tested": make_type_tested(
                make_container(
                    HL7_YELLOW_CAP,
                    100.0,
                    "Sterile urine collection container with screw cap.",
                    "Label container. Ensure tight seal to "
                    "avoid contamination or leakage.",
                    30.0,
                ),
                requirement=(
                    "Up to 24 hours refrigerated. Deliver to lab "
                    "within 2 hours of collection."
                ),
                retention_unit=UCUM_H,
                retention_value=2,
            ),
        },
        "observation": lab_observation(
            "Urinalysis Observation",
            LOINC_URINE,
            URINE_ANALYTES,
            "Urine dipstick for specific gravity, pH, protein, blood, nitrite and leukocyte esterase.",
        ),
        "charge_item_definition": {
            "title": "Urinalysis Test",
            "price_components": build_price_components(
                500.0,
                extra=[
                    {"amount": 15.55, "monetary_component_type": "discount"},
                ],
                include_defaults=True,
            ),
            "derived_from_uri": "urn:chargeitem:urinalysis",
            "description": (
                "Diagnostic test analyzing urine's physical, chemical, "
                "and microscopic properties."
            ),
            "purpose": "Billing for urinalysis diagnostic service.",
        },
        "activity": {
            "title": "Urinalysis",
            "code": SNOMED_URINE_EVAL,
            "description": (
                "A diagnostic test analyzing urine's physical, chemical, "
                "and microscopic properties."
            ),
            "usage": (
                "A diagnostic test analyzing urine's physical, chemical, "
                "and microscopic properties."
            ),
            "diagnostic_report_codes": [LOINC_URINE],
        },
    },
]


def routine_lab(
    title, code, analytes, tube_title, cap, specimen_label, specimen_type, price
):
    """Build a laboratory activity with its specimen, results and tariff."""
    derived = specimen_type in (HL7_PLASMA, HL7_SERUM)
    if cap == HL7_LIGHT_BLUE_CAP:
        container = make_container(
            cap,
            3,
            specimen_label,
            "Fill the citrate tube to its marked draw volume.",
            3,
        )
    else:
        container = make_container(cap, 5, specimen_label, "Label at collection.", 3)
    return {
        "specimen": {
            "title": tube_title,
            "description": specimen_label,
            "type_collected": HL7_BLDV if derived else specimen_type,
            "collection": {"code": SNOMED_PUNCTURE},
            "type_tested": make_type_tested(
                container,
                is_derived=derived,
                requirement=specimen_label,
                retention_unit=UCUM_H,
                retention_value=24,
            ),
        },
        "observation": lab_observation(title, code, analytes, title),
        "charge_item_definition": {
            "title": f"{title} test",
            "purpose": title,
            "price_components": build_price_components(price),
        },
        "activity": {
            "title": title,
            "code": code,
            "description": title,
            "usage": title,
            "diagnostic_report_codes": [code],
        },
    }


LAB_TESTS.extend(
    (
        routine_lab(
            "Hemoglobin A1c",
            A1C_ANALYTES[0].coding(),
            A1C_ANALYTES,
            "HbA1c whole blood",
            HL7_LAVENDER_CAP,
            "EDTA whole blood",
            HL7_BLDV,
            450,
        ),
        routine_lab(
            "Basic metabolic panel",
            {
                "code": "24321-2",
                "system": "http://loinc.org",
                "display": "Basic metabolic panel - Serum or Plasma",
            },
            METABOLIC_ANALYTES,
            "Metabolic panel serum",
            HL7_YELLOW_CAP,
            "Serum separator tube",
            HL7_SERUM,
            550,
        ),
    )
)


def stock_unit(code, display):
    return {"system": "http://unitsofmeasure.org", "code": code, "display": display}


def stock_snomed(code, display):
    return {"system": "http://snomed.info/sct", "code": code, "display": display}


def stock_ingredient(code, substance, amount, unit, per_unit):
    strength = {"value": amount, "unit": unit}
    return {
        "is_active": True,
        "substance": stock_snomed(code, substance),
        "strength": {
            "quantity": strength,
            "ratio": {
                "numerator": strength,
                "denominator": {"value": 1, "unit": per_unit},
            },
        },
    }


def stock_definition(form, route, *ingredients):
    return {
        "dosage_form": form,
        "intended_routes": [route],
        "ingredients": list(ingredients),
    }


def stock_item(
    key,
    name,
    *,
    unit,
    pack,
    pack_label,
    cost,
    price,
    manufacturer,
    storage,
    sku,
    alias,
    definition=None,
    code=None,
    kind="medication",
    opening=None,
):
    """One orderable unit, its purchasing pack and its optional original API lot."""
    categories = {
        "medication": "Medications",
        "consumable": "Consumables",
        "nutritional_product": "Nutrition",
    }
    title = opening["title"] if opening else name
    # The original four knowledge slugs are public and predate the strength in the title.
    slug = key if opening else f"demo-{key}"
    product_knowledge = {
        "name": name,
        "slug_value": slug,
        "alternate_identifier": sku,
        "product_type": kind,
        "base_unit": unit,
        "code": code,
        "names": [{"name_type": "alias", "name": alias}],
        "definitional": definition,
        "storage_guidelines": [
            {"note": storage, "stability_duration": {"unit": UCUM_YEAR, "value": 2}}
        ],
    }
    extras = {"purchase_price": cost, "standard_pack_size": pack}
    item = {
        "key": key,
        "category": categories[kind],
        "manufacturer": manufacturer,
        "pack_label": pack_label,
        "product_knowledge": product_knowledge,
        "charge_item_definition": {
            "title": title,
            "description": f"{name}. {pack_label}. Manufactured by {manufacturer}. Billed per {unit['display']}.",
            "price_components": build_price_components(price),
        },
        "product_extras": extras,
    }
    if opening:
        extras.update(
            batch={"lot_number": opening["lot"]}, expiration_date=opening["expiry"]
        )
        item["stock_quantity"] = opening["quantity"]
    return item


CAPSULE = stock_unit("{capsule}", "capsule")
SACHET = stock_unit("{sachet}", "sachet")
MILLIGRAM = stock_unit("mg", "mg")
GRAM = stock_unit("g", "g")
ACTUATION = stock_unit("{actuation}", "actuation")
BLISTER_STORAGE = (
    "Keep sealed in the original blister below 30 °C and protect from moisture."
)
SUPPLY_STORAGE = "Keep the unopened pack clean and dry, away from direct sunlight."
TABLET = stock_unit("{tbl}", "tablet")
ORAL_CAPSULE = stock_snomed("420692007", "Capsule")
GENERIC_MANUFACTURER = "Palmshore Generics"
SUPPLY_MANUFACTURER = "Willowbank Medical Supplies"

INVENTORY_ITEMS = [
    stock_item(
        "amoxicillin",
        "Amoxicillin 500 mg capsule",
        unit=CAPSULE,
        pack=10,
        pack_label="Blister strip of 10 capsules",
        cost="3.00",
        price=5,
        manufacturer=GENERIC_MANUFACTURER,
        storage=BLISTER_STORAGE,
        sku="AMX500-CAP",
        alias="Amoxycillin 500 mg",
        code=SNOMED_AMOXICILLIN,
        definition=stock_definition(
            ORAL_CAPSULE,
            SNOMED_ORAL_ROUTE,
            stock_ingredient("372687004", "Amoxicillin", 500, MILLIGRAM, CAPSULE),
        ),
        opening={
            "title": "Amoxicillin 500mg Capsule",
            "lot": "AMX-2026-001",
            "expiry": "2027-12-31T00:00:00Z",
            "quantity": 20,
        },
    ),
    stock_item(
        "paracetamol",
        "Paracetamol 500 mg tablet",
        unit=TABLET,
        pack=10,
        pack_label="Blister strip of 10 tablets",
        cost="1.20",
        price=2,
        manufacturer=GENERIC_MANUFACTURER,
        storage=BLISTER_STORAGE,
        sku="PCM500-TAB",
        alias="Acetaminophen 500 mg",
        code=SNOMED_PARACETAMOL,
        definition=stock_definition(
            SNOMED_ORAL_TABLET,
            SNOMED_ORAL_ROUTE,
            stock_ingredient("387517004", "Paracetamol", 500, MILLIGRAM, TABLET),
        ),
        opening={
            "title": "Paracetamol 500mg Tablet",
            "lot": "PCM-2026-014",
            "expiry": "2028-06-30T00:00:00Z",
            "quantity": 50,
        },
    ),
    stock_item(
        "ibuprofen",
        "Ibuprofen 400 mg tablet",
        unit=TABLET,
        pack=10,
        pack_label="Blister strip of 10 tablets",
        cost="1.80",
        price=3,
        manufacturer=GENERIC_MANUFACTURER,
        storage=BLISTER_STORAGE,
        sku="IBU400-TAB",
        alias="Ibuprofen 0.4 g",
        code=SNOMED_IBUPROFEN,
        definition=stock_definition(
            SNOMED_ORAL_TABLET,
            SNOMED_ORAL_ROUTE,
            stock_ingredient("387207008", "Ibuprofen", 400, MILLIGRAM, TABLET),
        ),
        opening={
            "title": "Ibuprofen 400mg Tablet",
            "lot": "IBU-2026-007",
            "expiry": "2027-09-30T00:00:00Z",
            "quantity": 30,
        },
    ),
    stock_item(
        "gloves",
        "Nitrile examination gloves, medium",
        kind="consumable",
        unit=stock_unit("{pair}", "pair"),
        pack=50,
        pack_label="Box of 100 gloves (50 pairs)",
        cost="3.00",
        price=5,
        manufacturer=SUPPLY_MANUFACTURER,
        storage=SUPPLY_STORAGE,
        sku="GLV-M-NIT",
        alias="Powder-free medium exam gloves",
        code=stock_snomed(
            "462829003", "Nitrile examination/treatment glove, non-powdered"
        ),
        opening={
            "title": "Pair of Gloves",
            "lot": "GLV-2026-022",
            "expiry": "2029-01-31T00:00:00Z",
            "quantity": 15,
        },
    ),
    stock_item(
        "ors",
        "Oral rehydration salts 20.5 g sachet",
        unit=SACHET,
        pack=20,
        pack_label="Carton of 20 individual sachets",
        cost="8.00",
        price=12,
        manufacturer="Riverplain Formulations",
        storage="Keep foil sachets sealed and dry.",
        sku="ORS20-SAC",
        alias="Reduced-osmolarity ORS powder",
        definition=stock_definition(
            stock_snomed("385026009", "Powder for oral solution"),
            SNOMED_ORAL_ROUTE,
            stock_ingredient("67079006", "Glucose", 13.5, GRAM, SACHET),
            stock_ingredient("387390002", "Sodium chloride", 2.6, GRAM, SACHET),
            stock_ingredient("8631001", "Potassium chloride", 1.5, GRAM, SACHET),
            stock_ingredient(
                "726007006", "Sodium citrate dihydrate", 2.9, GRAM, SACHET
            ),
        ),
    ),
    stock_item(
        "saline",
        "Sodium chloride 0.9% nasal spray, 10 mL",
        unit=stock_unit("{bottle}", "bottle"),
        pack=12,
        pack_label="Carton of twelve 10 mL pump bottles",
        cost="24.00",
        price=38,
        manufacturer="Riverplain Formulations",
        storage="Store upright at room temperature with the cap fitted.",
        sku="NACL09-NAS",
        alias="Isotonic saline nasal spray",
        code=stock_snomed("70379000", "Sodium chloride-containing product"),
        definition=stock_definition(
            stock_snomed("385158002", "Nasal solution spray"),
            stock_snomed("46713006", "Nasal route"),
            stock_ingredient("387390002", "Sodium chloride", 9, MILLIGRAM, UCUM_ML),
        ),
    ),
    stock_item(
        "metformin",
        "Metformin 500 mg tablet",
        unit=TABLET,
        pack=15,
        pack_label="Blister strip of 15 immediate-release tablets",
        cost="1.25",
        price=2.5,
        manufacturer=GENERIC_MANUFACTURER,
        storage=BLISTER_STORAGE,
        sku="MET500-IR",
        alias="Metformin immediate release 500 mg",
        code=stock_snomed("109081006", "Metformin-containing product"),
        definition=stock_definition(
            SNOMED_ORAL_TABLET,
            SNOMED_ORAL_ROUTE,
            stock_ingredient("372567009", "Metformin", 500, MILLIGRAM, TABLET),
        ),
    ),
    stock_item(
        "amlodipine",
        "Amlodipine 5 mg tablet",
        unit=TABLET,
        pack=10,
        pack_label="Blister strip of 10 tablets",
        cost="1.40",
        price=2.5,
        manufacturer=GENERIC_MANUFACTURER,
        storage=BLISTER_STORAGE,
        sku="AML5-TAB",
        alias="Amlodipine besilate, equivalent to 5 mg amlodipine",
        code=stock_snomed("108537001", "Amlodipine-containing product"),
        definition=stock_definition(
            SNOMED_ORAL_TABLET,
            SNOMED_ORAL_ROUTE,
            stock_ingredient("386864001", "Amlodipine", 5, MILLIGRAM, TABLET),
        ),
    ),
    stock_item(
        "salbutamol",
        "Salbutamol 100 micrograms/actuation inhaler",
        unit=stock_unit("{inhaler}", "inhaler"),
        pack=1,
        pack_label="One 200-actuation metered-dose inhaler",
        cost="82.00",
        price=115,
        manufacturer="Riverplain Formulations",
        storage="Keep capped and away from heat and direct sunlight.",
        sku="SAL100-MDI",
        alias="Albuterol 100 mcg metered-dose inhaler",
        code=stock_snomed("91143003", "Salbutamol-containing product"),
        definition=stock_definition(
            stock_snomed("385205001", "Pressurised suspension for inhalation"),
            stock_snomed("447694001", "Respiratory tract route"),
            stock_ingredient(
                "372897005",
                "Salbutamol",
                100,
                stock_unit("ug", "micrograms"),
                ACTUATION,
            ),
        ),
    ),
    stock_item(
        "adhesive",
        "Hypoallergenic paper tape, 2.5 cm x 9 m",
        kind="consumable",
        unit=stock_unit("{roll}", "roll"),
        pack=12,
        pack_label="Box of 12 individually wrapped rolls",
        cost="18.00",
        price=28,
        manufacturer=SUPPLY_MANUFACTURER,
        storage=SUPPLY_STORAGE,
        sku="TAPE25-PAP",
        alias="Microporous dressing tape",
    ),
    stock_item(
        "dressings",
        "Sterile woven gauze swabs, 10 x 10 cm",
        kind="consumable",
        unit=stock_unit("{pack}", "pouch"),
        pack=10,
        pack_label="Box of 10 sealed two-swab pouches",
        cost="9.00",
        price=14,
        manufacturer=SUPPLY_MANUFACTURER,
        storage=SUPPLY_STORAGE,
        sku="GAZ1010-2",
        alias="Two-swab sterile gauze dressing",
        code=stock_snomed("466875008", "Woven gauze pad, sterile"),
    ),
    stock_item(
        "sample-cup",
        "Sterile specimen container, 60 mL",
        kind="consumable",
        unit=stock_unit("{container}", "container"),
        pack=50,
        pack_label="Case of 50 individually wrapped screw-cap containers",
        cost="4.00",
        price=6,
        manufacturer=SUPPLY_MANUFACTURER,
        storage=SUPPLY_STORAGE,
        sku="CUP60-STR",
        alias="Sterile urine collection pot",
    ),
    stock_item(
        "nutrition",
        "Vanilla oral nutrition supplement, 40 g",
        kind="nutritional_product",
        unit=SACHET,
        pack=12,
        pack_label="Carton of 12 single-serve sachets",
        cost="22.00",
        price=32,
        manufacturer="Greenbank Clinical Nutrition",
        storage="Keep foil sachets sealed in a cool, dry place.",
        sku="ONS40-VAN",
        alias="Vanilla nutrition powder sachet",
    ),
]


MANAGING_ORG_USERS = [
    # action: "create" creates a new user and assigns the role
    # action: "assign" looks up an existing user and assigns the role
    {"action": "create", "username": "care-role-admin", "role": "Admin"},
    {"action": "create", "username": "care-role-manager", "role": "Manager"},
    {"action": "create", "username": "care-role-member", "role": "Member"},
    {"action": "assign", "username": "care-admin", "role": "Admin"},
    {"action": "assign", "username": "admin", "role": "Admin"},
    {"action": "assign", "username": "care-doctor", "role": "Manager"},
]

FACILITY_DEPARTMENTS = [
    "General Medicine",
    "Emergency",
    "Laboratory",
    "Pharmacy",
    "Cardiology",
    "Neurology",
    "Orthopedics",
    "Pediatrics",
    "Obstetrics & Gynecology",
    "Dermatology",
    "Ophthalmology",
    "ENT",
    "Radiology",
    "Oncology",
    "Psychiatry",
    "Nephrology",
    "Pulmonology",
    "Gastroenterology",
    "Urology",
    "Endocrinology",
]

# Default availability: Mon-Sun 09:30-18:30, 18-minute appointment slots, 3 tokens per slot
DEFAULT_AVAILABILITY = {
    "name": "Default Availability",
    "slot_type": "appointment",
    "slot_size_in_minutes": 18,
    "tokens_per_slot": 3,
    "reason": "",
    "availability": [
        {"day_of_week": day, "start_time": "09:30", "end_time": "18:30"}
        for day in range(7)
    ],
}


# Further routine investigations ordered from the wards and specialty clinics.
LFT_ANALYTES = (
    LabAnalyte(
        "1975-2", "Total bilirubin", "mg/dL", 0.2, 1.2, (0.7, 0.9, 0.6, 1.4, 0.8, 1.0)
    ),
    LabAnalyte(
        "1742-6", "Alanine aminotransferase", "U/L", 7, 56, (24, 38, 31, 72, 22, 45)
    ),
    LabAnalyte(
        "1920-8", "Aspartate aminotransferase", "U/L", 10, 40, (22, 31, 27, 58, 19, 36)
    ),
    LabAnalyte(
        "6768-6", "Alkaline phosphatase", "U/L", 44, 147, (78, 96, 84, 132, 69, 110)
    ),
    LabAnalyte("1751-7", "Albumin", "g/dL", 3.5, 5.0, (4.2, 4.0, 4.4, 3.6, 4.3, 3.9)),
)
TSH_ANALYTES = (
    LabAnalyte(
        "3016-3",
        "Thyroid stimulating hormone",
        "m[IU]/L",
        0.4,
        4.0,
        (2.1, 3.4, 5.8, 1.6, 2.9, 7.2),
    ),
)
CRP_ANALYTES = (
    LabAnalyte("1988-5", "C-reactive protein", "mg/L", 0, 5, (3, 12, 4, 28, 2, 8)),
)
DENGUE_ANALYTES = (
    LabAnalyte(
        "75377-2",
        "Dengue virus NS1 antigen",
        "",
        None,
        None,
        ("Negative", "Negative", "Positive", "Negative", "Negative", "Negative"),
    ),
)
TROPONIN_ANALYTES = (
    LabAnalyte(
        "89579-7",
        "Troponin I, high sensitivity",
        "ng/L",
        0,
        14,
        (6, 9, 4, 18, 7, 11),
    ),
)
COAGULATION_ANALYTES = (
    LabAnalyte(
        "5902-2",
        "Prothrombin time",
        "s",
        11,
        13.5,
        (12.1, 12.8, 11.9, 13.9, 12.4, 12.0),
    ),
    LabAnalyte(
        "6301-6", "INR ratio", "{INR}", 0.8, 1.2, (1.0, 1.1, 1.0, 1.3, 1.0, 1.0)
    ),
)
ESR_ANALYTES = (
    LabAnalyte(
        "4537-7",
        "Erythrocyte sedimentation rate",
        "mm/h",
        0,
        20,
        (12, 18, 9, 34, 14, 22),
    ),
)
SERUM_TUBE = (HL7_YELLOW_CAP, "Serum separator tube", HL7_SERUM)
EDTA_TUBE = (HL7_LAVENDER_CAP, "EDTA whole blood", HL7_BLDV)
ADDITIONAL_LABS = (
    (
        "Liver function panel",
        {
            "code": "24325-3",
            "system": "http://loinc.org",
            "display": "Hepatic function 2000 panel - Serum or Plasma",
        },
        LFT_ANALYTES,
        "Liver function serum",
        SERUM_TUBE,
        600,
    ),
    (
        "Thyroid stimulating hormone",
        TSH_ANALYTES[0].coding(),
        TSH_ANALYTES,
        "Thyroid function serum",
        SERUM_TUBE,
        350,
    ),
    (
        "C-reactive protein",
        CRP_ANALYTES[0].coding(),
        CRP_ANALYTES,
        "CRP serum",
        SERUM_TUBE,
        400,
    ),
    (
        "Dengue NS1 antigen",
        DENGUE_ANALYTES[0].coding(),
        DENGUE_ANALYTES,
        "Dengue rapid test serum",
        SERUM_TUBE,
        650,
    ),
    (
        "Troponin I, high sensitivity",
        TROPONIN_ANALYTES[0].coding(),
        TROPONIN_ANALYTES,
        "Cardiac marker serum",
        SERUM_TUBE,
        900,
    ),
    (
        "Prothrombin time and INR",
        COAGULATION_ANALYTES[0].coding(),
        COAGULATION_ANALYTES,
        "Coagulation citrate plasma",
        (HL7_LIGHT_BLUE_CAP, "Sodium citrate plasma", HL7_PLASMA),
        380,
    ),
    (
        "Erythrocyte sedimentation rate",
        ESR_ANALYTES[0].coding(),
        ESR_ANALYTES,
        "ESR whole blood",
        EDTA_TUBE,
        150,
    ),
)
for _title, _code, _analytes, _tube, (
    _cap,
    _label,
    _specimen,
), _price in ADDITIONAL_LABS:
    LAB_ANALYTES[_title] = _analytes
    LAB_TESTS.append(
        routine_lab(_title, _code, _analytes, _tube, _cap, _label, _specimen, _price)
    )

SNOMED_IV_ROUTE = stock_snomed("47625008", "Intravenous route")
SNOMED_SUBCUTANEOUS_ROUTE = stock_snomed("34206005", "Subcutaneous route")
SNOMED_RESPIRATORY_ROUTE = stock_snomed("447694001", "Respiratory tract route")
INJECTION_STORAGE = "Store below 25 °C in the outer carton. Do not freeze."
VIAL = stock_unit("{vial}", "vial")


def oral_medicine(key, substance, strength, sku, product, ingredient, **options):
    """A generic tablet or capsule with one active ingredient, sold by the unit."""
    capsule = options.pop("capsule", False)
    unit = CAPSULE if capsule else TABLET
    amount, measure = strength
    pack = options.pop("pack", 10)
    return stock_item(
        key,
        f"{substance} {amount:g} {measure['display']} {unit['display']}",
        unit=unit,
        pack=pack,
        pack_label=f"Blister strip of {pack} {unit['display']}s",
        manufacturer=GENERIC_MANUFACTURER,
        storage=BLISTER_STORAGE,
        sku=sku,
        alias=options.pop("alias", f"{substance} {amount:g}{measure['code']}"),
        code=stock_snomed(product, f"{substance}-containing product"),
        definition=stock_definition(
            ORAL_CAPSULE if capsule else SNOMED_ORAL_TABLET,
            SNOMED_ORAL_ROUTE,
            stock_ingredient(ingredient, substance, amount, measure, unit),
        ),
        **options,
    )


def ward_supply(key, name, unit, pack, pack_label, cost, price, sku, alias):
    return stock_item(
        key,
        name,
        kind="consumable",
        unit=stock_unit(*unit),
        pack=pack,
        pack_label=pack_label,
        cost=cost,
        price=price,
        manufacturer=SUPPLY_MANUFACTURER,
        storage=SUPPLY_STORAGE,
        sku=sku,
        alias=alias,
    )


MICROGRAM = stock_unit("ug", "microgram")
INVENTORY_ITEMS.extend(
    (
        oral_medicine(
            "azithromycin",
            "Azithromycin",
            (500, MILLIGRAM),
            "AZI500-TAB",
            "96034006",
            "387531004",
            pack=3,
            cost="18.00",
            price=24,
        ),
        stock_item(
            "amoxiclav",
            "Amoxicillin 500 mg + clavulanic acid 125 mg tablet",
            unit=TABLET,
            pack=10,
            pack_label="Blister strip of 10 tablets",
            cost="14.00",
            price=20,
            manufacturer=GENERIC_MANUFACTURER,
            storage=BLISTER_STORAGE,
            sku="AMC625-TAB",
            alias="Co-amoxiclav 625 mg",
            code=stock_snomed(
                "734844004", "Amoxicillin- and clavulanic acid-containing product"
            ),
            definition=stock_definition(
                SNOMED_ORAL_TABLET,
                SNOMED_ORAL_ROUTE,
                stock_ingredient("372687004", "Amoxicillin", 500, MILLIGRAM, TABLET),
                stock_ingredient(
                    "395939008", "Clavulanic acid", 125, MILLIGRAM, TABLET
                ),
            ),
        ),
        oral_medicine(
            "cetirizine",
            "Cetirizine",
            (10, MILLIGRAM),
            "CET10-TAB",
            "108655000",
            "372523007",
            cost="1.10",
            price=2,
        ),
        oral_medicine(
            "pantoprazole",
            "Pantoprazole",
            (40, MILLIGRAM),
            "PAN40-TAB",
            "317317009",
            "395821003",
            pack=15,
            cost="3.20",
            price=5.5,
        ),
        oral_medicine(
            "ondansetron",
            "Ondansetron",
            (4, MILLIGRAM),
            "OND4-TAB",
            "108418007",
            "372487007",
            cost="2.40",
            price=4,
        ),
        oral_medicine(
            "atorvastatin",
            "Atorvastatin",
            (10, MILLIGRAM),
            "ATV10-TAB",
            "108600003",
            "373444002",
            cost="2.80",
            price=5,
        ),
        oral_medicine(
            "levothyroxine",
            "Levothyroxine",
            (50, MICROGRAM),
            "LEV50-TAB",
            "768532006",
            "126202002",
            pack=30,
            cost="1.00",
            price=1.8,
            alias="Thyroxine sodium 50 mcg",
        ),
        oral_medicine(
            "telmisartan",
            "Telmisartan",
            (40, MILLIGRAM),
            "TEL40-TAB",
            "129487008",
            "387069000",
            cost="3.50",
            price=6,
        ),
        oral_medicine(
            "losartan",
            "Losartan",
            (50, MILLIGRAM),
            "LOS50-TAB",
            "96309000",
            "373567002",
            cost="2.60",
            price=4.5,
        ),
        oral_medicine(
            "aspirin",
            "Aspirin",
            (75, MILLIGRAM),
            "ASP75-TAB",
            "7947003",
            "387458008",
            pack=14,
            cost="0.40",
            price=0.8,
            alias="Low-dose acetylsalicylic acid",
        ),
        oral_medicine(
            "clopidogrel",
            "Clopidogrel",
            (75, MILLIGRAM),
            "CLO75-TAB",
            "108979001",
            "386952008",
            cost="3.00",
            price=5.2,
        ),
        oral_medicine(
            "furosemide",
            "Furosemide",
            (40, MILLIGRAM),
            "FUR40-TAB",
            "81609008",
            "387475002",
            cost="0.60",
            price=1.2,
            alias="Frusemide 40 mg",
        ),
        oral_medicine(
            "nitrofurantoin",
            "Nitrofurantoin",
            (100, MILLIGRAM),
            "NIT100-CAP",
            "85343003",
            "373543005",
            capsule=True,
            cost="5.50",
            price=8.5,
        ),
        oral_medicine(
            "sumatriptan",
            "Sumatriptan",
            (50, MILLIGRAM),
            "SUM50-TAB",
            "322822007",
            "395892000",
            pack=2,
            cost="22.00",
            price=32,
        ),
        oral_medicine(
            "ferrous-sulfate",
            "Ferrous sulfate",
            (200, MILLIGRAM),
            "FES200-TAB",
            "71724000",
            "387402000",
            cost="0.50",
            price=1,
            alias="Iron tablets 200 mg",
        ),
        oral_medicine(
            "prednisolone",
            "Prednisolone",
            (10, MILLIGRAM),
            "PRD10-TAB",
            "52388000",
            "116601002",
            cost="1.00",
            price=1.8,
        ),
        stock_item(
            "ceftriaxone",
            "Ceftriaxone 1 g powder for injection",
            unit=VIAL,
            pack=10,
            pack_label="Carton of 10 single-dose vials",
            cost="38.00",
            price=58,
            manufacturer=GENERIC_MANUFACTURER,
            storage=INJECTION_STORAGE,
            sku="CEF1G-INJ",
            alias="Ceftriaxone sodium 1 g vial",
            code=stock_snomed("19841008", "Ceftriaxone-containing product"),
            definition=stock_definition(
                stock_snomed("385223009", "Powder for solution for injection"),
                SNOMED_IV_ROUTE,
                stock_ingredient("372670001", "Ceftriaxone", 1, GRAM, VIAL),
            ),
        ),
        stock_item(
            "saline-infusion",
            "Sodium chloride 0.9% infusion, 500 mL",
            unit=stock_unit("{bottle}", "bottle"),
            pack=20,
            pack_label="Carton of twenty 500 mL bottles",
            cost="28.00",
            price=42,
            manufacturer="Riverplain Formulations",
            storage="Store below 30 °C. Use only if the solution is clear.",
            sku="NS500-INF",
            alias="Normal saline 500 mL",
            code=stock_snomed("70379000", "Sodium chloride-containing product"),
            definition=stock_definition(
                stock_snomed("385229008", "Solution for infusion"),
                SNOMED_IV_ROUTE,
                stock_ingredient("387390002", "Sodium chloride", 9, MILLIGRAM, UCUM_ML),
            ),
        ),
        stock_item(
            "enoxaparin",
            "Enoxaparin 40 mg/0.4 mL prefilled syringe",
            unit=stock_unit("{syringe}", "syringe"),
            pack=2,
            pack_label="Pack of two prefilled syringes",
            cost="210.00",
            price=290,
            manufacturer="Riverplain Formulations",
            storage=INJECTION_STORAGE,
            sku="ENX40-PFS",
            alias="Low molecular weight heparin 40 mg",
            code=stock_snomed("108984007", "Enoxaparin-containing product"),
            definition=stock_definition(
                stock_snomed("385219001", "Solution for injection"),
                SNOMED_SUBCUTANEOUS_ROUTE,
                stock_ingredient(
                    "108983001",
                    "Enoxaparin sodium",
                    40,
                    MILLIGRAM,
                    stock_unit("{syringe}", "syringe"),
                ),
            ),
        ),
        stock_item(
            "insulin-regular",
            "Human regular insulin 100 units/mL, 10 mL vial",
            unit=VIAL,
            pack=1,
            pack_label="One 10 mL multidose vial",
            cost="140.00",
            price=185,
            manufacturer="Riverplain Formulations",
            storage="Refrigerate at 2 °C to 8 °C. Do not freeze.",
            sku="INSR-10ML",
            alias="Soluble insulin",
            code=stock_snomed("417423002", "Human regular insulin-containing product"),
        ),
        stock_item(
            "budesonide",
            "Budesonide 200 micrograms/actuation inhaler",
            unit=stock_unit("{inhaler}", "inhaler"),
            pack=1,
            pack_label="One 200-actuation metered-dose inhaler",
            cost="165.00",
            price=220,
            manufacturer="Riverplain Formulations",
            storage="Keep capped and away from heat and direct sunlight.",
            sku="BUD200-MDI",
            alias="Preventer steroid inhaler",
            code=stock_snomed("108622005", "Budesonide-containing product"),
            definition=stock_definition(
                stock_snomed("385205001", "Pressurised suspension for inhalation"),
                SNOMED_RESPIRATORY_ROUTE,
                stock_ingredient("395726003", "Budesonide", 200, MICROGRAM, ACTUATION),
            ),
        ),
        ward_supply(
            "iv-cannula",
            "IV cannula 20G with injection port",
            ("{each}", "piece"),
            50,
            "Box of 50 sterile cannulas",
            "14.00",
            24,
            "IVC20G",
            "Pink peripheral venous cannula",
        ),
        ward_supply(
            "syringe",
            "Disposable syringe 5 mL with needle",
            ("{each}", "piece"),
            100,
            "Box of 100 sterile syringes",
            "2.20",
            4,
            "SYR5ML",
            "5 mL hypodermic syringe",
        ),
        ward_supply(
            "infusion-set",
            "IV infusion set, vented",
            ("{each}", "piece"),
            25,
            "Carton of 25 sterile sets",
            "16.00",
            26,
            "IVSET-V",
            "Drip set",
        ),
        ward_supply(
            "face-mask",
            "Three-ply surgical face mask",
            ("{each}", "piece"),
            50,
            "Box of 50 masks",
            "1.50",
            3,
            "MASK-3PLY",
            "Ear-loop procedure mask",
        ),
        ward_supply(
            "glucose-strips",
            "Blood glucose test strips",
            ("{strip}", "strip"),
            50,
            "Vial of 50 strips",
            "9.00",
            14,
            "GLU-STRIP",
            "Glucometer strips",
        ),
    )
)
