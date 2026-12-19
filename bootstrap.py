"""Creates the sample knowledge-base/ folder and a .gitignore next to this file.
Run once:  python bootstrap.py   (existing files are never overwritten)."""
from pathlib import Path

HERE = Path(__file__).parent

DOCS = {
    'company/about.md': r'''# About Helio Bikes

Helio Bikes is an electric bicycle maker founded in 2016 in Portland, Oregon by Maya Okafor and Liam Brandt. Maya is the CEO and Liam is the CTO.

The company has 140 employees. Bikes are assembled at a plant in Tacoma, Washington, and sold in the United States, Canada and Germany, both online and through 35 partner shops.

Helio's mission is to make electric bikes affordable enough to replace a second car. Every Helio bike ships with a removable battery, a built-in light set and a free first service after 6 months.
''',
    'contracts/fleet-agreement.md': r'''# Fleet Customer Agreement

Companies that buy 10 or more bikes qualify as fleet customers and receive a 12% discount on the list price.

Fleet customers can add the 36-month service plan for $9 per bike per month. Under the service plan Helio guarantees a 48-hour repair turnaround and provides replacement bikes if a repair takes longer. Contracts are billed quarterly.
''',
    'employees/maya-okafor.md': r'''# Maya Okafor

Maya Okafor is the co-founder and CEO of Helio Bikes. Before starting the company she led product at a bike-sharing firm in Seattle for five years.

In 2023 she won the Pacific Northwest Entrepreneur of the Year award. Maya works from the Portland headquarters and personally approves every new bike design before production.
''',
    'employees/priya-nair.md': r'''# Priya Nair

Priya Nair is Head of Customer Support at Helio Bikes. She joined in 2019 and is based in Austin, Texas.

She leads a support team of 22 people. In 2022 she introduced 24/7 live chat, which cut the average first response time from 9 hours to 12 minutes.
''',
    'policies/warranty-returns.md': r'''# Returns and Warranty Policy

Customers have 30 days from delivery to return a bike for a full refund, as long as it has not been ridden more than 20 km. After that, or if the bike has been used heavily, a 15% restocking fee applies.

Batteries are covered for 24 months or 500 charge cycles, whichever comes first. Shipping is free for orders over $1,500. Return shipping is paid by Helio for defective bikes and by the customer otherwise.
''',
    'products/helio-cargo.md': r'''# Helio Cargo

The Helio Cargo is a long-tail cargo e-bike priced at $2,799, designed for families and deliveries.

- Motor: 500W rear hub
- Battery: 600Wh, range up to 65 km
- Payload: 180 kg including rider
- Optional: two child seats and a rain canopy

The Cargo has a low step-through frame and a double kickstand so it stays stable while loading.
''',
    'products/helio-city.md': r'''# Helio City

The Helio City is a commuter e-bike and the cheapest bike in the range, priced at $1,899.

- Motor: 250W rear hub
- Battery: 504Wh, range up to 80 km
- Weight: 21 kg
- Warranty: 2-year warranty on frame and motor

It has fenders, a rear rack and puncture-resistant tyres, and is aimed at daily city commuting.
''',
    'products/helio-trail.md': r'''# Helio Trail

The Helio Trail is a mountain e-bike priced at $3,499.

- Motor: 750W mid-drive
- Battery: 720Wh, range up to 110 km
- Suspension: dual suspension with 140mm of travel
- Warranty: 3-year warranty on the frame

The Trail is the longest-range bike Helio makes. It is built for rough terrain and long rides.
''',
}

GITIGNORE = ".env\n.venv/\nvenv/\n__pycache__/\nvector_db/\n"


def write(path, text):
    if path.exists():
        print(f"kept    {path.relative_to(HERE)}")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    print(f"created {path.relative_to(HERE)}")


if __name__ == "__main__":
    for rel, text in DOCS.items():
        write(HERE / "knowledge-base" / rel, text)
    write(HERE / ".gitignore", GITIGNORE)
    print("done. Now run: python app.py")