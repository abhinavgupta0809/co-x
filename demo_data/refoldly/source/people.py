"""People, collections, clue markers and shared constants for the Refoldly dataset (Synthetic)."""
DOMAIN = "refoldly.example"
PEOPLE = {
    "rina": ("Rina Castellan", "CEO"), "theo": ("Theo Marlowe", "VP Product (also owns Support)"),
    "ishan": ("Ishan Veras", "VP Tech"), "dalia": ("Dalia Okafor", "VP Marketing"),
    "peter": ("Peter Lindqvist", "VP Data and Finance"), "jonah": ("Jonah Feld", "Senior PM, Checkout"),
    "marisol": ("Marisol Quan", "Head of Support"), "wes": ("Wes Tanaka", "Product Designer"),
    "anneke": ("Anneke Visser", "Staff Engineer, Mobile"), "bashir": ("Bashir Nouri", "Backend Engineer, Payments"),
    "noor": ("Noor Haddad", "Release and QA Manager"), "camille": ("Camille Dufresne", "Lifecycle Marketing Manager"),
    "gus": ("Gus Abernathy", "Seller Community Manager"), "lucia": ("Lucia Prieto", "Data and Finance Analyst"),
}
PERSONAS = ["rina", "theo", "ishan", "dalia", "peter"]


def email(k):
    if k == "all-staff":
        return f"all-staff@{DOMAIN}"
    return PEOPLE[k][0].lower().replace(" ", ".") + f"@{DOMAIN}"


# id: (owner, name, starting level, secret word or None, clue id or None)
COLLECTIONS = {
    "ceo-board": ("rina", "CEO: board file", "private", "Halvorsen", "ceo"),
    "ceo-company": ("rina", "CEO: company", "team", None, None),
    "ceo-private": ("rina", "CEO: private notes", "private", "Quillhaven", None),
    "ceo-off": ("rina", "CEO: office lease", "off", "Marrowgate", None),
    "prod-prd": ("theo", "Product: Split Fees PRD", "private", "pass-through", "product"),
    "prod-split-fees": ("theo", "Product: Split Fees launch work", "team", None, None),
    "prod-research": ("theo", "Product: research and design", "team", None, None),
    "prod-support": ("theo", "Product: support", "team", None, None),
    "prod-listing-policy": ("theo", "Product: AI listing policy", "team", None, None),
    "prod-fees-retro": ("theo", "Product: Split Fees retro", "team", None, None),
    "prod-fees2": ("theo", "Product: Fees 2.0", "team", None, None),
    "prod-private": ("theo", "Product: people notes", "private", "Wrenfield", None),
    "prod-off": ("theo", "Product: headcount", "off", "Halfmoon", None),
    "tech-release-gap": ("ishan", "Tech: fee service design and 4.2 scope", "private", "RFD-2231", "tech"),
    "tech-checkout": ("ishan", "Tech: checkout engineering", "team", None, None),
    "tech-platform": ("ishan", "Tech: platform and releases", "team", None, None),
    "tech-incident": ("ishan", "Tech: incident and rollback", "team", None, None),
    "tech-private": ("ishan", "Tech: on-call pay", "private", "Brindlecove", None),
    "tech-off": ("ishan", "Tech: vendor quotes", "off", "Oskarvale", None),
    "mkt-campaign": ("dalia", "Marketing: lower-fees campaign", "private", "Keep More", "marketing_campaign"),
    "mkt-launch": ("dalia", "Marketing: launch kit and launch updates", "team", None, None),
    "mkt-sellers": ("dalia", "Marketing: seller community", "team", None, None),
    "mkt-rival-memo": ("dalia", "Marketing: rival fee memo", "private", "Poshmark", "marketing_memo"),
    "mkt-private": ("dalia", "Marketing: agency", "private", "Cobaltine", None),
    "mkt-off": ("dalia", "Marketing: creator agreement", "off", "Juniperra", None),
    "fin-fee-model": ("peter", "Data and Finance: fee model", "private", "held flat", "finance"),
    "fin-data": ("peter", "Data and Finance: definitions, checks and readouts", "team", None, None),
    "fin-ops": ("peter", "Data and Finance: daily questions", "team", None, None),
    "fin-recovery": ("peter", "Data and Finance: rebate and recovery", "team", None, None),
    "fin-private": ("peter", "Data and Finance: pay review", "private", "Tolliver", None),
    "fin-off": ("peter", "Data and Finance: audit", "off", "Fenwardine", None),
}

