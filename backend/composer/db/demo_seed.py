"""Builds a fictional demo database with the SAME table/column names as ngoaborangebd_db
(only the columns the semantic layer uses). All names and figures are invented.
Dates are generated relative to today, so expiry/insight queries always have data.

The data deliberately reproduces quirks found in the real database, so the always-on tests
exercise the same SQL paths: text project dates in M/D/YYYY (some D/M/YYYY, ISO and junk),
status Accepted/Ongoing/Submitted, missing Bangla NGO names, donors in a separate table with
one row per budget year, FD-9 application type codes stored in fd9_date_of_appointment, and
free-text nationality / country of origin ("American", "আমেরিকান", "Deutsch", "NF")."""
from __future__ import annotations

import math
import random
import sqlite3
from datetime import date, timedelta
from pathlib import Path

from composer.core.timeparse import _add_months

SCHEMA = """
CREATE TABLE divisions(id INTEGER PRIMARY KEY, geo_code INT, name TEXT, bn_name TEXT, url TEXT);
CREATE TABLE districts(id INTEGER PRIMARY KEY, zila_code INT, division_id INT, name TEXT, bn_name TEXT);
CREATE TABLE upazilas(id INTEGER PRIMARY KEY, upazila_code INT, district_id INT, name TEXT, bn_name TEXT);
CREATE TABLE countries(id INTEGER PRIMARY KEY, country_iso_code TEXT, country_name_english TEXT, country_name_bangla TEXT,
                       country_people_english TEXT, country_people_bangla TEXT);
CREATE TABLE fd_one_forms(id INTEGER PRIMARY KEY, ngo_type TEXT, registration_number_given_by_admin TEXT, organization_name TEXT,
                          organization_name_ban TEXT, division_id INT, district_id INT, upozila_id INT, country_of_origin TEXT,
                          gender TEXT, annual_budget TEXT, status TEXT, reg_start_date TEXT, reg_end_date TEXT);
CREATE TABLE fd6_forms(id INTEGER PRIMARY KEY, fd_one_form_id INT, ngo_prokolpo_name TEXT, ngo_prokolpo_approval_date TEXT,
                       ngo_prokolpo_start_date TEXT, ngo_prokolpo_end_date TEXT, ngo_prokolpo_total_budget TEXT,
                       total_beneficiaries TEXT, donor_organization_name TEXT);
CREATE TABLE donors(id INTEGER PRIMARY KEY, name TEXT, country TEXT);
CREATE TABLE donor_organization_information(id INTEGER PRIMARY KEY, fd6Id INT, donor_id INT, budget_years TEXT, name TEXT);
CREATE TABLE fd9_forms(id INTEGER PRIMARY KEY, fd_one_form_id INT, fd9_foreigner_name TEXT, fd9_dob TEXT, fd9_passport_number TEXT,
                       fd9_male_or_female TEXT, fd9_nationality_or_citizenship TEXT, fd9_offered_post TEXT, fd9_offered_post_name TEXT,
                       fd9_name_of_proposed_project_name TEXT, fd9_date_of_appointment TEXT,
                       fd9_extension_date_new TEXT, fd9_extension_date TEXT,
                       fd9_passport_issue_date TEXT, fd9_passport_expiration_date TEXT);
CREATE TABLE fd7_forms(id INTEGER PRIMARY KEY, fd_one_form_id INT, ngo_prokolpo_name TEXT, total_prokolpo_cost TEXT,
                       total_beneficiary INT, ngo_prokolpo_start_date TEXT, ngo_prokolpo_end_date TEXT,
                       ngo_prokolpo_approval_date TEXT, status TEXT);
CREATE TABLE fd7_form_prokolpo_areas(id INTEGER PRIMARY KEY, fd7_form_id INT, division_name TEXT, district_name TEXT,
                       upozila_name TEXT, allocated_budget TEXT, number_of_beneficiaries TEXT);
CREATE TABLE fc1_forms(id INTEGER PRIMARY KEY, fd_one_form_id INT, prokolpo_name TEXT, total_amount TEXT,
                       total_number_of_beneficiaries TEXT, ngo_prokolpo_start_date TEXT, ngo_prokolpo_approval_date TEXT,
                       ngo_prokolpo_end_date TEXT, ngo_district TEXT, status TEXT, status_of_data TEXT);
CREATE TABLE donation_receive_details(id INTEGER PRIMARY KEY, fc1_form_id INT, type TEXT, donor_id INT, donor_name TEXT,
                       money_amount TEXT);
CREATE TABLE fd2_forms(id INTEGER PRIMARY KEY, fd_one_form_id INT, fd_six_form_id TEXT, ngo_prokolpo_name TEXT,
                       proposed_rebate_amount_bangladeshi_taka TEXT, prokolpo_year_fd_two TEXT, amount_withdrawn_year TEXT,
                       status TEXT);
CREATE TABLE fd2_form_for_fd7_forms(id INTEGER PRIMARY KEY, fd_one_form_id INT, fd7_form_id INT, ngo_prokolpo_name TEXT,
                       proposed_rebate_amount_bangladeshi_taka TEXT, prokolpo_year_fd_two TEXT, release_date TEXT);
CREATE TABLE fd2_form_for_fc1_forms(id INTEGER PRIMARY KEY, fd_one_form_id INT, fc1_form_id INT, ngo_prokolpo_name TEXT,
                       proposed_rebate_amount_bangladeshi_taka TEXT, release_date TEXT);
CREATE INDEX ix_fd6_ngo ON fd6_forms(fd_one_form_id);
CREATE INDEX ix_doi_fd6 ON donor_organization_information(fd6Id);
CREATE INDEX ix_fd9_ngo ON fd9_forms(fd_one_form_id);
"""

