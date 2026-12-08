"""Two simulated press items about Refoldly. Invented publishers, not real news. Synthetic."""
import json

ITEMS = [
    {"id": "rf-news-01", "day": 10, "date": "2026-11-10", "timestamp": "2026-11-10T13:15:00-05:00",
     "headline": "Refoldly drops its seller fee to 10% and adds a fee for buyers", "publisher": "The Rewear Ledger (fictional)",
     "link": "https://rewear-ledger.example/2026/11/10/refoldly-seller-fee",
     "summary": "The resale app now takes 10% from sellers instead of 15% and charges buyers 5% plus $1.50.",
     "types": ["price", "press"], "urgency": 2, "topics": ["fees", "launch", "seller_community"],
     "outside_lines": {"CEO": "First coverage of the new fees, neutral in tone.", "Product": "The article explains both sides of the fee in one line.",
                       "Tech": "Expect more first-time visitors today.", "Marketing": "They led with the seller fee and put the buyer fee second.",
                       "Data and Finance": "Both rates are quoted correctly."}},
    {"id": "rf-news-02", "day": 13, "date": "2026-11-13", "timestamp": "2026-11-13T18:40:00-05:00",
     "headline": "Refoldly sellers push back, saying they're earning less", "publisher": "Closet & Counter (fictional)",
     "link": "https://closet-and-counter.example/2026/11/13/refoldly-sellers-push-back",
     "summary": "Several sellers say their payouts fell this week, three days after the app cut its seller fee.",
     "types": ["press"], "urgency": 3, "topics": ["fees", "payouts", "seller_community"],
     "outside_lines": {"CEO": "Sellers are talking to the press before we've said anything.", "Product": "Sellers describe lower payouts and don't agree on a reason.",
                       "Tech": "The article doesn't mention the app.", "Marketing": "Sellers are quoted by first name and the tone is tired more than angry.",
                       "Data and Finance": "It claims lower payouts and gives no figures."}},
]


def write(here):
    for i in ITEMS:
        i.update(company="Refoldly", tag="Simulated", synthetic=True)
    (here / "news_simulated.json").write_text(json.dumps({"synthetic": True, "notice": "Simulated press about a fictional company. Publishers and links are invented.",
                                                          "items": ITEMS}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
