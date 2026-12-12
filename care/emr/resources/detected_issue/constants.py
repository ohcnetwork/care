from enum import Enum


class DetectedIssueStatusOptions(str, Enum):
    draft = "draft"
    active = "active"
    inactive = "inactive"
    not_done = "not_done"
    entered_in_error = "entered_in_error"


class DetectedIssueSeverityOptions(str, Enum):
    high = "high"
    moderate = "moderate"
    low = "low"


class DetectedIssueMitigationStatusOptions(str, Enum):
    active = "active"
    entered_in_error = "entered_in_error"


class DetectedIssueCategoryOptions(str, Enum):
    """
    FHIR DetectedIssue category (http://hl7.org/fhir/ValueSet/detectedissue-category),
    codes from http://terminology.hl7.org/CodeSystem/v3-ActCode. The abstract
    grouping codes (prefixed with _, notSelectable in v3-ActCode) are left out.
    """

    FOOD = "FOOD"  # Food Interaction Alert
    TPROD = "TPROD"  # Therapeutic Product Alert
    DRG = "DRG"  # Drug Interaction Alert
    NHP = "NHP"  # Natural Health Product Alert
    NONRX = "NONRX"  # Non-Prescription Interaction Alert
    OBSA = "OBSA"  # Observation Alert
    AGE = "AGE"  # Age Alert
    ADALRT = "ADALRT"  # adult alert
    DOSEHINDA = "DOSEHINDA"  # High Dose for Age Alert
    DOSELINDA = "DOSELINDA"  # Low Dose for Age Alert
    GEALRT = "GEALRT"  # geriatric alert
    PEALRT = "PEALRT"  # pediatric alert
    COND = "COND"  # Condition Alert
    HGHT = "HGHT"
    LACT = "LACT"  # Lactation Alert
    PREG = "PREG"  # Pregnancy Alert
    WGHT = "WGHT"
    CREACT = "CREACT"  # common reaction alert
    GEN = "GEN"  # Genetic Alert
    GEND = "GEND"  # Gender Alert
    LAB = "LAB"  # Lab Alert
    REACT = "REACT"  # Reaction Alert
    ALGY = "ALGY"  # Allergy Alert
    INT = "INT"  # Intolerance Alert
    RREACT = "RREACT"  # Related Reaction Alert
    RALG = "RALG"  # Related Allergy Alert
    RAR = "RAR"  # Related Prior Reaction Alert
    RINT = "RINT"  # Related Intolerance Alert
    PREVINEF = "PREVINEF"  # previously ineffective
    COMPLY = "COMPLY"  # Compliance Alert
    DUPTHPY = "DUPTHPY"  # Duplicate Therapy Alert
    DUPTHPCLS = "DUPTHPCLS"  # duplicate therapeutic alass alert
    DUPTHPGEN = "DUPTHPGEN"  # duplicate generic alert
    ABUSE = "ABUSE"  # commonly abused/misused alert
    FRAUD = "FRAUD"  # potential fraud
    PLYDOC = "PLYDOC"  # Poly-orderer Alert
    PLYPHRM = "PLYPHRM"  # Poly-supplier Alert
    DACT = "DACT"  # drug action detected issue
    DOSE = "DOSE"  # Dosage problem
    DOSECOND = "DOSECOND"  # dosage-condition alert
    DOSEDUR = "DOSEDUR"  # Dose-Duration Alert
    DOSEDURH = "DOSEDURH"  # Dose-Duration High Alert
    DOSEDURHIND = "DOSEDURHIND"  # Dose-Duration High for Indication Alert
    DOSEDURL = "DOSEDURL"  # Dose-Duration Low Alert
    DOSEDURLIND = "DOSEDURLIND"  # Dose-Duration Low for Indication Alert
    DOSEH = "DOSEH"  # High Dose Alert
    DOSEHIND = "DOSEHIND"  # High Dose for Indication Alert
    DOSEHINDSA = "DOSEHINDSA"  # High Dose for Height/Surface Area Alert
    DOSEHINDW = "DOSEHINDW"  # High Dose for Weight Alert
    DOSEIVL = "DOSEIVL"  # Dose-Interval Alert
    DOSEIVLIND = "DOSEIVLIND"  # Dose-Interval for Indication Alert
    DOSEL = "DOSEL"  # Low Dose Alert
    DOSELIND = "DOSELIND"  # Low Dose for Indication Alert
    DOSELINDSA = "DOSELINDSA"  # Low Dose for Height/Surface Area Alert
    DOSELINDW = "DOSELINDW"  # Low Dose for Weight Alert
    MDOSE = "MDOSE"  # maximum dosage reached
    TIME = "TIME"  # timing detected issue
    ALRTENDLATE = "ALRTENDLATE"  # end too late alert
    ALRTSTRTLATE = "ALRTSTRTLATE"  # start too late alert
    ENDLATE = "ENDLATE"  # End Too Late Alert
    STRTLATE = "STRTLATE"  # Start Too Late Alert
    ALLDONE = "ALLDONE"  # already performed
    FULFIL = "FULFIL"  # fulfillment alert
    NOTACTN = "NOTACTN"  # no longer actionable
    NOTEQUIV = "NOTEQUIV"  # not equivalent alert
    NOTEQUIVGEN = "NOTEQUIVGEN"  # not generically equivalent alert
    NOTEQUIVTHER = "NOTEQUIVTHER"  # not therapeutically equivalent alert
    TIMING = "TIMING"  # event timing incorrect alert
    INTERVAL = "INTERVAL"  # outside requested time
    MINFREQ = "MINFREQ"  # too soon within frequency based on the usage
    HELD = "HELD"  # held/suspended alert
    TOOLATE = "TOOLATE"  # Refill Too Late Alert
    TOOSOON = "TOOSOON"  # Refill Too Soon Alert
    HISTORIC = "HISTORIC"  # record recorded as historical
    PATPREF = "PATPREF"  # violates stated preferences
    PATPREFALT = "PATPREFALT"  # violates stated preferences, alternate available
    CAREGAP = "CAREGAP"  # Caregap
    CODINGGAP = "CODINGGAP"  # Codinggap


class DetectedIssueResourceType(str, Enum):
    diagnostic_report = "diagnostic_report"
    observation = "observation"
    condition = "condition"
    allergy_intolerance = "allergy_intolerance"
    service_request = "service_request"
    specimen = "specimen"
    questionnaire_response = "questionnaire_response"
    file_upload = "file_upload"
    immunization = "immunization"
    medication_request = "medication_request"