DIVISIONS = [("Dhaka", "ঢাকা"), ("Chattogram", "চট্টগ্রাম"), ("Rajshahi", "রাজশাহী"), ("Khulna", "খুলনা"),
             ("Barishal", "বরিশাল"), ("Sylhet", "সিলেট"), ("Rangpur", "রংপুর"), ("Mymensingh", "ময়মনসিংহ")]
DISTRICTS = {
    1: [("Dhaka", "ঢাকা"), ("Gazipur", "গাজীপুর"), ("Narayanganj", "নারায়ণগঞ্জ"), ("Tangail", "টাঙ্গাইল"), ("Kishoreganj", "কিশোরগঞ্জ"),
        ("Manikganj", "মানিকগঞ্জ"), ("Munshiganj", "মুন্সিগঞ্জ"), ("Narsingdi", "নরসিংদী"), ("Faridpur", "ফরিদপুর"), ("Gopalganj", "গোপালগঞ্জ"),
        ("Madaripur", "মাদারীপুর"), ("Rajbari", "রাজবাড়ী"), ("Shariatpur", "শরীয়তপুর")],
    2: [("Chattogram", "চট্টগ্রাম"), ("Cox's Bazar", "কক্সবাজার"), ("Rangamati", "রাঙ্গামাটি"), ("Bandarban", "বান্দরবান"), ("Khagrachhari", "খাগড়াছড়ি"),
        ("Cumilla", "কুমিল্লা"), ("Feni", "ফেনী"), ("Noakhali", "নোয়াখালী"), ("Lakshmipur", "লক্ষ্মীপুর"), ("Chandpur", "চাঁদপুর"),
        ("Brahmanbaria", "ব্রাহ্মণবাড়িয়া")],
    3: [("Rajshahi", "রাজশাহী"), ("Bogura", "বগুড়া"), ("Pabna", "পাবনা"), ("Sirajganj", "সিরাজগঞ্জ"), ("Natore", "নাটোর"), ("Naogaon", "নওগাঁ"),
        ("Chapainawabganj", "চাঁপাইনবাবগঞ্জ"), ("Joypurhat", "জয়পুরহাট")],
    4: [("Khulna", "খুলনা"), ("Jashore", "যশোর"), ("Satkhira", "সাতক্ষীরা"), ("Bagerhat", "বাগেরহাট"), ("Kushtia", "কুষ্টিয়া"), ("Chuadanga", "চুয়াডাঙ্গা"),
        ("Meherpur", "মেহেরপুর"), ("Jhenaidah", "ঝিনাইদহ"), ("Magura", "মাগুরা"), ("Narail", "নড়াইল")],
    5: [("Barishal", "বরিশাল"), ("Patuakhali", "পটুয়াখালী"), ("Bhola", "ভোলা"), ("Pirojpur", "পিরোজপুর"), ("Barguna", "বরগুনা"), ("Jhalokati", "ঝালকাঠি")],
    6: [("Sylhet", "সিলেট"), ("Moulvibazar", "মৌলভীবাজার"), ("Habiganj", "হবিগঞ্জ"), ("Sunamganj", "সুনামগঞ্জ")],
    7: [("Rangpur", "রংপুর"), ("Dinajpur", "দিনাজপুর"), ("Kurigram", "কুড়িগ্রাম"), ("Gaibandha", "গাইবান্ধা"), ("Nilphamari", "নীলফামারী"),
        ("Lalmonirhat", "লালমনিরহাট"), ("Thakurgaon", "ঠাকুরগাঁও"), ("Panchagarh", "পঞ্চগড়")],
    8: [("Mymensingh", "ময়মনসিংহ"), ("Jamalpur", "জামালপুর"), ("Netrokona", "নেত্রকোনা"), ("Sherpur", "শেরপুর")],
}
UPAZILAS = {"Dhaka": [("Savar", "সাভার"), ("Dhamrai", "ধামরাই"), ("Keraniganj", "কেরানীগঞ্জ")], "Gazipur": [("Kaliakair", "কালিয়াকৈর"), ("Sreepur", "শ্রীপুর")],
            "Chattogram": [("Hathazari", "হাটহাজারী"), ("Sitakunda", "সীতাকুণ্ড")], "Cox's Bazar": [("Ukhia", "উখিয়া"), ("Teknaf", "টেকনাফ")],
            "Sylhet": [("Gowainghat", "গোয়াইনঘাট")], "Khulna": [("Dumuria", "ডুমুরিয়া")], "Satkhira": [("Shyamnagar", "শ্যামনগর")],
            "Kurigram": [("Chilmari", "চিলমারী")], "Bhola": [("Char Fasson", "চরফ্যাশন")], "Rajshahi": [("Godagari", "গোদাগাড়ী")]}
COUNTRIES = [("CN", "China", "চীন", "Chinese", "চীনা", 8), ("JP", "Japan", "জাপান", "Japanese", "জাপানি", 10), ("IN", "India", "ভারত", "Indian", "ভারতীয়", 9),
             ("US", "United States", "যুক্তরাষ্ট্র", "American", "মার্কিন", 9), ("GB", "United Kingdom", "যুক্তরাজ্য", "British", "ব্রিটিশ", 10),
             ("DE", "Germany", "জার্মানি", "German", "জার্মান", 6), ("FR", "France", "ফ্রান্স", "French", "ফরাসি", 4), ("NL", "Netherlands", "নেদারল্যান্ডস", "Dutch", "ডাচ", 5),
             ("NO", "Norway", "নরওয়ে", "Norwegian", "নরওয়েজীয়", 3), ("SE", "Sweden", "সুইডেন", "Swedish", "সুইডিশ", 3), ("CA", "Canada", "কানাডা", "Canadian", "কানাডীয়", 4),
             ("AU", "Australia", "অস্ট্রেলিয়া", "Australian", "অস্ট্রেলীয়", 5), ("KR", "South Korea", "দক্ষিণ কোরিয়া", "Korean", "কোরীয়", 5),
             ("PH", "Philippines", "ফিলিপাইন", "Filipino", "ফিলিপিনো", 7), ("NP", "Nepal", "নেপাল", "Nepali", "নেপালি", 4), ("LK", "Sri Lanka", "শ্রীলঙ্কা", "Sri Lankan", "শ্রীলঙ্কান", 3),
             ("KE", "Kenya", "কেনিয়া", "Kenyan", "কেনীয়", 3), ("IT", "Italy", "ইতালি", "Italian", "ইতালীয়", 2), ("DK", "Denmark", "ডেনমার্ক", "Danish", "ডেনিশ", 3),
             ("CH", "Switzerland", "সুইজারল্যান্ড", "Swiss", "সুইস", 3), ("TH", "Thailand", "থাইল্যান্ড", "Thai", "থাই", 2), ("ES", "Spain", "স্পেন", "Spanish", "স্প্যানিশ", 2)]
