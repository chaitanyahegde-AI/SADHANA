"""Words and numbers on the Home and About pages. Edit freely: plain Python data.

Photos: put files with these names in static/images/ and they appear automatically
(missing ones show a neutral placeholder box). See README.md for the full list.
"""

HERO = {
    "eyebrow": "Raw honey from the Malnad forests",
    "title_before": "Honey the way the",
    "title_gradient": "forest makes it",
    "title_after": "",
    "text": "Small-batch wild and hill honey, strained by hand and never heated. "
            "Bottled in Karnataka and delivered to your door, with every order update on your order page.",
    "chips": [
        # icon (Bootstrap Icons name), bold line, muted line
        ("bi-droplet-half", "Never heated", "Raw and cloth-strained"),
        ("bi-chat-dots", "Message us on the site", "Order to doorstep"),
        ("bi-truck", "Free delivery", "On orders above ₹1,499"),
    ],
}

# Stats strip under the hero. "value" None = filled from the database by app.py.
STATS = [
    {"key": "families", "label": "Families served", "suffix": "+"},
    {"key": "avg_rating", "label": "Average rating", "suffix": "/5", "decimals": 1},
    {"key": "products", "label": "Honeys and syrups", "suffix": ""},
    {"key": None, "value": 48, "label": "Hours to dispatch", "suffix": "h"},
]

HOW_IT_WORKS = [
    ("bi-bag-check", "Choose your honey", "Pick a size or a combo pack and add it to your cart."),
    ("bi-credit-card", "Pay securely", "Place your order and pay by UPI from any app. Updates appear on your order page."),
    ("bi-box-seam", "Delivered fresh", "We pack it the same or next day and send you the tracking link."),
]

OFFERS = [
    ("bi-truck", "Free delivery", "On every order above ₹1,499"),
    ("bi-gift", "Family Pack", "Five bottles, save ₹451"),
    ("bi-lightning-charge", "Express delivery", "Get it in 1 to 3 days for ₹250"),
]

BAND = {
    "text_before": "Every bottle is traced to the",
    "text_gradient": "village it came from.",
    "portrait_name": "The Sadhana team",
    "portrait_role": "Harvesters and bottlers, Malnad",
    "portrait_quote": "We only bottle what we would give our own families.",
}

ABOUT = {
    "title_before": "A small honey house from the",
    "title_gradient": "hills of Malnad",
    "intro": "Sadhana started with a few bottles shared with friends and neighbours. "
             "Today we work with harvesters across the Malnad region to bring raw, honest honey "
             "to families who care about what they eat.",
    "letter": [
        "Dear friend,",
        "Most honey on supermarket shelves is heated, filtered until nothing is left, and blended "
        "from many sources. It is convenient, but it is not what our grandparents ate.",
        "We wanted to bring back honey that still tastes of the forest it came from. So we buy "
        "directly from the people who harvest it, strain it through cloth, and bottle it without heat. "
        "When it crystallises in winter, that is not a defect; it is a sign that it is real.",
        "Thank you for trusting us with your family's table.",
    ],
    "letter_sign": "The Sadhana family",
    "compare": {
        "before_title": "Typical supermarket honey",
        "before": ["Heated so it stays runny on the shelf", "Ultra-filtered, pollen removed",
                   "Blended from many sources", "Same taste in every season"],
        "after_title": "Sadhana honey",
        "after": ["Never heated: raw and alive", "Cloth-strained, natural pollen kept",
                  "Single region, traceable batches", "Taste changes with the season's flowers"],
    },
    "numbers": [
        # value, suffix, label  (edit to your real numbers)
        (12, "+", "Harvesting villages"),
        (2019, "", "Year we started"),
        (100, "%", "Raw and unheated"),
        (48, "h", "From order to dispatch"),
    ],
}


# ---------- Our Story page (/our-story) ----------
# Only real facts here. The founder story stays hidden until you write it.
STORY = {
    "lines": [   # one line per scene, shown lower left while the film plays
        "It starts with one flower.",
        "Then another. And another.",
        "Sadhana means daily, devoted practice. The bees knew it first.",
        "Nothing rushed.",
    ],
    # The product shown in the last scene and in the product section. Put the slugs
    # (from Admin > Products) of each size here, smallest first, e.g.
    # ["sadhana-honey-500g", "sadhana-honey-1kg"]. Empty = the first honey in stock.
    "product_slugs": [],
    "why_title": "Why Sadhana",
    "why": [   # (icon, title, text): facts from the label and this website only
        ("bi-geo-alt", "Packed in Honnekoppa",
         "Processed, packed and marketed by Sadhana Home Honey & Food Products, Honnekoppa, Siddapur (Uttara Kannada)."),
        ("bi-patch-check", "FSSAI registered",
         "Our FSSAI registration number is printed on every label."),
        ("bi-hourglass-split", "The bees set the pace",
         "Sadhana means daily, devoted practice. That is how we work with our bees."),
        ("bi-chat-heart", "Talk to us directly",
         "Order here, pay by UPI, and message us from your order page about anything."),
    ],
    "founder_title": "From the beekeeper",
    "founder": [],          # paragraphs in your own words; the section shows once filled
    "founder_name": "",     # e.g. "Name, Honnekoppa"
    "hive_photo": "story-hive.jpg",   # your real photo of a bee at the hive entrance
}
