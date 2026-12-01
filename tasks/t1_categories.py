"""
Task 1 - Offence -> category mapping for SFPD incident_category (2022-2024).
Based on FBI NIBRS "crimes against" groups:
  * Persons  - force, threat or harm to a person
  * Property - taking or damaging property, no force against a person
  * Other    - crimes against society (drugs, weapons, warrants, traffic)
               and non-criminal reports (lost property, case closures, ...)

Judgement calls:
  * Robbery -> Persons: NIBRS says property, but it uses force against a person
  * Recovered Vehicle / Lost Property / Vehicle Misplaced / Impounded -> Other:
    records, not offences (the theft is already under Motor Vehicle Theft)
  * Suicide, Missing Person, Fire Report, Traffic Collision -> Other: not crimes
  * Anything unlisted (including null) -> Other
"""

PERSONS = [
    "Assault",
    "Homicide",
    "Rape",
    "Robbery",
    "Sex Offense",
    "Offences Against The Family And Children",
    "Human Trafficking (A), Commercial Sex Acts",
    "Human Trafficking (B), Involuntary Servitude",
    "Human Trafficking, Commercial Sex Acts",
]

PROPERTY = [
    "Larceny Theft",
    "Burglary",
    "Motor Vehicle Theft",
    "Motor Vehicle Theft?",
    "Malicious Mischief",
    "Vandalism",
    "Arson",
    "Stolen Property",
    "Fraud",
    "Forgery And Counterfeiting",
    "Embezzlement",
]

OTHER = [
    "Other Miscellaneous", "Other", "Other Offenses",
    "Recovered Vehicle", "Non-Criminal", "Lost Property", "Warrant",
    "Drug Offense", "Drug Violation", "Missing Person",
    "Suspicious Occ", "Suspicious", "Disorderly Conduct",
    "Miscellaneous Investigation", "Weapons Offense", "Weapons Offence",
    "Weapons Carrying Etc", "Traffic Violation Arrest", "Traffic Collision",
    "Case Closure", "Courtesy Report", "Fire Report", "Vehicle Impounded",
    "Vehicle Misplaced", "Prostitution", "Suicide", "Liquor Laws",
    "Gambling", "Civil Sidewalks",
]

CATEGORY_MAP = {**{k: "Persons" for k in PERSONS},
                **{k: "Property" for k in PROPERTY},
                **{k: "Other" for k in OTHER}}

DEFAULT_CATEGORY = "Other"