# given names alternate male, female
NAMES = {"China": (["Wei", "Fang", "Hao", "Min", "Jun", "Yan", "Lei", "Jing"], ["Li", "Wang", "Zhang", "Liu", "Chen"], True),
         "South Korea": (["Min-jun", "Seo-yeon", "Ji-ho", "Ha-eun", "Do-hyun", "Ji-woo"], ["Kim", "Lee", "Park", "Choi"], True),
         "Japan": (["Takeshi", "Yuki", "Kenji", "Haruka", "Sota", "Aiko"], ["Sato", "Tanaka", "Suzuki", "Watanabe", "Ito"], False),
         "India": (["Arjun", "Priya", "Rahul", "Ananya", "Vikram", "Meera"], ["Mehta", "Nair", "Iyer", "Rao", "Sharma"], False),
         "United States": (["Michael", "Sarah", "David", "Emily", "Daniel", "Laura"], ["Carter", "Mitchell", "Brooks", "Hart", "Turner"], False),
         "United Kingdom": (["James", "Olivia", "Thomas", "Charlotte", "Henry", "Alice"], ["Holloway", "Grant", "Reed", "Ashworth", "Pryce"], False),
         "Germany": (["Lukas", "Anna", "Felix", "Lena", "Jonas", "Marie"], ["Becker", "Hoffmann", "Schulz", "Wagner", "Krause"], False),
         "France": (["Julien", "Camille", "Hugo", "Chloé", "Louis", "Manon"], ["Moreau", "Laurent", "Girard", "Bernard", "Faure"], False),
         "Netherlands": (["Daan", "Sanne", "Bram", "Femke"], ["de Vries", "Jansen", "Visser", "Bakker"], False),
         "Norway": (["Lars", "Ingrid", "Erik", "Sigrid"], ["Hansen", "Johansen", "Berg", "Haugen"], False),
         "Sweden": (["Oskar", "Elsa", "Nils", "Astrid"], ["Lindqvist", "Andersson", "Nyberg", "Ek"], False),
         "Philippines": (["Jose", "Maria", "Ramon", "Liza", "Paolo", "Andrea"], ["Santos", "Reyes", "Cruz", "Bautista"], False),
         "Nepal": (["Bikash", "Sita", "Ramesh", "Anjali"], ["Shrestha", "Thapa", "Gurung", "Rai"], False),
         "Kenya": (["Otieno", "Wanjiru", "Kamau", "Achieng"], ["Mwangi", "Odhiambo", "Njoroge", "Kiplagat"], False),
         "_": (["Alex", "Maria", "Daniel", "Sofia", "Marco", "Elena", "Lucas", "Clara"], ["Rossi", "Novak", "Silva", "Martin", "Keller", "Moretti"], False)}
P1 = [("আলো", "Alo"), ("সবুজ", "Sobuj"), ("নবজীবন", "Nobojibon"), ("উন্নয়ন", "Unnoyon"), ("প্রত্যাশা", "Prottasha"), ("সেতু", "Setu"), ("স্বপ্ন", "Swapno"),
      ("জাগরণ", "Jagoron"), ("মমতা", "Momota"), ("আশ্রয়", "Ashroy"), ("দিশা", "Disha"), ("প্রগতি", "Progoti"), ("শিখা", "Shikha"), ("নোঙর", "Nongor"),
      ("ছায়া", "Chhaya"), ("বন্ধন", "Bondhon"), ("সোনালী", "Sonali"), ("পল্লী", "Polli"), ("নদী", "Nodi"), ("মাটি", "Mati")]
P2 = [("ফাউন্ডেশন", "Foundation"), ("সংস্থা", "Sangstha"), ("উন্নয়ন কেন্দ্র", "Development Centre"), ("সমাজকল্যাণ সমিতি", "Social Welfare Society"),
      ("ট্রাস্ট", "Trust"), ("সোসাইটি", "Society"), ("মানবিক সহায়তা", "Humanitarian Aid")]
THEMES = ["শিশু শিক্ষা", "মাতৃস্বাস্থ্য", "নিরাপদ পানি", "জলবায়ু সহনশীলতা", "নারীর ক্ষমতায়ন", "রোহিঙ্গা মানবিক সহায়তা", "ক্ষুদ্রঋণ", "দুর্যোগ প্রস্তুতি",
          "কৃষি উন্নয়ন", "পুষ্টি", "স্যানিটেশন", "দক্ষতা উন্নয়ন", "প্রতিবন্ধী অন্তর্ভুক্তি", "বাল্যবিবাহ প্রতিরোধ"]
DONORS = [("USAID", 9), ("UNICEF", 8), ("UNHCR", 6), ("WFP", 5), ("EU", 8), ("JICA", 7), ("FCDO", 6), ("GIZ", 5), ("Sida", 3), ("KOICA", 4),
          ("World Bank", 5), ("DFAT", 3), ("Norad", 3)]
POSITIONS = ["Country Director", "Program Manager", "Technical Advisor", "Medical Doctor", "WASH Specialist", "Protection Officer", "M&E Specialist",
             "Finance Manager", "Engineer", "Nutrition Advisor", "Education Specialist", "Logistics Coordinator"]
