"""A sample knowledge base for a fictional caterer (used by the demo seed and the evaluation).

Prices are in Pakistani rupees for the Islamabad demo company. Real companies write their own
entries in the Knowledge base tab.
"""

DEMO_KB = [
    {
        "key": "menu_wedding",
        "kind": "menu",
        "title": "Wedding and walima menu",
        "body": (
            "Main dishes: chicken biryani, mutton qorma, chicken karahi, beef pulao, mutton pulao.\n"
            "BBQ: chicken tikka, malai boti, seekh kabab, fish tikka (fish only in winter).\n"
            "Breads and sides: naan, roghni naan, raita, fresh salad, Russian salad.\n"
            "Desserts: kheer, firni, gajar ka halwa (winter), ice cream, fruit trifle.\n"
            "Drinks: cold drinks, mineral water, green tea and kashmiri chai after dinner."
        ),
    },
    {
        "key": "menu_veg",
        "kind": "menu",
        "title": "Vegetarian and kids options",
        "body": (
            "Vegetarian dishes: daal makhni, mix sabzi, paneer karahi, vegetable biryani and chana pulao. "
            "Any package can swap a meat dish for a vegetarian dish at no extra cost.\n"
            "Kids menu: chicken nuggets, fries, pasta and juice boxes, Rs 900 per child."
        ),
    },
    {
        "key": "packages",
        "kind": "package",
        "title": "Packages and per-head prices",
        "body": (
            "Silver package: Rs 2,200 per head. One rice dish, one curry, naan, salad, raita, one dessert, cold drinks.\n"
            "Gold package: Rs 3,100 per head. Two rice dishes, two curries, BBQ (two items), naan, salads, two desserts, cold drinks and tea.\n"
            "Platinum package: Rs 4,200 per head. Gold package plus fish, live BBQ counter, three desserts and a welcome drink.\n"
            "Prices include waiters, crockery, cutlery and chafing dishes. Prices are for 150 guests or more; "
            "for fewer guests add Rs 300 per head. Final prices are confirmed in a written quotation."
        ),
    },
    {
        "key": "corporate",
        "kind": "package",
        "title": "Corporate and conference catering",
        "body": (
            "Tea break with biscuits and sandwiches: Rs 650 per person.\n"
            "Working lunch box (rice, curry, naan, dessert): Rs 1,350 per person.\n"
            "Hi-tea buffet: Rs 1,900 per person. Minimum 40 people for corporate orders."
        ),
    },
    {
        "key": "advance",
        "kind": "terms",
        "title": "Advance and payment terms",
        "body": (
            "A booking is confirmed only after a 30% advance. The remaining 70% is paid on the day of the event, before service starts. "
            "Payment by bank transfer, JazzCash, Easypaisa or cash. Card payments are not accepted. Prices exclude 16% sales tax for corporate invoices."
        ),
    },
    {
        "key": "cancellation",
        "kind": "terms",
        "title": "Cancellation and date change",
        "body": (
            "Cancellation 30 days or more before the event: the advance is refunded minus Rs 10,000.\n"
            "Cancellation 8 to 29 days before: half of the advance is refunded.\n"
            "Cancellation 7 days or less before: the advance is not refunded.\n"
            "The date can be changed once at no charge if we are free on the new date."
        ),
    },
    {
        "key": "guests",
        "kind": "terms",
        "title": "Guest count and minimum order",
        "body": (
            "The minimum order is 100 guests for weddings and 40 people for corporate events. "
            "The final guest count must be confirmed 3 days before the event. We prepare food for 5% more guests than confirmed. "
            "Extra guests on the day are charged at the package per-head rate."
        ),
    },
    {
        "key": "services",
        "kind": "faq",
        "title": "Services we provide",
        "body": (
            "We provide food, waiters, crockery, cutlery, chafing dishes and buffet setup. "
            "Stage and flower decoration is available from Rs 60,000 through our decor partner. "
            "We do not own a hall; we cater at your marquee, banquet hall, farmhouse or home. "
            "We cater in Islamabad and Rawalpindi; outside the twin cities there is a transport charge of Rs 25,000."
        ),
    },
    {
        "key": "tasting",
        "kind": "faq",
        "title": "Food tasting",
        "body": (
            "Food tasting for up to 4 people is free for bookings of 300 guests or more and Rs 5,000 otherwise. "
            "Tasting is held at our kitchen on weekdays between 2 pm and 6 pm, by appointment."
        ),
    },
    {
        "key": "office",
        "kind": "faq",
        "title": "Office address and timings",
        "body": (
            "Our office is at Plot 14, I-9/2 Industrial Area, Islamabad. "
            "Office timings are 11 am to 8 pm, Monday to Saturday. Sunday is closed except for events."
        ),
    },
]
