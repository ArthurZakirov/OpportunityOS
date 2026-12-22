"""Conservative mandatory-field resolution, shared by preview and execution."""

import datetime
import re
from typing import TypedDict

from application_owners import require

START = "availability.startDatePolicy"
BASE = "compensation.expectations.byContext.job_applications"
SAFE = set(
    """
employment.employer.name employment.jobTitle person.givenName person.familyName person.name person.preferredName person.birthDate
contact.email contact.telephone.mobile identity.singleNationality identity.gender
professionalLinks.linkedin professionalLinks.github projectLink personalWebsite
languages.german languages.english address.streetAddress address.postalCode
address.addressLocality address.addressRegion address.addressCountry address.cityAndCountry
address.fullAddress education.university education.highestDocumentedDegree
residence.inGermany residence.outsideGermany preferences.relocation.destinations.Munich
preferences.relocation.destinations.MunichArea availability.noticePeriod.value
legal.workAuthorization.DE legal.workAuthorization.GB legal.visaSponsorshipNeeded.DE
preferences.travel.domesticBusinessTravelDE preferences.travel.dailyTravel
preferences.travel.generalWillingnessBinary preferences.travel.gradedWillingness
preferences.workMode.byCity.Munich.maximumOfficeDaysPerWeek
preferences.workMode.mandatoryDailyAttendance preferences.workMode.occasionalAttendance
preferences.otherJobsAtSameEmployer
""".split()
) | {START, BASE}


def normalize(s):
    return " ".join(s.strip().strip("*").split()).casefold()


def resolve(key, ref, shared, profile, today, lang):
    if key in {"employment.employer.name", "employment.jobTitle"}:
        current = [
            (e, r)
            for e in profile["employerHistory"]["employers"]
            for r in e["roles"]
            if r["status"] == "current"
        ]
        require(len(current) == 1)
        employer, role = current[0]
        require(role["relationship"] == "employee" and "cv" in role["sources"])
        require(shared["employment"]["employer"]["name"] in [employer["name"], *employer.get("aliases", [])])
        require(shared["employment"]["jobTitle"] == role["title"])
        return role["title"] if key == "employment.jobTitle" else employer["name"]
    if key == START:
        require("four calendar months" in profile["availability"]["startDatePolicy"])
        year, month = divmod(today.month - 1 + 4, 12)
        return datetime.date(today.year + year, month + 1, 1).isoformat()
    if key == BASE:
        (pay,) = [
            v
            for v in profile["compensation"]["expectations"]["byContext"]
            if v["context"] == "job_applications"
        ]
        require(pay["autoFill"] and pay["currency"] == "EUR")
        if pay["unit"] == "gross_annual":
            require(0 < pay["rangeMin"] <= pay["value"] <= pay["rangeMax"])
            return f"EUR {pay['value']} gross annual"
        require(pay["unit"] == "gross_annual_base")
        return f"EUR {pay['value']} gross annual base"
    value = shared if ref.split(".")[0] in {"person", "contact", "address", "education"} else profile
    for part in ref.split("."):
        value = value[part]
    if key in {"address.cityAndCountry", "address.fullAddress"}:
        city = value["addressLocality"]
        country = value["addressCountry"][lang]
        if key == "address.fullAddress":
            return f"{value['streetAddress']}, {value['postalCode']} {city}, {country}"
        return f"{city}, {value['addressRegion'][lang]}, {country}"
    if key.startswith("residence."):
        require(value["en"] == "Germany")
        value = key == "residence.inGermany"
    if isinstance(value, dict):
        value = value[lang]
    if isinstance(value, bool):
        return ("Ja" if value else "Nein") if lang == "de" else ("Yes" if value else "No")
    if key.startswith("languages."):
        return {
            "native": ("Native", "Muttersprache"),
            "professionally_fluent_spoken_and_written": (
                "Professionally fluent",
                "Verhandlungssicher in Wort und Schrift",
            ),
        }[value][lang == "de"]
    require(isinstance(value, (str, int, datetime.date)) and str(value).strip())
    return str(value)


def approved(shared, profile, policy, today, lang="en", country=""):
    require(lang in ("en", "de"))
    answers, aliases = {}, {}
    for rule in policy["fieldPolicies"]["items"]:
        key = rule["canonicalKey"]
        if key not in SAFE or rule.get("autoFill") is not True or rule["fieldClass"] != "confirmed":
            continue
        if key.startswith("legal.") and not key.endswith("." + country):
            continue
        if key.endswith("domesticBusinessTravelDE") and (lang != "de" or country != "DE"):
            continue
        try:
            answers[key] = resolve(key, rule["valueRef"], shared, profile, today, lang)
        except (ValueError, KeyError, TypeError):
            continue
        for label in rule["aliases"]:
            name = normalize(label)
            if name in {"land", "country"}:
                continue
            if aliases.setdefault(name, key) != key:
                aliases[name] = None
    return answers, aliases


def option(key, value, options):
    allowed = {normalize(value)}
    if key == "languages.english":
        allowed |= {
            "professional working proficiency",
            "full professional proficiency",
            "professionally fluent (spoken and written)",
        }
    elif key == "languages.german":
        allowed |= {"native speaker", "mother tongue", "muttersprachler"}
    matches = [s for s in options if normalize(s) in allowed]
    require(len(matches) == 1)
    return matches[0]


class AnnualPay(TypedDict):
    value: int
    rangeMin: int
    rangeMax: int


def _normalize_salary_label(label: str) -> str:
    amount = re.sub(r"(?<=\d)[., ](?=\d{3}\b)", "", label.casefold())
    amount = re.sub(r"eur|€|\s", "", amount).replace("–", "-")
    return re.sub(r"(?:peryear|/year|/yr|annually|perannum|p\.?a\.?|projahr|/jahr|jährlich)$", "", amount)


def salary_answer(pay: AnnualPay, kind: str, options: tuple[str, ...] = ()) -> str:
    if kind == "select-one":
        target = {str(pay["value"]), f"{pay['rangeMin']}-{pay['rangeMax']}"}
        matches = [label for label in options if _normalize_salary_label(label) in target]

        require(len(matches) == 1)
        return matches[0]
    if kind == "number":
        return str(pay["value"])
    require(kind in {"text", "textarea"})
    return f"EUR {pay['rangeMin']}–{pay['rangeMax']}"


def numeric(key, value, label):
    if key == BASE:
        require(re.fullmatch(r"annual base salary|bruttojahresgrundgehalt", normalize(label)))
        return value.split()[1]
    require(key.endswith(".maximumOfficeDaysPerWeek") and value.isdigit())
    return value