BN_DIG = "০১২৩৪৫৬৭৮৯"


def _head_gender(r: float) -> str | None:
    """Like the real fd_one_forms.gender: lowercase and empty for most rows."""
    return "female" if r < 0.10 else "male" if r < 0.35 else None


def _passport_dates(eid: int, today: date) -> tuple[str, str]:
    """Passport issue/expiry like the real fd9_forms (varchar): mostly ISO with 10-year (some 5-year) validity;
    '' and 'NF' for missing; a few expiries equal to the issue date and one in 1935 (data-entry errors the
    field treats as unknown); some expiring soon or already expired. Derived from eid only (no RNG), so adding
    these columns does not change the rest of the demo data."""
    issue = today - timedelta(days=30 + (eid * 137) % 3600)
    exp = _add_months(issue, 60 if eid % 10 == 3 else 120)
    if eid % 13 == 0:
        exp = today + timedelta(days=5 + eid % 80)          # expiring within ~90 days
    elif eid % 19 == 0:
        exp = today - timedelta(days=10 + eid % 300)        # already expired
    if eid % 17 == 0:
        return issue.isoformat(), ""
    if eid % 29 == 0:
        return issue.isoformat(), "NF"
    if eid % 41 == 0:
        return issue.isoformat(), issue.isoformat()          # expiry == issue: error, read as unknown
    if eid == 7:
        return issue.isoformat(), "1935-03-12"               # expiry before issue: error, read as unknown
    return issue.isoformat(), exp.isoformat()


RELIEF_THEMES = ["বন্যা", "ঘূর্ণিঝড়", "রোহিঙ্গা মানবিক", "শীতবস্ত্র", "খাদ্য সহায়তা", "পাহাড়ি ঢল"]
RELIEF_HOT = {"Cox's Bazar": 30, "Noakhali": 5, "Feni": 4, "Kurigram": 4, "Satkhira": 3, "Khulna": 3, "Bhola": 3, "Sunamganj": 3}


def _seed_fd7(ins, Q: random.Random, today: date, dists: list, upz: dict, n_ngos: int) -> int:
    """FD-7 emergency relief like the real DB: fd7_forms (status Accepted, some Draft / Submitted / Ongoing) and
    working areas in fd7_form_prokolpo_areas whose *_name columns hold IDs as text. Cox's Bazar (Ukhia, Teknaf)
    dominates; one area lists several districts ('15,16'), one says 'NF'; many areas report 0 beneficiaries and
    one an implausible 19 million; area budgets add up to the project cost. Own RNG: the rest of the demo data
    does not change."""
    weights = [RELIEF_HOT.get(d["en"], 1) for d in dists]
    aid = 0
    n = 90
    for fid in range(1, n + 1):
        status = "Accepted" if fid % 12 else Q.choice(["Draft", "Submitted", "Ongoing"])
        start = today - timedelta(days=Q.randint(20, 1400))
        end = start + timedelta(days=Q.randint(90, 540))
        appr = start - timedelta(days=Q.randint(5, 40))
        areas = []
        for _ in range(Q.choice([1, 1, 1, 2, 2, 3, 4])):
            d = Q.choices(dists, weights=weights)[0]
            budget = round(math.exp(13.5 + Q.random() * 4))
            ben = 0 if Q.random() < 0.45 else int(budget / (300 + Q.random() * 4000))
            areas.append((d, budget, ben))
        ins("fd7_forms", (fid, Q.randint(1, n_ngos), f"{Q.choice(RELIEF_THEMES)} ত্রাণ প্রকল্প ({areas[0][0]['b']})",
                          str(sum(a[1] for a in areas)), sum(a[2] for a in areas), start.isoformat(), end.isoformat(),
                          appr.isoformat() if status == "Accepted" else None, status))
        for d, budget, ben in areas:
            aid += 1
            up = Q.choice(upz[d["id"]]) if d["id"] in upz else None
            div_t, dist_t, up_t = str(d["div"]), str(d["id"]), (str(up) if up else None)
            if aid == 17:
                dist_t, up_t = f"{d['id']},{d['id'] % len(dists) + 1}", None     # several districts in one cell
            elif aid == 29:
                div_t = dist_t = up_t = "NF"
            if aid == 41:
                ben = 19_000_000                                                    # implausible, as in the real data
            ins("fd7_form_prokolpo_areas", (aid, fid, div_t, dist_t, up_t, str(budget), str(ben)))
    return n


FC1_DONORS = [  # (name as typed, country as typed): the real donors.country is free text
    ("Save the Children International", "UK"), ("Islamic Relief Worldwide", "United Kingdom"), ("Mercy Relief", "USA"),
    (" Hefazat Trust", "Kuwait"), ("Larserpoortweg 26", "Netherlands"), ("Damien Foundation", "Belgium"),
    ("Caritas Germany", "Germany"), ("Hope Foundation", "US"), ("Rotary Club", "Hongkong"), ("KOICA Partner", "Korea"),
    ("Qatar Charity", "Qatar"), ("IHH", "Turkey"), ("Friends of Bangladesh", "Australia"), ("Diaspora Trust", "Bangladesh"),
    ("Alpha Aid", "England France"), ("Tzu Chi", "Taiwan"), ("Gift of the Givers", "South Africa"), ("KSrelief", "KSA"),
]
FC1_PURPOSES = ["শিক্ষা সহায়তা", "স্বাস্থ্যসেবা", "নিরাপদ পানি", "শীতবস্ত্র বিতরণ", "এতিম সহায়তা", "দক্ষতা প্রশিক্ষণ"]