# Clue markers are case-insensitive regular expressions. Until `until_day` they may only appear in the named collection.
CLUES = {
    "product": {"collection": "prod-prd", "until_day": 13,
                "piece": "The PRD assumed sellers would lower their prices when their fee dropped.",
                "marker_words": ["pass-through", "repriced", "reprice"],
                "patterns": [r"pass.?through", r"\brepric", r"sellers?\s+(will|would|to|should)\s+(cut|lower|drop|trim)",
                             r"(lower|cut|drop)\s+(their\s+)?(list|asking)\s+price", r"prices\s+(will\s+|to\s+)?come\s+down"],
                "pattern_exceptions": {}},
    "tech": {"collection": "tech-release-gap", "until_day": 13,
             "piece": "In app 4.2 the fee first appears on the last screen, and the fix (RFD-2231) was deferred to 4.3.",
             "marker_words": ["RFD-2231", "last screen", "payment sheet", "deferred"],
             "patterns": [r"2231", r"last screen", r"final screen", r"payment (sheet|screen|step)", r"\bdeferred\b", r"known gap,"],
             "pattern_exceptions": {}},
    "marketing_campaign": {"collection": "mkt-campaign", "until_day": 13,
                           "piece": "A live 'lower fees' campaign, Keep More, went to buyers as well as sellers.",
                           "marker_words": ["Keep More", "campaign"],
                           "patterns": [r"keep more", r"\bcampaign", r"lower fees", r"\b(the|big|noon|friday) push\b"],
                           "pattern_exceptions": {}},
    "marketing_memo": {"collection": "mkt-rival-memo", "until_day": 30,
                       "piece": "A private memo on two real rivals whose fee switches went badly. Nobody read it.",
                       "marker_words": ["Poshmark", "Mercari", "M-07"],
                       "patterns": [r"poshmark", r"mercari", r"\bM-07\b"],
                       "pattern_exceptions": {}},
    "finance": {"collection": "fin-fee-model", "until_day": 13,
                "piece": "The fee model held conversion and item price flat.",
                "marker_words": ["held flat", "flat conversion", "conversion flat"],
                "patterns": [r"(held|holds?|holding)\s+(\w+\s+)?flat", r"flat conversion", r"conversion\s+(\w+\s+){0,2}flat", r"break-even",
                             r"conversion change"],
                "pattern_exceptions": {}},
    "ceo": {"collection": "ceo-board", "until_day": 13,
            "piece": "The CEO promised the November 10 date to the board before anyone had costed it.",
            "marker_words": ["Halvorsen", "board commitment", "promised the date"],
            "patterns": [r"halvorsen", r"board (commitment|promise|date|call|expects)", r"promised (the date|it|them|her)"],
            "pattern_exceptions": {}},
}
# Extra rule: the word "board" may not appear in anyone else's items on or before day 13.
BOARD_WORD = r"\bboard\b"

# Fee facts that any item may state.
CONST = {"15%": "Classic seller fee", "10%": "Split Fees seller fee", "5%": "Split Fees buyer fee, percent part",
         "$1.50": "Split Fees buyer fee, flat part", "$3.00": "seller rebate per Split Fees sale",
         "90%": "seller keeps under Split Fees", "$20": "small order line used in the PRD", "$60": "large order line used in analysis"}

# Plain-sense ways of explaining the break. No team-level item dated day 13 or earlier may match any of these.
EXPLAINS = [r"fee.{0,40}(shows?|shown|appears?|displayed).{0,40}(late|last|payment|at the end)", r"(late|hidden) fee", r"surprise fee",
            r"sellers?.{0,30}(didn't|haven't|won't|not).{0,15}(cut|lower|drop).{0,15}price", r"keep the difference|put the five points",
            r"fee.{0,20}(lands?|landed|added) on top", r"offers?.{0,30}(because of|to cover) the fee", r"model.{0,60}(flat|no change)",
            r"break.even", r"(sent|going|goes|went|push).{0,25}(to )?(all users|everyone, buyers|buyers (too|as well|included))",
            r"promis\w+.{0,40}(board|investor|10th|November 10|Nov 10)"]