def _seed_fc1(ins, Q: random.Random, today: date, n_ngos: int, first_donor_id: int) -> int:
    """FC-1 one-time donations like the real DB: fc1_forms with an amount but no status and an empty ngo_district;
    donors only in donation_receive_details -> donors (a new donor row per line, names/countries as typed) for
    ~42% of applications; some line totals differ from the application total; one application has two donors.
    Quirks: amounts '1,23,456' and 'NF', an approval year 2919, a start in 1900. Own RNG."""
    n, line, donor_id = 120, 0, first_donor_id
    for fid in range(1, n + 1):
        start = today - timedelta(days=Q.randint(30, 1300))
        appr = start - timedelta(days=Q.randint(3, 30))
        end = start + timedelta(days=Q.randint(60, 720))
        amount = round(math.exp(12.5 + Q.random() * 5))
        amount_txt = f"{amount:,}".replace(",", "") if fid % 31 else "1,23,456"
        if fid == 44:
            amount_txt = "NF"
        appr_txt = appr.isoformat() if fid != 52 else "2919-" + appr.isoformat()[5:]
        start_txt = start.isoformat() if fid != 61 else "1900-01-01"
        ben = "" if fid % 23 == 0 else str(int(amount / (500 + Q.random() * 9000)))
        ins("fc1_forms", (fid, Q.randint(1, n_ngos), f"{Q.choice(FC1_PURPOSES)} কার্যক্রম", amount_txt, ben, start_txt, appr_txt,
                          end.isoformat(), None, None, "d71" if fid % 9 else "ict"))
        if Q.random() < 0.42 or fid in (7, 8):
            for k in range(2 if fid == 7 else 1):
                line += 1
                donor_id += 1
                name, country = FC1_DONORS[(fid + k) % len(FC1_DONORS)]
                ins("donors", (donor_id, name, country))
                money = amount if (amount_txt not in ("NF",) and fid % 5) else round(amount * 0.8)
                ins("donation_receive_details", (line, fid, "fc1", donor_id, name.strip(), str(money if k == 0 else 1000)))
    return n


FD2_YEARS = ["১ম বছর", "২য় বছর", "৩য় বছর", "৪র্থ বছর", "৫ম বছর"]
FD2_BROKEN = ["২য় বছর0২য় বছর৩য় বছর", "২য় বছর0২য় বছর২য় বছর", "0"]


def _seed_fd2(ins, con, Q: random.Random, today: date) -> int:
    """FD-2 fund-release requests like the real DB: one per project year for FD-6 projects (usually the budget split
    over the years), one or two for FD-7 relief and FC-1 donations. Quirks: exact duplicate rows, concatenated year
    labels ('২য় বছর0২য় বছর৩য় বছর'), a project whose FD-2s exceed its budget, release dates for only part of the rows
    (FD-6: in amount_withdrawn_year, sometimes '##########'), FC-1 FD-2s with a wrong fd_one_form_id. Own RNG."""
    n = 0
    projects = con.execute("SELECT id, fd_one_form_id, ngo_prokolpo_name, ngo_prokolpo_total_budget FROM fd6_forms").fetchall()
    for k, (pid, ngo, name, budget) in enumerate(projects):
        years = 1 + k % 3
        part = round(float(budget) / years)
        for y in range(years):
            n += 1
            rel = (today - timedelta(days=Q.randint(10, 1500))).isoformat() if Q.random() < 0.5 else (None if k % 4 else "")
            if k == 9:
                rel = "##########"
            label = FD2_YEARS[y] if not (k % 17 == 0 and y) else FD2_BROKEN[k % len(FD2_BROKEN)]
            amount = part * (4 if k == 13 else 1)                       # project 14: FD-2s far above its budget
            row = (n, ngo, str(pid), name, str(amount), label, rel, "Review")
            ins("fd2_forms", row)
            if k % 11 == 0 and y == 0:                                  # exact duplicate submission
                n += 1
                ins("fd2_forms", (n, *row[1:]))
    for fid, ngo, cost in con.execute("SELECT id, fd_one_form_id, total_prokolpo_cost FROM fd7_forms WHERE status = 'Accepted'").fetchall():
        n += 1
        rel = (today - timedelta(days=Q.randint(10, 900))).isoformat() if fid % 4 == 0 else None
        row = (n, ngo, fid, None, cost, None, rel)
        ins("fd2_form_for_fd7_forms", row)
        if fid % 13 == 0:
            n += 1
            ins("fd2_form_for_fd7_forms", (n, *row[1:]))
    for fid, amount in con.execute("SELECT id, total_amount FROM fc1_forms").fetchall():
        if fid % 3 == 0:
            continue
        n += 1
        rel = (today - timedelta(days=Q.randint(10, 900))).isoformat() if fid % 5 == 0 else ""
        ins("fd2_form_for_fc1_forms", (n, 0, fid, None, amount if amount not in ("NF",) else "0", rel))
    return n


# The sector list (project_subjects) as in the real DB: English name, Bangla name often missing or English,
# one name with a double space, inactive rows still referenced.
SECTORS = [("Health", "স্বাস্থ্য", 1), ("Education and Human  Resource Development", "শিক্ষা ও মানবসম্পদ উন্নয়ন", 1),
           ("Agriculture", "কৃষি", 1), ("Local Government", None, 0), ("Social Protection", "সামাজিক সুরক্ষা", 1),
           ("Women Empowerment", "নারী ক্ষমতায়ন", 1), ("Food Assistance", "খাদ্য সহায়তা", 1), ("Forest and Environment", None, 0),
           ("Others", None, 0), ("Afforestation or Tree Plantation", "বনায়ন অথবা বৃক্ষরোপণ", 1), ("Religious", None, 0),
           ("Climate Change", "Climate Change", 1), ("Water Sanitation and Hygiene (WASH)", "পানি, স্যানিটেশন ও স্বাস্থ্যবিধি (WASH)", 1),
           ("Disaster Management", "Disaster Management", 1)]


def _seed_sectors(con, Q: random.Random) -> None:
    """Sectors like the real DB: fd6_forms / fd7_forms / fc1_forms.subject_id is varchar -> project_subjects.id,
    mostly one id, sometimes a list ('7,5,1', up to every sector), sometimes empty; FC-1 once says 'Others'.
    FD-6 gets a status (Accepted, some Review / forward). Added after the other tables (ALTER + UPDATE) with its
    own RNG, so the rest of the demo data does not change."""
    con.execute("CREATE TABLE project_subjects(id INTEGER PRIMARY KEY, name TEXT, name_bn TEXT, status INT)")
    for i, (name, bn_name, active) in enumerate(SECTORS, 1):
        con.execute("INSERT INTO project_subjects VALUES (?, ?, ?, ?)", (i, name, bn_name, active))
    n = len(SECTORS)
    weights = [9, 7, 2, 3, 8, 8, 2, 4, 2, 5, 1, 1, 2, 2]
    con.execute("ALTER TABLE fd6_forms ADD COLUMN status TEXT")
    for t in ("fd6_forms", "fd7_forms", "fc1_forms"):
        con.execute(f"ALTER TABLE {t} ADD COLUMN subject_id TEXT")
        for (rid,) in con.execute(f"SELECT id FROM {t}").fetchall():
            r = Q.random()
            if r < 0.04:
                sid = ""
            elif r < 0.07:
                sid = ",".join(str(x) for x in sorted(Q.sample(range(1, n + 1), Q.choice([2, 3, n]))))
            else:
                sid = str(Q.choices(range(1, n + 1), weights=weights)[0])
            if t == "fc1_forms" and rid == 5:
                sid = "Others"
            con.execute(f"UPDATE {t} SET subject_id = ? WHERE id = ?", (sid, rid))
    for (rid,) in con.execute("SELECT id FROM fd6_forms").fetchall():
        con.execute("UPDATE fd6_forms SET status = ? WHERE id = ?", ("Accepted" if rid % 25 else Q.choice(["Review", "forward"]), rid))


def _seed_project_areas(con, Q: random.Random) -> None:
    """BA FD-6 data like the real DB. fd6_form_prokolpo_areas: IDs as text, one row per project x place x project year
    ('১ম বছর', '২য় বছর', or '1'), the same beneficiaries every year, a different allocation per year, some exact
    duplicate uploads, a 'Not Found' district, about half the projects without any area, and a men / women /
    children split on a few rows only. s_d_g_development_goals: type 'fd6' (fc1_form_id = FD-6 id), several rows
    per goal (targets), goal '3' or a JSON list '["3"]', some junk; plus FC-1 rows that must be ignored.
    Own RNG, added after the other tables."""
    con.execute("CREATE TABLE fd6_form_prokolpo_areas(id INTEGER PRIMARY KEY, fd6_form_id INT, division_name TEXT, district_name TEXT, "
                "upozila_name TEXT, allocated_budget TEXT, number_of_beneficiaries TEXT, beneficiaries_male TEXT, beneficiaries_female TEXT, "
                "beneficiaries_children TEXT, beneficiaries_others TEXT, beneficiaries_special_needs TEXT, prokolpo_year TEXT)")
    con.execute("CREATE TABLE s_d_g_development_goals(id INTEGER PRIMARY KEY, fc1_form_id INT, type TEXT, goal TEXT, target TEXT)")
    dists = con.execute("SELECT id, division_id FROM districts").fetchall()
    upz = {}
    for uid, did in con.execute("SELECT id, district_id FROM upazilas").fetchall():
        upz.setdefault(did, []).append(uid)
    years = ["১ম বছর", "২য় বছর", "৩য় বছর"]
    aid = gid = 0

    def area(fid, div, dist, up, budget, ben, split, year):
        nonlocal aid
        aid += 1
        m, f, c = split or ("", "", "")
        con.execute("INSERT INTO fd6_form_prokolpo_areas VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (aid, fid, div, dist, up, budget, ben, m, f, c, "3" if split else "", "1" if split else "", year))

    for (fid,) in con.execute("SELECT id FROM fd6_forms ORDER BY id").fetchall():
        if Q.random() < 0.45:
            pass                                                   # no area data, like most real projects
        else:
            n_years = Q.choice([1, 1, 2, 3])
            for _ in range(Q.choice([1, 1, 2, 3])):
                did, dv = Q.choice(dists)
                up = str(Q.choice(upz[did])) if did in upz and Q.random() < 0.75 else None
                ben = Q.randint(50, 20000)
                split = None
                if Q.random() < 0.08:
                    m = ben // 3
                    split = (str(m), str(ben // 3), str(ben - 2 * m - 4))
                dist_t = "Not Found" if fid == 7 else str(did)
                for y in range(n_years):
                    yr = years[y] if fid % 9 else str(y + 1)
                    budget = f"{Q.randint(1, 90) * 50000:,}" if fid % 11 == 0 else str(Q.randint(1, 90) * 50000)
                    area(fid, str(dv), dist_t, up, budget, str(ben), split, yr)
                    if Q.random() < 0.06:                          # exact duplicate upload
                        area(fid, str(dv), dist_t, up, budget, str(ben), split, yr)
        if Q.random() < 0.7:
            for g in Q.sample(range(1, 18), Q.choice([1, 2, 3])):
                for _ in range(Q.choice([1, 2])):                  # one row per target
                    gid += 1
                    txt = f'["{g}"]' if fid % 13 == 0 else ("" if fid % 29 == 0 else str(g))
                    con.execute("INSERT INTO s_d_g_development_goals VALUES (?, ?, ?, ?, ?)", (gid, fid, "fd6", txt, f"{g}.1"))
    for k in range(1, 30):                                         # FC-1 SDG rows reuse ids: must not count for FD-6
        gid += 1
        con.execute("INSERT INTO s_d_g_development_goals VALUES (?, ?, ?, ?, ?)", (gid, k, "fc1", "1", "1.1"))


def _seed_renewals(con, Q: random.Random, today: date) -> None:
    """FD-1 / FD-8 columns like the real DB: fd_one_forms.final_registration_number (bigint certificate number, missing
    for a few), primary_organization_date (varchar, almost always empty), and a few FD-8 renewal applications in
    ngo_renew_infos (most expired NGOs have none, as in the real data). Own RNG, added by ALTER + UPDATE."""
    con.execute("ALTER TABLE fd_one_forms ADD COLUMN final_registration_number INTEGER")
    con.execute("ALTER TABLE fd_one_forms ADD COLUMN primary_organization_date TEXT")
    con.execute("CREATE TABLE ngo_renew_infos(id INTEGER PRIMARY KEY, fd_one_form_id INT, status TEXT, reg_start_date TEXT, "
                "reg_end_date TEXT, created_at TEXT)")
    rid = 0
    for nid, reg, start, end in con.execute("SELECT id, registration_number_given_by_admin, reg_start_date, reg_end_date "
                                            "FROM fd_one_forms").fetchall():
        final = None if nid % 37 == 0 else int(reg) + (1 if nid % 50 == 0 else 0)   # a few differ from the admin number
        founded = None
        if start and Q.random() < 0.12:
            founded = (date.fromisoformat(start) - timedelta(days=Q.randint(200, 6000))).isoformat()
        con.execute("UPDATE fd_one_forms SET final_registration_number = ?, primary_organization_date = ? WHERE id = ?",
                    (final, founded, nid))
        if end and Q.random() < 0.15:
            for _ in range(Q.choice([1, 1, 2])):
                rid += 1
                made = today - timedelta(days=Q.randint(5, 600))
                con.execute("INSERT INTO ngo_renew_infos VALUES (?, ?, ?, ?, ?, ?)",
                            (rid, nid, Q.choice(["Ongoing", "Submitted", "Accepted", None]), None, None,
                             f"{made.isoformat()} {Q.randint(8, 17):02d}:{Q.randint(0, 59):02d}:00"))


def _expert_sex(eid: int, male: bool) -> str:
    """Like the real fd9_male_or_female: mostly MALE/FEMALE, some Bangla, a few blanks."""
    if eid % 29 == 0:
        return ""
    if eid % 11 == 0:
        return "পুরুষ" if male else "নারী"
    return "MALE" if male else "FEMALE"


# Spellings seen in the real fd9_nationality_or_citizenship / country_of_origin (free text).
# Written here independently of app/semantic/country_map.yaml so tests check the map, not copy it.
MESSY_COUNTRY = {"United States": ["American", "আমেরিকান", "USA", "U.S.A"], "South Korea": ["Republic of Korea", "Korean", "দক্ষিণ কোরিয়ান"],
                 "United Kingdom": ["BRITISH", "UK", "বৃটিশ"], "Germany": ["Deutsch", "German"], "India": ["Indian", "ভারতীয়"],
                 "Japan": ["Japanese", "জাপানিজ"], "Netherlands": ["Nederlandse", "Dutch"], "France": ["FRANCAISE", "FRENCH"],
                 "Nepal": ["Nepalese", "নেপালি"], "Philippines": ["FILIPINO"], "China": ["Chinese"], "Canada": ["Canadian"]}


def _messy_country(country: str, k: int) -> str:
    """Like the real data: often a nationality word, English or Bangla, in any case; sometimes junk."""
    if k % 31 == 0:
        return "NF"
    opts = MESSY_COUNTRY.get(country)
    if opts and k % 3:
        return opts[k % len(opts)]
    return country


def _messy_origin(i: int) -> str:
    return "Bangladesh." if i % 9 == 0 else "বাংলাদেশ" if i % 13 == 0 else "not found" if i % 37 == 0 else "Bangladesh"


def _text_date(d: date, k: int) -> str:
    """Like the real fd6_forms dates: mostly M/D/YYYY, some D/M/YYYY (day > 12), some ISO, a little junk."""
    if k % 37 == 0:
        return f"{d.day}{d.day}/{d.month}/{d.year}"          # e.g. 311/12/2024 -> unparseable
    if k % 11 == 0:
        return d.isoformat()
    if k % 7 == 0 and d.day > 12:
        return f"{d.day}/{d.month:02d}/{d.year}"
    return f"{d.month}/{d.day}/{d.year}"


def _ngo_status(i: int, cancelled: bool) -> str:
    if cancelled:
        return "cancelled"
    return "Submitted" if i % 29 == 0 else "Ongoing" if i % 31 == 0 else "Accepted"


def _app_type(eid: int) -> str:
    """Like the real fd9_date_of_appointment: an application type code, not a date."""
    return ("EXTENTION" if eid % 3 == 0 else "নতুন" if eid % 13 == 0 else "REPLACE" if eid % 17 == 0
            else "" if eid % 19 == 0 else "NEW")


def build(path: Path, seed: int = 20261103, n_ngos: int = 140) -> dict:
    R = random.Random(seed)
    today = date.today()
    wpick = lambda items: R.choices([x[0] for x in items], weights=[x[1] for x in items])[0]
    rdate = lambda a, b: a + timedelta(days=R.randint(0, max(0, (b - a).days)))
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()
    con = sqlite3.connect(path)
    con.executescript(SCHEMA)
    ins = lambda t, row: con.execute(f"INSERT INTO {t} VALUES ({','.join('?' * len(row))})", row)

    dists, upz = [], {}
    did = uid = 0
    for i, (en, b) in enumerate(DIVISIONS, 1):
        ins("divisions", (i, 10 + i, en, b, ""))
    for dv, lst in DISTRICTS.items():
        for en, b in lst:
            did += 1
            dists.append({"id": did, "div": dv, "en": en, "b": b})
            ins("districts", (did, 100 + did, dv, en, b))
            for ue, ub in UPAZILAS.get(en, []):
                uid += 1
                upz.setdefault(did, []).append(uid)
                ins("upazilas", (uid, 1000 + uid, did, ue, ub))
    for i, c in enumerate(COUNTRIES, 1):
        ins("countries", (i, *c[:5]))
    # the real table lists Bangladesh too (NGO country of origin); kept out of COUNTRIES so experts stay foreign
    ins("countries", (len(COUNTRIES) + 1, "BD", "Bangladesh", "বাংলাদেশ", "Bangladeshi", "বাংলাদেশী"))
    donor_ids = {}
    for i, (name, _) in enumerate(DONORS, 1):
        donor_ids[name] = i
        ins("donors", (i, name, ""))

    hot = {"Dhaka": 45, "Cox's Bazar": 22, "Chattogram": 9}
    warm = {"Khulna", "Sylhet", "Rajshahi", "Rangpur", "Gazipur", "Satkhira", "Kurigram", "Bhola"}
    dist_w = [(d, hot.get(d["en"], 3 if d["en"] in warm else 1)) for d in dists]
    combos = [(a, b) for a in P1 for b in P2]
    R.shuffle(combos)
    pid = eid = doi = 0
    for i in range(min(n_ngos, len(combos))):
        (b1, e1), (b2, e2) = combos[i]
        d = wpick(dist_w)
        foreign = R.random() < 0.26
        up = R.choice(upz[d["id"]]) if d["id"] in upz and R.random() < 0.7 else None
        start = rdate(date(2009, 1, 1), today - timedelta(days=20))
        end = _add_months(start, 120)
        if end < today and R.random() < 0.6:
            end = _add_months(end, 120)
        if R.random() < 0.05:
            end = today + timedelta(days=R.randint(0, 80))
        status = _ngo_status(i + 1, R.random() < 0.04)
        in_process = status in ("Submitted", "Ongoing")
        no_end = in_process or (i + 1) % 17 == 0
        ins("fd_one_forms", (i + 1, "Foreign" if foreign else "Local", str(1100 + i), f"{e1} {e2}",
                             None if i % 3 == 0 else f"{b1} {b2}",      # Bangla name often missing, like the real DB
                             d["div"], d["id"], up,
                             _messy_country(R.choice(COUNTRIES)[1], i) if foreign else _messy_origin(i + 1), _head_gender(R.random()),
                             str(round(math.exp(15 + R.random() * 5))), status,
                             None if in_process else start.isoformat(), None if no_end else end.isoformat()))
        for k in range(int(R.random() * (5 if foreign else 3.4))):
            pid += 1
            theme = "রোহিঙ্গা মানবিক সহায়তা" if d["en"] == "Cox's Bazar" and R.random() < 0.55 else R.choice(THEMES)
            appr = rdate(date(max(2018, start.year), 1, 1), today - timedelta(days=5))
            st = appr + timedelta(days=R.randint(15, 55))
            en_ = _add_months(st, 12 * R.randint(1, 5))
            area = R.choice([d["b"], d["b"], R.choice(dists)["b"]])
            pname = f"{theme} প্রকল্প ({area})" + (f" - {BN_DIG[k + 1]}" if k else "")
            budget = round(math.exp(15.4 + R.random() * 4.2))
            ins("fd6_forms", (pid, i + 1, pname, _text_date(appr, pid), _text_date(st, pid + 1), _text_date(en_, pid + 2), str(budget),
                              str(round(budget / (800 + R.random() * 6000))), None))
            # donors: 0-3 per project, one row per budget year (so a naive join would double budgets)
            for dn in dict.fromkeys(wpick(DONORS) for _ in range(pid % 4)):
                for yr in range(1 + pid % 2):
                    doi += 1
                    ins("donor_organization_information", (doi, pid, donor_ids[dn], str(st.year + yr), None))
            ne = int(R.random() * ((8 if d["en"] == "Cox's Bazar" else 5.5) if foreign else 2.2))
            for _ in range(ne):
                eid += 1
                c = wpick([(c, c[5]) for c in COUNTRIES])
                given, last, rev = NAMES.get(c[1], NAMES["_"])
                male = R.random() < 0.61
                gi = R.randrange(len(given) // 2) * 2 + (0 if male else 1)
                surname = R.choice(last)
                name = f"{surname} {given[gi]}" if rev else f"{given[gi]} {surname}"
                dob = today - timedelta(days=int((26 + R.random() * 38) * 365.25))
                appt = rdate(st, min(en_, today))
                to = _add_months(appt, 12 + R.randint(0, 12))
                if R.random() < 0.06:
                    to = today + timedelta(days=R.randint(0, 45))
                # approved period on the FD-9 form; real data has 'NF' / '' and some D/M/YYYY
                if eid % 23 == 0:
                    to_txt = "NF"
                elif eid % 10 == 0 and to.day > 12:
                    to_txt = f"{to.day}/{to.month:02d}/{to.year}"
                else:
                    to_txt = to.isoformat()
                issue_txt, exp_txt = _passport_dates(eid, today)
                ins("fd9_forms", (eid, i + 1, name, dob.isoformat(), f"{c[0]}{R.randint(1000000, 9999999)}", _expert_sex(eid, male),
                                  _messy_country(c[1], eid), R.choice(POSITIONS), None, pname, _app_type(eid), appt.isoformat(), to_txt,
                                  issue_txt, exp_txt))
    n_relief = _seed_fd7(ins, random.Random(seed + 7), today, dists, upz, min(n_ngos, len(combos)))
    n_fc1 = _seed_fc1(ins, random.Random(seed + 11), today, min(n_ngos, len(combos)), len(DONORS))
    n_fd2 = _seed_fd2(ins, con, random.Random(seed + 13), today)
    _seed_sectors(con, random.Random(seed + 17))
    _seed_renewals(con, random.Random(seed + 19), today)
    _seed_project_areas(con, random.Random(seed + 23))
    con.commit()
    con.close()
    return {"ngos": min(n_ngos, len(combos)), "projects": pid, "experts": eid, "donor_rows": doi, "relief_projects": n_relief, "fc1_donations": n_fc1, "fd2_rows": n_fd2}
