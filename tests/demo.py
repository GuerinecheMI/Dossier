"""Dossier with invented data, for screenshots and tests. Nothing here is a real person, company or job.

python tests/demo.py [--port 8770] [--data folder]
"""
import argparse
import hashlib
import html
import json
import math
import struct
import sys
import tempfile
import threading
import time
import zlib
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import applyqueue, polish, reader, replies, sources  # noqa: E402
from app.db import Store, now  # noqa: E402
from app.server import App, clean_profile, clean_settings, make_server  # noqa: E402
try:
    from app import logos
except ImportError:
    logos = None

SITE = "https://example.com/"
MARK = "demo.txt"  # says that a data folder was made here, so real data is never opened by mistake

PERSON = {
    "first_name": "Lina", "last_name": "Benali", "full_name": "Lina Benali", "email": "lina@example.com", "phone": "+213 000 00 00 00",
    "city": "Algiers", "country": "Algeria", "linkedin": SITE + "in/lina-benali", "github": SITE + "code/lina-benali", "website": "https://example.org/lina",
    "headline": "Telecom engineering student, networks and embedded systems",
    "intro": "I'm a fourth-year telecom engineering student in Algiers, and I like work where networks meet small devices",
    "summary": "Telecom engineering student who sets up small networks, writes Python tools to watch them and builds ESP32 devices that report over MQTT. "
               "Used to explaining technical things to people who don't work with them, in Arabic, French or English.",
    "availability": "I can work 20 hours a week during the semester and full weeks from July to September", "years_experience": "1",
    "facts": {"work_in": ["Algeria"], "pay": "900 EUR a month", "start": "Two weeks after an offer", "adult": "Yes"},
    "skills": ["Networking", "TCP/IP", "VLAN", "OSPF", "Linux", "Wireshark", "Python", "C++", "Embedded systems", "ESP32", "MQTT", "Git", "Technical support", "Translation"],
    "projects": [
        {"name": "Lab network monitor", "summary": "A Python service on a small Linux machine that checks 24 switches in the school lab and sends a message when one stops answering",
         "link": SITE + "code/lab-monitor", "skills": ["Python", "Linux", "Networking"]},
        {"name": "Greenhouse sensor node", "summary": "An ESP32 board that measures soil moisture and temperature, sleeps between readings and publishes them over MQTT",
         "link": SITE + "code/greenhouse-node", "skills": ["ESP32", "C++", "MQTT", "Embedded systems"]},
        {"name": "Three-site routing lab", "summary": "A virtual network with three sites, VLANs and OSPF, with a written guide for breaking it and repairing it",
         "link": SITE + "code/routing-lab", "skills": ["OSPF", "VLAN", "Networking", "Wireshark"]},
        {"name": "Bus stop display", "summary": "A small screen for the campus stop that shows the next departures, written in C++ with updates over Wi-Fi",
         "link": "", "skills": ["C++", "ESP32", "Git"]}],
    "experience": [
        {"title": "Network intern", "place": "Noorlane Relay, Algiers", "dates": "Jul 2026 to Sep 2026",
         "bullets": ["Labelled and documented 60 network ports in two offices", "Set up VLANs for guests and phones with a senior technician",
                     "Wrote a Python script that saves switch configurations every night"], "skills": ["Networking", "VLAN", "Python"]},
        {"title": "Student IT assistant", "place": "Sample Institute computer lab, Algiers", "dates": "Oct 2025 to Jun 2026",
         "bullets": ["Helped students and teachers with accounts, printers and Wi-Fi, about 15 requests a week", "Reinstalled 30 Linux workstations before exams",
                     "Translated the lab guide from French to Arabic and English"], "skills": ["Technical support", "Linux", "Translation"]}],
    "education": [{"title": "Engineering degree in telecommunications, year 4 of 5", "place": "Sample Institute of Telecommunications, Algiers", "dates": "2023 to 2028",
                   "notes": "Networks, signal processing, embedded systems, radio links"}],
    "languages": [{"name": "Arabic", "level": "Native"}, {"name": "French", "level": "Fluent"}, {"name": "English", "level": "Good working level"}],
    "preferences": {"titles": ["Network Engineer", "NOC Technician", "Embedded Developer"], "keywords": ["IoT", "Telecom", "Networking", "Embedded", "Technical Support", "Translator"],
                    "searches": ["network engineer", "embedded", "technical support", "arabic"], "job_types": ["Part-time", "Internship", "Contract"],
                    "regions": ["Africa", "EMEA", "MENA"], "exclude": ["commission only"]}}

# ---------- companies: heading style, about, what they offer, how to apply ----------

COMPANIES = {
    "Norvelo Networks": (0, "Norvelo Networks runs the wide area network of around 400 small clinics, schools and shops. We are 38 people in nine countries. Our customers rarely have an IT person of their own, so when a line goes down they call us and expect a clear answer from somebody who knows their site.",
        "Remote work with a paid desk near you if you prefer one|Lab equipment that you can keep at home|Four weeks of paid leave plus local holidays|A yearly budget of 800 euros for courses and exams",
        "Send your CV and a few lines about a network problem you solved, at work or at home. We answer everybody within ten days. There is one call of 30 minutes, then a practical exercise in our lab that takes about an hour."),
    "Tamzirel Telecom": (2, "Tamzirel Telecom builds radio links and fibre access for towns that the larger operators have left for later. The company was started by three field technicians in 2014 and still has more ladders than meeting rooms. About 120 people work here today, most of them close to the network.",
        "Transport or a transport allowance|Lunch on working days|Training on fibre splicing and radio planning|A phone and laptop for work",
        "Write to jobs@example.com with your CV in French, Arabic or English and tell us when you could start. Candidates we keep are invited to our office for a conversation with the team and a visit of the operations room."),
    "Kestrivane": (1, "Kestrivane makes battery powered sensors for cold rooms, warehouses and delivery vans. A device leaves our workshop with a battery that should last five years, which keeps the firmware team honest. We ship to 21 countries and answer every support ticket ourselves.",
        "Flexible hours around a two hour overlap with Central European Time|Development boards and a logic analyser sent to your home|Two team weeks a year, travel paid|Paid public holidays where you live",
        "Apply with a CV and a link to something you built, even if it is unfinished. After a first call you get a small paid task on real hardware, which we post to you. The whole process takes about three weeks."),
    "Ostrellic Robotics": (3, "We build slow, careful robots that carry linen and meals through hospital corridors. Fourteen of them work every night in four hospitals. The team is 27 people, half of them engineers, and everybody spends one night a year walking behind a robot to see what really happens.",
        "Remote or in our workshop, as you like|A yearly hardware budget of 600 euros|Working hours that you set with your team|Paid time to give back to open source projects",
        "Send us a short note and a CV through the form. You will talk to two engineers, visit the workshop by video and get an answer within a week of the last call. We tell you why if it is a no."),
    "Palmoraq Energy": (4, "Palmoraq Energy installs and watches solar pumps for farms. More than 3,000 pumps report their pressure, power and water flow every ten minutes, often over a weak mobile signal. When the numbers look wrong, our team calls the farmer before the field dries out.",
        "Pay in euros or dollars, monthly|Remote work with two trips a year to a pilot farm|Internet allowance of 40 euros a month|Eighteen days of paid leave for contractors after six months",
        "Fill in the form and attach your CV. Please say which hours you usually work and how good your connection is, since some of our calls are with people in the field. We read applications every Monday."),
    "Quillfennic Translations": (1, "Quillfennic Translations is a group of 60 linguists who work on manuals, medical leaflets and museum texts. Every text is translated by one person and read by another. We do not ask for free samples and we pay within 15 days of an invoice.",
        "Rates agreed before each project|Steady work with the same few clients|A second reader on every text|A glossary team that answers questions the same day",
        "Send your CV, your language pairs and your usual rate. If it looks like a match we order one paid page as a test, corrected by two of our reviewers. You receive their comments whatever we decide."),
    "Bluvanter Cloud": (0, "Bluvanter Cloud hosts web shops and booking systems for about 2,500 small businesses. We own our servers in three data centres and run almost everything on open source software. Our support team sits next to the people who run the platform, also in the chat.",
        "Fully remote since the first day|Shifts published six weeks ahead|A laptop of your choice|Extra pay for evenings and weekends|Time each week for learning",
        "Use the form on this page. We read every application ourselves and never use automatic filters. Expect a written exercise with three support tickets, a call with the team lead and a final call with two future colleagues."),
    "Driftlarken Studio": (3, "Driftlarken Studio makes short documentaries and explainers for science museums, universities and public broadcasters. We are nine people and a very old dog. Most of our films are between three and eight minutes long and are published in at least four languages.",
        "Paid per finished minute or per day, your choice|Credits in every film you work on|Fast feedback from one editor, never a committee|Our sound library and licences are yours to use",
        "Send two links to work you are proud of and tell us what exactly you did on them. No long letter is needed. We book a short call, then start with one paid film before we plan anything longer."),
    "Zephandrix Devices": (2, "Zephandrix Devices designs radio modules and gateways that other companies build into their own products. Our modules sit in water meters, parking sensors and beehives. The firmware team has eleven people and releases a new version on the first Tuesday of every month.",
        "Remote work inside a three hour time difference|A complete test bench at home|Conference tickets and travel once a year|A mentor during the first six months",
        "Apply with your CV and, if you have one, a link to code you are happy to discuss. The first interview is about your past work, the second is a pair programming session on a small driver. We do not ask puzzle questions."),
    "Mirebrooken IT": (4, "Mirebrooken IT looks after computers and accounts for 90 charities and small offices. People come to us because they had enough of being told to restart their computer. We measure ourselves on problems that never come back, not on the length of a call.",
        "Fixed weekly hours, agreed with you|Remote work from any country with a stable connection|Paid training for the first four weeks|Extra day off on your birthday",
        "Write to work@example.com with your CV and answer one question: how would you explain two step sign-in to somebody who is afraid of it? A few sentences are enough. We reply to everybody."),
    "Solvantique Grid": (0, "Solvantique Grid writes the software that helps city power networks deal with solar roofs and electric cars. Eleven utilities use it every day. Mistakes here can switch off a street, so we review everything twice and nobody deploys on a Friday.",
        "Remote inside the time zones listed above|Health cover for you and your family|Six weeks of paid leave|A four day week in July and August",
        "Send a CV through the form. You will have three conversations: one with the hiring lead, one technical, one with people from a customer project. We share the questions in advance so that you can prepare."),
    "Ferrowicken Labs": (1, "Ferrowicken Labs tests connected products before they reach the shops. Manufacturers send us door locks, baby monitors and heating controls, and we try to break them in every way a home could. Our reports are short, direct and sometimes unpopular.",
        "A home lab paid by us|Clear projects with a start and an end|A colleague to call when you are stuck|Published research under your own name when the client agrees",
        "Tell us about a device you took apart and what you learned. Add your CV and your availability for the next three months. We reply within a week and start with a small paid project."),
    "Orbennale": (3, "Orbennale is a language app for people who move to a new country for work. Lessons are made of real situations: the bank, the doctor, the first day on a site. About 200,000 people use it each month and most of them pay nothing at all.",
        "Work from anywhere, at the hours you like|Pay per approved lesson or per hour|A clear style guide and a friendly editor|Free access to every course for you and two friends",
        "Send your CV and a sample of five sentences that you would teach on the first day in a new city. We answer within two weeks. The next step is one paid lesson."),
    "Tildermossen": (4, "Tildermossen makes a small accounting program for shops and craftspeople. It is boring in the best sense: it opens quickly, it never loses a receipt and it has not changed colour in ten years. The company belongs to its 33 employees.",
        "A share of the profit every year|Remote work or our office above the bakery|Thirty days of paid leave|No meetings on Wednesdays",
        "Email your CV to people@example.com. Please do not write a formal letter, a few honest lines are better. We invite five people for each opening and tell the others within two weeks."),
    "Vantrelis Voice": (0, "Vantrelis Voice runs phone systems for call centres, hotels and taxi companies. Around four million calls pass through our platform on a normal day. We are 75 people, spread from Lisbon to Nairobi, and work in English with a lot of French on the side.",
        "Remote contract with paid leave|Headset, screen and chair paid by us|Certification exams paid, also the second try|On-call weeks paid on top, at most one in six",
        "Apply through the form with your CV. We start with a call of 20 minutes to check that we mean the same job, then a session where we debug a call trace together. You hear from us within five working days after each step."),
    "Wexmooren Logistics": (2, "Wexmooren Logistics moves spare parts between ports, warehouses and repair shops in 14 countries. Our own IT team of 20 people runs the scanners, the tracking platform and the networks in the warehouses. The work is practical and the results are visible the same day.",
        "Permanent contract after the trial period|Local health cover|A travel budget for site visits|Internal moves encouraged after one year",
        "Please apply online with a CV of two pages at most. Shortlisted candidates have a video interview with the IT lead and a site visit, on location or by video. References are only checked at the end, with your agreement."),
    "Yarrowpeaken": (3, "Yarrowpeaken sells one thing: a weather station for mountain huts and small ski areas. It is made by hand, survives lightning most of the time and sends its data over whatever network it finds. We are six people, so your work will be noticed on day one.",
        "A lot of freedom and little paperwork|Your own station for your roof|Part-time is normal here, half of us do it|One week together in the mountains each September",
        "Write us an email at hello@example.org with a CV or a link to your work. We will call you, talk for as long as it is interesting and decide together on a first month."),
    "Cindraluxen": (1, "Cindraluxen makes lighting for theatres and concert halls, controlled over ordinary network cables. Our controllers are used on tour, where they get dropped, rained on and blamed for everything. Good documentation and calm support matter as much to us as good hardware.",
        "Remote work with travel only if you want it|Tickets to shows that use our lights|Hardware for your home lab|Paid overtime, and not much of it",
        "Send your CV with a short description of the most confusing technical problem you ever explained to someone. We hold two video calls and make an offer, or give a clear reason, within two weeks."),
    "Brontalis Systems": (2, "Brontalis Systems operates networks for railway stations, bus depots and ferries. Screens, ticket gates and speakers all depend on them. The operations centre is staffed day and night, and the engineers who design a site also answer the phone when it breaks.",
        "Shift bonus and paid breaks|Annual medical check|Forty hours of training each year|Clear steps from technician to engineer",
        "Apply with your CV and a copy of any certificate you want us to consider. The interview lasts one hour and includes a drawing exercise: you sketch a small network and we ask what happens when parts of it fail."),
    "Openfjorda": (0, "Openfjorda is a non-profit that keeps free mapping tools for rescue teams alive. Our software is used after floods and earthquakes, often on old phones without a connection. Four people are paid, around 90 volunteers help, and everything we write is public.",
        "Fully remote and flexible hours|A stipend or salary, stated for each role|Mentoring by long-time contributors|Travel support for one community meeting a year",
        "Open the form and tell us which part of the work attracts you. Links to public contributions help but are not needed. We choose people in small groups twice a year and give feedback to every applicant."),
    "Saharinel Connect": (4, "Saharinel Connect brings internet to villages, camps and road stations with a mix of satellite, radio and patience. We run 210 sites from an operations room in Algiers and a smaller one in the south. Our technicians speak with site owners in Arabic, Tamazight and French.",
        "Contract under Algerian law|Transport and lunch covered|Travel allowance for site visits|Training with the equipment makers",
        "Send your CV to recrutement@example.com and mention the city you live in. Interviews take place in Algiers or by video. Students can ask for a schedule that fits their exams."),
    "Marovanti": (1, "Marovanti connects travellers with small guest houses in 30 countries. Our support team answers in eleven languages and solves most questions in one message. We grew slowly on purpose and have been profitable since 2019.",
        "Remote work, two fixed shifts to choose from|Paid training and a buddy for the first month|Travel credit of 500 euros a year|Paid sick leave for contractors too",
        "Apply through the form in the language you would work in. We send a short writing exercise, then invite you to a call with the team lead. You can expect a decision within two weeks of applying."),
    "Pellindra Health": (3, "Pellindra Health makes a simple tablet that helps nurses record home visits. It works offline, in twelve languages, and has replaced a lot of paper. We are careful with data because it belongs to people who are ill, and careful with our team for the same reason.",
        "Remote first, with small offices in two cities|Private health cover|Twenty eight days of paid leave|Parental leave for every parent",
        "Send your CV through the form. We remove names and photos before the team reads it. There are two interviews and one practical task that we pay for. Tell us if you need any adjustment."),
    "Grenvolte": (4, "Grenvolte designs chargers for electric bicycles and shared scooters. More than 9,000 of our charging points stand outside, in rain and heat, and call home every hour. The electronics, the firmware and the web dashboard are all made by one team of 19.",
        "Hardware and tools sent to your home|Pay reviewed every January|Remote work with a visit to the factory each spring|A bicycle, of course",
        "Use the form and attach your CV. Add a photo or a link if you have built something with a microcontroller. We talk once about you, once about circuits and once about money, in that order."),
    "Luntrasse Media": (0, "Luntrasse Media produces training videos for hospitals, airlines and factories. Safety rules are not the most exciting subject, which is why we work hard on rhythm, sound and clear pictures. Each year we publish around 300 videos in up to 15 languages.",
        "Remote projects with fair deadlines|Paid revisions after the second round|Licences for the editing software|A producer who protects you from late changes",
        "Send a short reel and your day rate. If we like your work we propose one project with a fixed budget. After that we usually plan two or three months ahead with the same people."),
}

# One more part for each company: how the work feels from the inside.
DAYS = {
    "Norvelo Networks": "The day starts with a short written round: what broke, what is planned, who needs help. Most work happens in tickets and in a shared lab where every change is tried first. We have one video meeting a week. When something goes wrong we write a report without names, because nearly every mistake is a missing step in a procedure.",
    "Tamzirel Telecom": "The team is a mix of people with thirty years in the field and people who finished school last summer, and both sides learn. Shifts are planned a month ahead and can be swapped among colleagues. Tools are in good condition, vehicles are checked every month, and nobody climbs a mast alone or in bad weather. We take that last rule seriously.",
    "Kestrivane": "We plan in blocks of three weeks and leave the last days of each block for repairs and documentation. There is a written summary every Friday and no daily meeting. Everyone has the same devices on the desk, so a question can be tested in minutes. When a customer reports a fault, the person who wrote the code joins the conversation.",
    "Ostrellic Robotics": "Work is planned on Mondays and shown on Thursdays, usually with a robot that does something unexpected. We write short notes after each night in a hospital and read them together. Safety comes before speed: a change is tested in the simulator, then in our corridor, and only then near patients. We ask each other for help early.",
    "Palmoraq Energy": "The team is spread over five countries and most talk happens in a shared chat in French, Arabic and English. A normal day has two quiet hours in the morning, a round of calls before noon and time for documentation later. In the hot months there is more to do, and we balance that with shorter weeks in winter.",
    "Quillfennic Translations": "Each project has one contact person who knows the client and answers questions. You receive the source text, the glossary and earlier translations before you agree to a date. We prefer a delay announced early to a text finished at three in the morning. Feedback from the second reader is always in writing and always explains the reason.",
    "Bluvanter Cloud": "Support and operations share one channel, one ticket system and one coffee fund. We write more than we talk, which helps across time zones. Each incident gets a public report on our status page within three days. New colleagues have a partner for the first eight weeks and only take tickets alone when both of them feel ready.",
    "Driftlarken Studio": "Every film has one editor, one writer and one scientist who checks the facts. Files are shared through our own server, so a decent connection matters more than a fast computer. We watch the first cut together in a call, collect all comments in one list and send it once. Nobody here works on Sundays.",
    "Zephandrix Devices": "Code is reviewed on the day it is written whenever possible. A rack with forty modules runs our tests all night and sends a report before breakfast. We keep meetings to Tuesday and Thursday, and everything decided there is written down. If a release is not ready on the first Tuesday, we say so and ship it a week later.",
    "Mirebrooken IT": "You work with a team of seven and share one queue of tickets. In the morning we look at what is open, in the afternoon we clear it. We keep a book of solutions that everybody edits. If a customer is rude, a colleague takes over, and that is never held against you. Once a month we spend a day on improving our own tools.",
    "Solvantique Grid": "Teams are small, between four and seven people, and each one looks after a complete part of the product. Every change is read by two others. We work in cycles of six weeks with a calm week in between. Customers visit us online twice a year and explain what helped them and what got in their way.",
    "Ferrowicken Labs": "A project starts with a call where we agree on the goal and the limits of the test. You then work alone or in a pair and share raw notes every second day. We never publish a weakness before the manufacturer had time to repair it. Reports are edited by a colleague who has not seen the device, so clear writing is half of the work.",
    "Orbennale": "Writers, speakers and testers work in the same online board, where each lesson moves from idea to audio in about ten days. Editors comment on the text, never on the person. We measure whether learners finish a lesson and whether they come back, and we share these numbers with everyone who worked on it.",
    "Tildermossen": "We release four times a year and spend the last two weeks before each release only on testing. Everybody answers support questions for one day a month, including the managing director. Decisions are written on one page and stay open for comments for three days. It sounds slow, but we rarely have to decide the same thing twice.",
    "Vantrelis Voice": "Each day begins with a look at failed calls from the night before. The support team, the platform team and the carrier team sit in the same online room, so an answer is seldom far away. We record how each larger fault was found and use these stories to train new people. You will read many of them in your first month.",
    "Wexmooren Logistics": "The team meets every morning for ten minutes and then spreads out over sites and screens. Large changes are done on Sunday mornings, when the halls are empty, and that time is given back during the week. You will wear safety shoes more often than a headset. Good contact with the shift leaders is worth more than any tool.",
    "Yarrowpeaken": "There is no department to hand things to, so everyone packs a box now and then. We talk every Monday for half an hour, write the rest in a shared notebook and meet in a hut once a year to repair the oldest station still running. Expect honest opinions, short decisions and a surprising number of photos of clouds.",
    "Cindraluxen": "Our support, hardware and documentation people work as one group of twelve. We plan around the season: spring and autumn are busy, January is for repairs and new ideas. Each new product is first tested in a small theatre that lets us in on Mondays. Problems from the road are collected in one list that is read every week.",
    "Brontalis Systems": "Two people are always on duty, and a third can be called in. At each handover both shifts go through the open points together. We practise a large outage twice a year, with real phones and a stopwatch, and talk about what we learned. Everyone has a say in the shift plan, and wishes for days off are nearly always possible.",
    "Openfjorda": "Discussions are public and in simple English, since most of us learned it as a second or third language. We answer new contributors within two days. Releases follow the needs of rescue teams and not a calendar. Twice a year we run an exercise with them, watch how our tools are used with gloves on, and change our plans accordingly.",
    "Saharinel Connect": "The operations room is staffed from six in the morning to midnight, and one person is on call at night. Each site has a file with photos, contacts and the best road to get there. On Sundays the technicians and the office plan the week together. We like people who ask a question before they drive 600 kilometres for nothing.",
    "Marovanti": "Each language has a small group with its own channel. A quiet period of thirty minutes in every shift is reserved for difficult cases. We do not count the seconds of a conversation, we look at whether the guest had to write again. Team leads still answer messages themselves for one shift a week and know how it feels.",
    "Pellindra Health": "We work in groups with one nurse, one designer and three or four engineers. Nurses decide whether something is useful, engineers decide how it is built. New versions go to two clinics first and stay there for two weeks. We write down every decision that touches personal data, and anybody may stop a release if something feels wrong.",
    "Grenvolte": "We build something new in the morning and repair something old in the afternoon, more or less. A test yard with twelve chargers stands behind the office and can be watched by camera from everywhere. Every fault from the street gets a number and an owner. When it is solved we add a test, so that it does not come back next winter.",
    "Luntrasse Media": "Each project has a producer, a calendar with real dates and a list of who approves what. We ask clients to collect their comments and send them once per round. Files follow the same names and folders in every project, which sounds dull and saves hours. After each film we ask the freelancers what we should do better.",
}

# Longer posts: extra parts, as (heading, text or list).
LONG = {
    "NOC Technician": (
        ("Your first three months", "In the first two weeks you visit the operations room during the day, meet the field teams and learn how our tools are connected. From the third week you join a shift with a partner who has worked here for years. After six weeks you take your first tickets from the alarm to the end, with your partner next to you. In the third month we look at your notes together and decide when you are ready for a shift of your own."),
        ("The shift plan", "We work in four groups: two day shifts, two night shifts, then four days off.|Night and holiday shifts are paid with a supplement.|The plan is published on the first day of the month before.|Students in their final year can start with day shifts only."),
        ("What we work with", "Routers and switches from three makers, radio links between 6 and 23 GHz, a monitoring system based on open source tools, a ticket system in French and a very large map. You do not need to know all of it. We care more about how you search for a fault and how you explain what you found."),
        ("A real example", "Last spring eleven sites went dark within a minute. The first idea was a broken fibre. The technician on duty noticed that all of them shared one battery type and that it had been the coldest night of the year. A field team replaced the batteries by noon, and we changed the order of our checks. That is the kind of thinking we are looking for.")),
    "Embedded Developer, part-time": (
        ("The device", "Our next sensor measures temperature, humidity and movement. It has an ESP32 class chip, a small screen that needs almost no power and two batteries that have to last for five years. It wakes up every four minutes, measures, decides whether something is worth sending and goes back to sleep. Between two messages it uses about as much energy as a wrist watch."),
        ("Your first tasks", "Measure one day in the life of the device and draw where the energy goes|Rewrite the driver of the humidity sensor, which works but which nobody understands|Build a test that cuts the power at random moments during an update|Suggest what we should do next, since you will know the device well by then"),
        ("How we share the work", "Two colleagues work full-time on firmware, one in Portugal and one in Tunisia. You choose your own hours as long as we can talk for an hour on Tuesdays and Thursdays. During exams or holidays we plan around you, if you tell us a month before. We write in English and nobody minds small mistakes."),
        ("Pay", "The hourly rate is between 18 and 26 euros, depending on experience, paid at the end of each month. The contract runs for a year and can become a full-time position if both sides want that. We pay the same rate in every country. The hardware we send you stays with you for as long as you work here, and the logic analyser is yours after six months.")),
    "IoT Support Engineer (solar pumps)": (
        ("A normal week", "On Monday you go through the pumps that behaved strangely during the weekend. From Tuesday to Thursday you follow open cases, call installers and prepare updates. On Friday you write a one page summary with the three most common faults. The engineering team reads it and answers on the same day."),
        ("Who you will speak with", "Farmers who want to know if the water will run tomorrow|Installers standing in the sun with a phone and a screwdriver|Our two data analysts, who like a well described problem|The hardware team, when a fault shows up more than three times"),
        ("Training", "You receive a complete pump controller for your desk and one week of training by video. In the second week you listen to calls, in the third you make them with a colleague on the line. After two months we travel together to a pilot farm, where you install a pump yourself. People who have done it once explain it very differently afterwards."),
        ("Good to know", "The contract is for twelve months and is usually extended. Pay is 1,100 to 1,400 euros a month for 30 hours, depending on experience. Saturday mornings are shared among six people, so your turn comes about every sixth week. Students are welcome if they can keep their hours stable outside the exam weeks.")),
    "Junior Network Engineer": (
        ("How you will grow", "During the first month you work through our lab guide and build a copy of a real customer site. In the second month you prepare changes and a colleague carries them out. From the fourth month you plan small sites from the first call to the final test. After a year most people choose a direction: routing, wireless, automation or customer design."),
        ("Tools you will meet", "Routers and switches from two makers, all configured from templates|A monitoring system with about 9,000 checks|Python scripts kept in Git, some elegant and some old|A lab with twelve devices that you may break as often as you like"),
        ("Hours and pay", "You choose fixed hours between 7:00 and 19:00 Central European Time. The pay is 17 to 22 euros an hour and is reviewed every January. During exams you can take up to four weeks off without pay, and we only ask you to tell us early. There is no on-call duty during the first year.")),
}

STYLES = (  # order of the parts and their headings
    (("about", "About {c}"), ("intro", "About the role"), ("tasks", "What you'll do"), ("needs", "What we're looking for"), ("nice", "Nice to have"), ("day", "How we work"), ("offer", "What we offer"), ("apply", "How to apply")),
    (("intro", ""), ("tasks", "Responsibilities"), ("needs", "Requirements"), ("nice", "Preferred qualifications"), ("offer", "Benefits"), ("about", "About us"), ("day", ""), ("apply", "Hiring process")),
    (("intro", "ABOUT THE ROLE"), ("tasks", "YOUR RESPONSIBILITIES"), ("needs", "YOUR PROFILE"), ("nice", "NICE TO HAVE"), ("offer", "WHAT WE OFFER"), ("about", "WHO WE ARE"), ("day", "A NORMAL WEEK"), ("apply", "HOW TO APPLY")),
    (("about", ""), ("intro", "The role"), ("tasks", "You will"), ("needs", "You have"), ("nice", "Great if you also have"), ("day", "Life at {c}"), ("offer", "What you get"), ("apply", "How we hire")),
    (("facts", ""), ("intro", "Overview"), ("about", "Why {c}"), ("day", ""), ("tasks", "Key duties"), ("needs", "Must have"), ("nice", "Good to have"), ("offer", "Perks"), ("apply", "To apply")),
)

# ---------- jobs ----------

FORMS = {"queued": "https://boards.greenhouse.io/example-norvelo/jobs/4000000017",
         "questions": "https://jobs.lever.co/example-kestrivane/00000000-0000-4000-8000-000000000021",
         "needs_you": "https://jobs.ashbyhq.com/example-vantrelis/00000000-0000-4000-8000-000000000034",
         "applied": "https://job-boards.greenhouse.io/example-zephandrix/jobs/4000000052"}
JOBS = []


def add(company, title, place, kind, days, source, intro="", tasks="", needs="", nice="", go=(), auto="", notes="", raw=None):
    """go: (folder, days since it was sent or moved, days since the last change). auto: state of its auto-apply row."""
    JOBS.append(dict(company=company, title=title, place=place, kind=kind, days=days, source=source, intro=intro, tasks=tasks, needs=needs,
                     nice=nice, go=go, auto=auto, notes=notes, raw=raw))


FULL, PART, CONTRACT, INTERN = "Full-Time", "Part Time", "Contractor", "Intern"

# networking
add("Norvelo Networks", "Junior Network Engineer", "Worldwide", PART, 5, "Greenhouse",
    "You join the team that keeps the sites of our customers connected. You start with changes that a colleague has prepared and move on to planning small sites yourself. The job is 20 to 24 hours a week and suits a student or a recent graduate.",
    "Configure switches and routers for new sites with VLAN and OSPF templates|Watch alerts and find out whether the line, the power or the configuration is at fault|Improve our Python scripts for backups and checks|Write down what you changed so that the next person understands it",
    "A solid base in TCP/IP, routing and switching|Some practice with Linux and the command line|Clear written English|The patience to test before you change something",
    "Python for small tools|Wireshark or another packet analyser|French or Arabic", go=("ready", 1), auto="queued", notes="Asked about exam weeks. They said hours can move.")
add("Norvelo Networks", "Senior Network Architect", "Worldwide", FULL, 9, "Greenhouse",
    "You own the design of our backbone and decide how it grows during the next three years. You lead a group of five engineers and present your plans to customers.",
    "Design the move from MPLS to an overlay network|Set standards for BGP, OSPF and security across all sites|Coach engineers and review their designs|Speak with carriers and hardware makers about contracts",
    "At least 8 years of experience with large networks|Deep knowledge of BGP, MPLS and Cisco or Juniper equipment|Experience leading technical projects|Fluent English", "A CCNP or comparable certificate|Ansible or Terraform")
add("Norvelo Networks", "Network Operations Intern", "Africa, Europe", INTERN, 2, "Himalayas",
    "This internship lasts four to six months, full-time or half days, and is paid from the first week. You sit with the operations team by video and learn how a network behaves on a good day and on a bad one.",
    "Follow alerts with an experienced engineer and write the first diagnosis|Draw maps of customer sites and keep them current|Test new switch templates in the lab|Present one improvement at the end of your stay",
    "You study telecommunications, networks or computer science|You know what a VLAN and a subnet are|You can explain a problem in English in a few sentences", "A home lab, real or virtual|A bit of Python")
add("Tamzirel Telecom", "NOC Technician", "Algiers, Algeria", FULL, 6, "Jobs4DZ",
    "The operations centre follows 1,100 radio links and 60 fibre nodes. As a technician on shift you see the first alarm, open the ticket and stay with it until service is back. New colleagues work with a partner for two months.",
    "Monitor links, routers and power supplies on the wall and in the ticket system|Call field teams and guide them on the phone|Restore configurations and test the service with the customer|Hand over the shift with a clear written summary",
    "A degree or final year in telecom or networks|Good knowledge of TCP/IP and routing|French and Arabic, spoken and written|Ready to work in shifts, nights included",
    "Linux command line|Experience with radio links|OSPF or MPLS basics", go=("interview", 16, 3), notes="Second interview on Thursday at 10:00 with the shift lead.\nBring: student card, questions about night shifts.")
add("Tamzirel Telecom", "Fibre Network Planning Assistant", "Oran, Algeria", CONTRACT, 11, "Jobs4DZ",
    "We are connecting two new districts and need somebody who enjoys maps as much as cables. The contract runs for eight months and can be extended. You work with one planner and three field teams.",
    "Prepare route plans and lists of material|Check drawings against photos from the field|Update the network inventory after each installation|Follow permits with the municipality",
    "Studies in telecom, civil engineering or a related field|Careful work with plans and tables|French and Arabic|A driving licence", "Knowledge of GPON|Python or Excel for sorting data")
add("Tamzirel Telecom", "Radio Link Field Engineer", "Tamanrasset, Algeria", FULL, 19, "Jobs4DZ",
    "You install and maintain microwave links in the south of the country. Expect long roads, clear skies and work that people thank you for. Rotations are four weeks on site and two weeks at home.",
    "Align antennas and measure signal quality|Replace radios, batteries and cables|Write a report with photos after each visit|Train local guards to do simple checks",
    "Experience in telecom field work|You are comfortable working at height|A driving licence and good health|Arabic, French is useful", "RF planning tools|First aid certificate", go=("skipped", 14))
add("Brontalis Systems", "Network Technician, night shift", "EMEA", CONTRACT, 4, "Remotive",
    "Trains stop at night, networks do not. You work three nights a week from home and watch the systems of 140 stations. Most nights are quiet, and the few that are not need a calm head.",
    "React to alarms within ten minutes|Restart, reroute or call the on-site team|Carry out planned changes between 01:00 and 04:00|Keep the log complete and readable",
    "Good understanding of switching, VLAN and routing|Experience with a monitoring tool|A quiet place to work and a stable connection|Good English", "Linux|French or Italian", go=("applied", 1, 1))
add("Brontalis Systems", "Network Support Engineer", "Stuttgart, Germany (on-site)", FULL, 13, "Jobicy",
    "You support the station networks in the south of Germany and drive to a site about twice a week. The contract is permanent.",
    "Solve second level tickets|Replace and configure Cisco switches|Plan maintenance with station managers|Keep diagrams up to date", "Three years of experience in network support|German at level B2|A driving licence|Knowledge of OSPF and VLAN", "Railway safety training")
add("Saharinel Connect", "Telecom Engineer, satellite and radio access", "Algiers, Algeria", FULL, 8, "Jobs4DZ",
    "You look after the radio and satellite side of 210 sites and prepare 40 new ones for next year. You share your time between the operations room and the field, about one trip a month.",
    "Calculate link budgets and choose equipment|Prepare router and modem configurations|Test new sites and sign them off|Analyse recurring faults and propose fixes",
    "An engineering degree in telecommunications, final year students welcome|Good knowledge of TCP/IP and radio basics|Arabic and French|Willing to travel", "Python for reports|Wireshark|English for contact with suppliers", go=("shortlist", 2))
add("Saharinel Connect", "Stage PFE: supervision réseau avec Python", "Algiers, Algeria", INTERN, 3, "Jobs4DZ",
    "Nous proposons un stage de fin d'études de cinq mois au sein de l'équipe supervision. Le sujet : construire un outil simple qui regroupe les alarmes de nos sites et indique la cause la plus probable. Le stage est rémunéré.",
    "Étudier les alarmes des douze derniers mois|Programmer un prototype en Python sous Linux|Tester l'outil avec les techniciens de garde|Rédiger la documentation en français",
    "Étudiant en télécommunications, réseaux ou informatique|Bases solides en Python et TCP/IP|Bon esprit d'équipe", "SQL|Expérience avec un outil de supervision", go=("interview", 27, 6), notes="Sent the supervisor the lab monitor link. She wants a short demo.")
add("Vantrelis Voice", "VoIP Support Technician", "EMEA", CONTRACT, 7, "Ashby",
    "Our second level team handles the calls that do not connect, sound strange or end too early. You read call traces, talk with customers and carriers, and close the ticket only when the customer agrees.",
    "Analyse SIP traces with Wireshark|Reproduce faults in our test system|Explain causes in plain English or French|Turn repeated questions into help articles",
    "Good networking knowledge, especially NAT and firewalls|Experience with technical support or a help desk|English and French", "SIP and RTP|Linux|Python for log files", go=("shortlist", 3), auto="needs_you")
add("Vantrelis Voice", "Telecom Billing Analyst", "Lisbon, Portugal (hybrid)", FULL, 15, "Remote OK",
    "You make sure that four million calls a day end up on the right invoice. The role is based in our Lisbon office, two days a week.",
    "Compare carrier invoices with our own call records|Investigate differences and claim refunds|Prepare monthly reports for finance|Improve our SQL queries", "Two years of experience in billing or finance|Strong Excel and SQL|Portuguese and English", "Knowledge of telecom tariffs")
add("Wexmooren Logistics", "WAREHOUSE NETWORK ADMINISTRATOR (M/F/D) *** START IMMEDIATELY ***", "Felixstowe, United Kingdom (on-site)", FULL, 10, "Himalayas",
    "Our largest warehouse needs its own administrator for wireless scanners, printers and the local network. You work on site in two alternating shifts.",
    "Keep Wi-Fi coverage stable between tall metal racks|Replace scanners and access points|Manage VLANs and user accounts|Support the night team by phone", "Experience with wireless networks|Right to work in the United Kingdom|Fluent English", "Forklift licence, really")
add("Wexmooren Logistics", "Junior Linux and Network Administrator", "Africa", FULL, 17, "Working Nomads",
    "You join the platform team that runs tracking for all sites. Half of your week goes to Linux servers, the other half to the networks in our African warehouses.",
    "Patch and monitor around 80 Linux servers|Maintain VPN tunnels between sites|Help local staff with connection problems|Automate routine work with Bash or Python",
    "One year of practice with Linux, at work or in your own projects|Good understanding of TCP/IP and VPN|English, plus French or Arabic", "Ansible|Docker", go=("applied", 13, 13))
add("Bluvanter Cloud", "Site Reliability Engineer", "Worldwide", FULL, 21, "We Work Remotely",
    "You keep 2,500 shops online and make sure that a broken disk is a note in the morning report and not a phone call at night.",
    "Run Kubernetes clusters on our own hardware|Improve monitoring and alerts|Lead reviews after incidents|Plan capacity for the busy season", "5+ years of experience with Linux in production|Kubernetes, Terraform and Prometheus|Experience with on-call work", "Go or Python|PostgreSQL")

# embedded and IoT
add("Kestrivane", "Embedded Developer, part-time", "Worldwide", PART, 6, "Lever",
    "We need a third pair of hands for the firmware of our next sensor. You take over small, complete pieces: a driver, a test, a power measurement. Twenty hours a week, spread as you like.",
    "Write C++ firmware for ESP32 and similar chips|Measure power use and find out who wakes the chip|Add tests that run on real hardware|Review code with two colleagues",
    "Practice with C or C++ on microcontrollers|You can read a schematic and a data sheet|Git and tidy commits|English for daily written work", "MQTT|FreeRTOS|Python for test scripts", go=("ready", 0.4), auto="questions", notes="Best match so far. Mention the greenhouse node and its sleep current.")
add("Kestrivane", "IoT Integration Engineer", "EMEA", CONTRACT, 12, "Himalayas",
    "Customers want their sensor data in their own systems. You build that last bridge, usually with MQTT on one side and something old on the other. The contract is for six months with a likely extension.",
    "Connect gateways to customer platforms with MQTT and HTTP|Write small Python services and their documentation|Join customer calls and turn wishes into tasks|Follow each integration until the first month is stable",
    "Good Python|Knowledge of MQTT and basic networking|Confidence in calls with customers|English", "Docker|Modbus|ESP32", go=("applied", 9, 9))
add("Kestrivane", "Hardware Test Intern", "Remote", INTERN, 1, "Remote OK",
    "During three to five months you help us find the weak spots of a new sensor before our customers do. We send you ten devices and a small climate box.",
    "Run long tests and record the results|Write Python scripts that read data from the devices|Describe faults so that others can repeat them|Suggest changes to the housing and the firmware",
    "You study electronics, telecom or computer science|First experience with microcontrollers|A place where devices can run day and night", "ESP32|Soldering")
add("Zephandrix Devices", "Junior Firmware Engineer (IoT gateways)", "Africa, Europe, Middle East", FULL, 8, "Greenhouse",
    "Our gateways collect messages from thousands of small radios and pass them on. You work on the part between the radio and the network, together with a senior engineer who has time for you.",
    "Develop C++ modules for our Linux based gateway|Test message handling with MQTT under bad network conditions|Fix bugs reported by customers|Document settings and limits",
    "Good C++ and basic Linux knowledge|You understand how TCP/IP works|Interest in embedded systems, shown by a project or an internship|English", "LoRa|ESP32|Python", go=("applied", 4, 4), auto="applied")
add("Zephandrix Devices", "Principal RF Hardware Engineer", "United States", FULL, 14, "Remotive",
    "You define the radio design of our next module family, from antenna to certification, and guide three engineers.",
    "Design RF circuits up to 6 GHz|Lead certification tests|Choose suppliers and components|Review the work of the hardware team", "10+ years of experience in RF design|You must be based in the United States|Experience with certification", "FPGA|Patents in the field")
add("Zephandrix Devices", "Embedded Linux Trainee", "EMEA", INTERN, 4, "FOSS Jobs",
    "A twelve month trainee post for people who want to learn how a Linux system for a small device is put together. You rotate between firmware, test and support.",
    "Build system images and measure start-up time|Port a driver with the help of your mentor|Automate tests with Python|Answer support questions one afternoon a week",
    "A degree or final year in a technical field|Some C or C++|Daily use of Linux|Curiosity and good notes", "Yocto or Buildroot|Networking basics")
add("Ostrellic Robotics", "Robotics Software Intern", "Worldwide", INTERN, 10, "Ashby",
    "Our robots know the way but not always the mood of a corridor. In this paid internship of six months you help them pass people politely.",
    "record and label short drives|test new behaviour in the simulator, then at night in the workshop|write Python tools that show what the robot believed|present your results to nurses and engineers",
    "a technical degree in progress|good Python|the habit of asking when something is unclear", "ROS|C++|OpenCV", go=("applied", 6, 6))
add("Ostrellic Robotics", "Embedded Systems Engineer, motor control", "Germany, Austria, Switzerland", FULL, 16, "Jobicy",
    "Smooth starts matter when you carry soup. You own the motor control boards and their firmware.",
    "develop control loops in C on STM32|bring up new boards|measure noise, heat and vibration|support production tests", "4 years of experience with motor control|a degree in electrical engineering|German or English at a good level", "CAN bus|MATLAB")
add("Palmoraq Energy", "IoT Support Engineer (solar pumps)", "Africa", CONTRACT, 5, "Real Work From Anywhere",
    "You are the person who notices that a pump in the desert has gone quiet. You look at the data, find a likely cause and call the installer. The contract is 30 hours a week, with one Saturday morning a month.",
    "Watch pump data and separate real faults from bad signal|Guide installers through checks on the phone, in Arabic or French|Update firmware remotely|Report patterns to the engineering team",
    "Technical education in electronics, telecom or a similar field|Fluent Arabic and French, good English|Basic networking and MQTT knowledge", "Experience with solar systems|Python or SQL for data checks", go=("offer", 40, 5), notes="Offer: 30 hours a week, start 1 February, answer by Monday.\nAsk about exam weeks before saying yes.")
add("Palmoraq Energy", "Embedded Software Developer", "Worldwide", CONTRACT, 18, "4 day week",
    "The controller inside our pumps is five years old and deserves a successor. You help us move its firmware to a new chip without losing a drop.",
    "Port C++ code from an old controller to ESP32|Handle weak mobile connections and power cuts|Write tests for the update process|Work with the hardware designer on the first boards",
    "Two years of experience with embedded C++|Practice with MQTT or similar protocols|Careful and independent work", "LTE modems|KiCad", go=("rejected", 21, 9), notes="They wanted two years of paid firmware work. Try again after graduation.")
add("Grenvolte", "Embedded C++ Developer", "Albania, Algeria, Angola, Argentina and 103 more", FULL, 3, "Himalayas",
    "Nine thousand chargers need firmware that survives rain, vandals and mobile operators. You join two firmware engineers and take responsibility for the part that talks to our servers.",
    "Develop C++ firmware for ESP32 based controllers|Make updates safe, even when the connection drops|Analyse logs from chargers that behave strangely|Plan tests with the hardware team",
    "Good C++ and experience with a microcontroller|Knowledge of network protocols such as MQTT and HTTP|Structured work and clear English", "FreeRTOS|Electronics lab experience")
add("Grenvolte", "Electronics Technician, charger repair", "Utrecht, Netherlands (on-site)", FULL, 20, "Remote OK",
    "You repair boards that come back from the street and find out why they failed. The workshop is close to the station.",
    "Test and repair power electronics|Record causes and used parts|Suggest design changes|Train new colleagues", "Training as an electronics technician|Precise soldering|Dutch or English", "Experience with battery systems")
add("Yarrowpeaken", "Part-time IoT Tinkerer", "Worldwide", PART, 9, "Hacker News",
    "We have a good weather station and a list of 43 small improvements that nobody has time for. Pick the ones you like, 10 to 15 hours a week.",
    "make the station sleep longer and wake up on time|add a new wind sensor|clean up our MQTT messages|write down what we all forgot to write down", "practice with ESP32 or similar chips|C++ that others can read|a relaxed way of dealing with odd bugs", "LoRa|a balcony with weather", go=("shortlist", 1), notes="Ask if they send the station to Algeria.")
add("Yarrowpeaken", "Backend Developer for weather data", "Worldwide", PART, 22, "Python.org",
    "Our stations send about two million values a day. They need a tidy home and a simple interface.",
    "maintain a Python service with Flask and PostgreSQL|find gaps in the data before our customers do|make the map faster|keep the servers updated", "good Python and SQL|experience with Linux servers|you finish what you start", "MQTT|a love for charts")
add("Ferrowicken Labs", "IoT Security Tester (freelance)", "Worldwide", CONTRACT, 7, "Remote OK",
    "We are looking for freelancers who test connected devices in projects of five to fifteen days. You choose the projects that suit you and get a fixed price for each one.",
    "Record and analyse network traffic with Wireshark|Look for weak points in firmware and mobile apps|Repeat each finding and rate how serious it is|Write a report that a product manager can understand",
    "Good knowledge of networks and Linux|First experience with embedded devices|Clear written English", "Python|Bluetooth or Zigbee|Published findings", go=("applied", 2, 2))
add("Ferrowicken Labs", "Security Consultant, industrial networks", "Calgary, Canada (hybrid)", FULL, 24, "Jobicy",
    "You visit factories and water plants, look at their networks and leave them a plan they can afford.",
    "Assess industrial networks on site|Write and present reports|Support customers during repairs|Build our consulting offer", "6 years of experience in security consulting|Knowledge of Modbus and firewalls|Authorized to work in Canada", "French")

# support
add("Bluvanter Cloud", "Technical Support Specialist (French and English)", "Worldwide", PART, 4, "We Work Remotely",
    "Shop owners write to us when their site is slow, their mail bounces or their certificate is about to expire. You answer in French and English, 25 hours a week, mostly in writing.",
    "Solve tickets about hosting, DNS and email|Look into server logs and explain what you found|Hand over difficult cases with a complete summary|Improve one help article a week",
    "Fluent French and good English|Basic Linux and networking knowledge|You write in a friendly and precise way", "Experience with WordPress|Arabic", go=("shortlist", 0.6))
add("Bluvanter Cloud", "Customer Support Team Lead", "EMEA", FULL, 23, "Remotive",
    "You lead eight support colleagues, plan their shifts and speak for them when the platform team decides what to fix next.",
    "Hold weekly talks with each team member|Plan shifts and holidays|Follow quality and response times|Handle difficult complaints", "Three years of experience in support and one in leading people|Excellent English|Calm under pressure", "Linux|French", go=("skipped", 18))
add("Mirebrooken IT", "IT Support Agent, Arabic and English", "Africa, Middle East", PART, 3, "Himalayas",
    "You help the staff of charities in North Africa and the Middle East with their computers and accounts. The job is 20 hours a week, in the morning or in the afternoon.",
    "Answer calls and tickets in Arabic and English|Set up accounts and two step sign-in|Repair computers remotely|Write simple instructions with pictures",
    "Fluent Arabic and good English|First experience with technical support|Patience with people who are stressed", "French|Knowledge of networks and printers")
add("Mirebrooken IT", "Help Desk Technician", "Remote", FULL, 12, "Remotive",
    "A full-time place on our first line. You take about 25 requests a day and solve most of them yourself.",
    "Reset, repair and explain|Prepare laptops for new staff|Keep the device list correct|Pass on security warnings quickly", "One year of experience on a help desk|Good knowledge of Windows|Excellent spoken English", "Linux|A second language", go=("applied", 8, 8))
add("Mirebrooken IT", "Weekend IT Helper", "Pune, India (on-site)", PART, 18, "Remote OK",
    "Some of our charities only open at weekends. You are there for them on Saturdays and Sundays, six hours each day.",
    "Take calls and tickets|Check backups|Watch the status page|Write a summary for Monday", "Good English and Hindi|Experience with Windows and Linux|A quiet place to work", "Evening availability")
add("Marovanti", "Customer Support Agent (Arabic)", "EMEA", CONTRACT, 9, "Remotive",
    "Guests from the Gulf and North Africa write to us in Arabic and expect an answer they can trust. You work 30 hours a week in one of two shifts.",
    "Answer chats and emails in Arabic and English|Solve booking problems together with the guest house|Translate short messages between host and guest|Mark repeated problems for the product team",
    "Native or fluent Arabic|Good written English|Experience with customers in any field", "French|Knowledge of the travel business", go=("rejected", 33, 24))
add("Marovanti", "Commission only sales partner", "Worldwide", CONTRACT, 6, "Remote OK",
    "Bring guest houses to our platform and earn a share of each booking during the first year. This is a commission only position without a base salary.",
    "Find and call guest houses in your region|Present our platform|Help new hosts with their first listing|Report your contacts each week", "Sales experience|Good English|Your own phone and laptop", "Contacts in tourism")
add("Cindraluxen", "Technical Support Engineer, lighting networks", "Worldwide", FULL, 11, "Working Nomads",
    "When a show starts in two hours and half the lights are dark, somebody calls us. You find the bad cable, the wrong address or the missing update, and you do it kindly.",
    "Support technicians by phone, chat and video|Read network captures from lighting systems|Repeat faults in our lab and report them|Write guides for common setups",
    "Good networking knowledge, multicast is a plus|Experience with technical support|Calm and clear English on the phone", "Embedded systems|Experience on stage or on tour", go=("applied", 24, 24))
add("Cindraluxen", "Technical Writer (network products)", "Worldwide", CONTRACT, 25, "Working Nomads",
    "Our manuals were written by engineers for engineers. Help us rewrite them for the person on the ladder.",
    "Rewrite five product manuals in plain English|Test each step on real equipment|Draw simple network diagrams|Set up a style guide", "Samples of technical writing|Basic networking knowledge|Excellent English", "Git|French or Spanish", go=("applied", 46, 4), notes="Followed up on the 24th. They are back in January.")
add("Pellindra Health", "Application Support Analyst", "Gdansk, Poland (on-site)", FULL, 14, "Jobicy",
    "You support nurses and office staff who use our tablet every day, from our office in Gdansk.",
    "Solve questions about the application|Analyse data problems with SQL|Test new versions|Train new customers", "Two years of experience in application support|Polish and English|SQL", "Experience in health care")

# software and data
add("Openfjorda", "Open source internship: offline maps", "Worldwide", INTERN, 13, "FOSS Jobs",
    "Three months, paid with a monthly stipend, with a mentor and a real release at the end. No experience is required beyond your own projects.",
    "Make map downloads smaller and safer|Test the app on old phones|Discuss your plan in public before you write code|Write a short report for the community", "You can program in Python, C++ or Java|You use Git|You can write understandable English", "Android|Experience with maps", go=("rejected", 44, 30))
add("Openfjorda", "Community Translator, Arabic (volunteer with stipend)", "Worldwide", PART, 5, "FOSS Jobs",
    "Our rescue tools are used in several Arabic speaking countries, but only half of the text is translated. We look for one person to finish the work and keep it alive, about eight hours a week.",
    "Translate the app and the short manual from English to Arabic|Build a small glossary with rescue teams|Review translations by volunteers|Test the app with right to left text", "Native Arabic and good English|Care for short, clear sentences|You enjoy working with volunteers", "Git|French|Experience in emergency services")
add("Solvantique Grid", "Python Developer, data tools", "EMEA", FULL, 10, "Python.org",
    "You build the tools that our engineers use to check measurements from power networks. Small programs, large tables, real consequences.",
    "Write and test Python tools with pandas|Clean measurements from different utilities|Speed up slow jobs|Review code and explain your choices", "Two years of experience with Python|Good SQL|You test your code without being asked", "Knowledge of power networks|Docker")
add("Solvantique Grid", "Head of Platform Engineering", "Europe", FULL, 27, "Himalayas",
    "You lead three teams with 22 people and report to the managing director.",
    "Set the technical direction for the platform|Hire and develop team leads|Own the budget|Represent the platform with customers", "10 years of experience, five of them leading teams|Background in critical systems|Excellent English and German", "Experience with utilities")
add("Tildermossen", "Junior QA Tester", "Worldwide", PART, 8, "Remotive",
    "You try to break our accounting program before 40,000 shops do. The job is 20 hours a week and open to beginners who are precise.",
    "Test new versions with written plans and with imagination|Describe faults so that a developer can repeat them|Automate boring checks with Python|Help support with difficult cases", "You notice small things|Basic programming knowledge|Good English", "Accounting knowledge|French", go=("skipped", 5))
add("Tildermossen", "Full Stack Developer", "Worldwide", FULL, 26, "We Work Remotely",
    "Our web version is young and growing. You work on all of it, from the database to the button.",
    "Develop features with TypeScript, React and Node.js|Improve our PostgreSQL queries|Take part in support one day a month|Keep the code simple", "Three years of experience with web applications|React and Node.js|Good English", "Accounting knowledge")
add("Pellindra Health", "Machine Learning Engineer", "Worldwide", FULL, 16, "RemoteYeah",
    "Nurses write notes in twelve languages. You help the tablet to suggest the right form without ever deciding for them.",
    "train and evaluate small language models|build a private test set with our medical team|bring models to a tablet without a connection|explain limits to everybody", "a degree in computer science or similar|4 years of experience with PyTorch|careful handling of personal data", "Arabic or French|Kotlin", go=("skipped", 11))

# language and video
add("Quillfennic Translations", "Technical Translator, English to Arabic", "Worldwide", CONTRACT, 6, "Himalayas",
    "We need another translator for manuals of network equipment and household devices. Expect 4,000 to 6,000 words a week, planned two weeks ahead.",
    "Translate technical manuals from English to Arabic|Follow and extend our glossary|Check the layout of the final document|Answer questions from the reviewer",
    "Native Arabic and very good English|Technical background in networks, electronics or a similar field|Reliable with dates", "French|Experience with translation software")
add("Quillfennic Translations", "French to Arabic Medical Translator", "Worldwide", CONTRACT, 17, "Himalayas",
    "Our medical team translates leaflets for patients. The language has to be correct, simple and kind.",
    "Translate leaflets and consent forms|Work with a doctor who checks the content|Keep the glossary up to date|Proofread the work of a colleague", "Fluent French and native Arabic|Experience with medical translation|Attention to detail", "English|A degree in translation", go=("skipped", 9))
add("Quillfennic Translations", "Subtitle Translator, English to Arabic", "Worldwide", PART, 2, "Working Nomads",
    "Two museum clients publish a film every week. You translate the subtitles, about 90 minutes of video a month.",
    "Translate subtitles from English to Arabic|Keep reading speed and line length within the limits|Adapt jokes and names|Check the finished film once", "Native Arabic and good English|A feeling for spoken language|A computer that plays video well", "Experience with subtitle software|French")
add("Orbennale", "Arabic Lesson Writer", "Worldwide", CONTRACT, 15, "4 day week",
    "We are building a course in Algerian Arabic for nurses and builders. You write short lessons from daily life and hear them spoken a week later.",
    "write lessons with 12 to 15 sentences each|record a sample so that the speaker knows the tone|explain grammar in one line|improve lessons after user feedback", "Arabic at native level, Algerian Arabic preferred|good English or French|a clear and warm style", "teaching experience|audio editing")
add("Orbennale", "Localization Tester, French and Arabic", "Worldwide", PART, 7, "RemoWork",
    "Before each release somebody has to click through everything in two languages. That is ten hours every second week, paid by the hour.",
    "check texts, buttons and audio in both languages|take screenshots of anything that looks wrong|suggest shorter texts|test on phones with a slow connection", "fluent French and Arabic|a modern phone and an old one|a sharp eye", "basic technical knowledge|other languages")
add("Driftlarken Studio", "Video Editor for science films", "Worldwide", CONTRACT, 14, "RemoWork",
    "You receive the footage, the script and one honest briefing. Ten days later we watch a first cut together. We plan about two films a month.",
    "edit films of three to eight minutes|choose music and clean up sound|add titles and simple animation|prepare versions in four languages", "a reel with documentary or educational work|safe use of a professional editing program|good English", "motion graphics|Arabic or French", go=("skipped", 3))
add("Driftlarken Studio", "Short-form Video Assistant", "Remote", PART, 19, "RemoWork",
    "Every film becomes six short clips for phones. You choose the moments and make them work without sound.",
    "cut vertical clips from finished films|add captions in English and French|plan the publishing calendar|look at the numbers once a month", "first experience with video editing|good French and English|a feeling for rhythm", "graphic design")
add("Luntrasse Media", "Motion Designer, safety training", "EMEA", CONTRACT, 20, "Jobicy",
    "You turn dry rules into pictures that people remember. The first project is a series of 12 films about working at height.",
    "Create storyboards and animation|Prepare templates for other languages|Work with a safety expert|Deliver on agreed dates", "A strong portfolio|After Effects or a similar program|Good English", "3D animation|Sound design")
add("Luntrasse Media", "Audiovisual Translator, French and Arabic", "Worldwide", CONTRACT, 24, "Remotive",
    "Our training films travel to North Africa and need voices and subtitles that sound natural.",
    "Translate scripts from French to Arabic|Adjust text to the length of the picture|Brief voice actors|Check the final mix", "Native Arabic and fluent French|Experience with translation or subtitles|Good hearing for tone", "English|Experience in a studio")

# the untidy ones
add("Saharinel Connect", "مهندس شبكات مبتدئ (Junior Network Engineer)", "Algeria", FULL, 2, "Jobs4DZ", raw="""<p>تبحث شركتنا عن مهندس شبكات مبتدئ للانضمام إلى فريق التشغيل في الجزائر العاصمة. ستتابع مع زملائك أكثر من مئتي موقع في القرى ومحطات الطرق.</p>
<h3>المهام</h3><ul><li>مراقبة الشبكة والرد على الإنذارات</li><li>إعداد أجهزة التوجيه والتبديل</li><li>مساعدة الفنيين في الميدان عبر الهاتف</li><li>كتابة تقرير قصير في نهاية كل مناوبة</li></ul>
<h3>الشروط</h3><ul><li>شهادة في الاتصالات أو الشبكات أو السنة الأخيرة من الدراسة</li><li>معرفة جيدة بـ TCP/IP و VLAN و Linux</li><li>العربية والفرنسية</li></ul>
<h3>المزايا</h3><ul><li>عقد عمل دائم</li><li>النقل ووجبة الغداء</li><li>تدريب لمدة شهرين</li></ul>
<h3>In English</h3><p>We are looking for a junior network engineer for our operations team in Algiers. You follow more than 200 sites, configure routers and switches, and guide technicians in the field by phone. You have good knowledge of TCP/IP, VLAN and Linux, and you speak Arabic and French. Final year students are welcome and can ask for a schedule that fits their exams.</p>
<p>The first two months are spent with a partner on the day shift. After that you join the normal rota with one night shift a week. Send your CV to recrutement@example.com and write the word RESEAU in the subject line. Interviews are held in Algiers or by video, and we answer every message within two weeks. If your French is better than your English, write in French.</p>""")
add("Wexmooren Logistics", "Network and Telecom Technician for Warehouse Automation, Wireless Scanning, Voice Picking, Video Surveillance and Access Control Systems in North and West Africa (Rotating Site Visits, French and Arabic Required, Fixed Term 12 Months, Renewable)", "Algeria, Morocco, Tunisia, Senegal, Ivory Coast", CONTRACT, 4, "Himalayas",
    "Five warehouses, one technician and a car with a very good radio. You keep the technical systems of our sites in North and West Africa running and prepare them for automation.",
    "Install and maintain wireless networks, cameras and door systems|Train local staff on scanners and voice picking|Plan site visits, about ten days a month|Order spare parts and keep the stock correct",
    "Technical training in networks or telecom|French and Arabic|A driving licence and a valid travel document", "English|Experience with warehouse systems")
add("Bluvanter Cloud", "Junior Cloud Operations Engineer (Linux)", "Remote - Worldwide", FULL, 1, "Hacker News", raw="<p>Bluvanter Cloud | Junior Cloud Operations Engineer | REMOTE (worldwide) | Full-time or 30 hours | We host about 2,500 small shops and booking systems on our own hardware in three data centres and we need one more person in operations, somebody at the start of their career who already lives on the command line. " + html.escape(
    "What the days look like: you take the morning checks, patch Linux servers in small groups, replace certificates before they expire, look at graphs that look odd, answer the questions that support cannot, and write everything down in a wiki that people really read. After about three months you join the on-call rota together with a senior colleague, never alone in the first half year, one week in seven, and it is paid on top. "
    "What we would like to see: you know Linux well enough to repair your own machine, you understand DNS, HTTP and TCP/IP, you can write a small script in Python or Bash and you use Git without fear. We do not care about certificates or about the name of your school. A home server, a network lab or a tool you wrote for friends tells us much more. Nice to have are Ansible, PostgreSQL, monitoring tools and French, because a third of our customers write in French. "
    "What you get: a laptop of your choice, shifts published six weeks ahead, extra pay for evenings and weekends, half a day each week for learning, and colleagues who say thank you. Pay is between 24,000 and 32,000 euros a year depending on experience and the same for every country. To apply write to jobs@example.com with a CV and tell us about the last thing you broke and how you found out. There is a written exercise with three tickets, a call with the team lead, a call with two colleagues, and then a decision within a week.") + "</p>")
add("", "Arduino and ESP32 workshop assistant", "Algiers, Algeria", PART, 7, "Hacker News", raw="<p>A small group of parents and teachers runs a weekend electronics workshop for children between 10 and 15 and needs an assistant for the spring season.</p><p>Saturdays from 9:00 to 13:00, plus about two hours of preparation during the week. Paid per session.</p><h3>What you would do</h3><ul><li>Prepare the kits: ESP32 boards, sensors, cables, batteries</li><li>Help the children when their circuit does not work, without doing it for them</li><li>Explain simple C++ programs on a whiteboard</li><li>Keep a list of broken and missing parts</li><li>Set up a small Wi-Fi network for the room</li></ul>"
    "<h3>Who should apply</h3><ul><li>Students in electronics, telecom or computer science</li><li>You have built something with an ESP32 or an Arduino board</li><li>You speak Arabic and French and like working with children</li><li>You are free on Saturday mornings from February to May</li></ul><h3>Practical details</h3><p>The room is near a tram stop. We provide the material, drinks and a transport allowance. The group has no company behind it, so you will sign a simple agreement with the school that lends us the room.</p>"
    "<p>In the last session the children show what they built to their families. Last year that was a plant that asks for water, a door bell for a cat and a traffic light for a corridor.</p><p>Please send a message to workshop@example.org with a few lines about yourself and a photo or a link of something you made. We meet everybody for a coffee before we decide.</p>")
add("Grenvolte", "Network Engineer", "Worldwide", "", 0, "Remote OK", raw="")

ANSWERS = [
    ("How many hours per week can you work?", "20 hours during the semester, 40 from July to September", []),
    ("What is your notice period?", "Two weeks", []),
    ("When can you start?", "Two weeks after an offer", []),
    ("What is your level of English?", "Good working level. I read and write it every day", []),
    ("Which languages do you speak?", "Arabic, French and English", []),
    ("Which time zone do you work in?", "Central European Time (UTC+1), Algiers", []),
    ("Do you have a stable internet connection?", "Yes, fibre at home and mobile data as a backup", []),
    ("What are your salary expectations?", "Open to your usual range for a junior part-time role", []),
    ("How did you hear about this job?", "I found it on a job site", []),
    ("Why do you want to work remotely?", "It fits around my studies, and I already work well in writing", []),
    ("Do you have experience with Linux?", "Yes, two years of daily use and 30 lab workstations that I reinstalled", []),
]
CONSENT = "I agree that Kestrivane may keep my application for up to 12 months in order to contact me about similar roles"
QUESTIONS = [
    {"question": "Which microcontroller project are you most proud of, and why?", "type": "textarea", "options": [], "multiple": False, "consent": False},
    {"question": "How many years have you worked with C or C++?", "type": "select", "options": ["Less than 1", "1 to 2", "3 to 5", "More than 5"], "multiple": False, "consent": False},
    {"question": CONSENT, "type": "checkbox", "options": ["Yes", "No"], "multiple": False, "consent": True}]


def describe(j):
    """The post as HTML, the way feeds send it."""
    if j["raw"] is not None:
        return j["raw"]
    style, about, offer, apply = COMPANIES[j["company"]]
    parts = {**j, "about": about, "offer": offer, "apply": apply, "day": DAYS[j["company"]],
             "facts": f"Location: {j['place']}|Contract: {j['kind']}|Reference: {j['company'][:3].upper()}-{len(j['title']) * 37 + j['days']}"}
    out = []
    for part, heading in STYLES[style]:
        if part == "offer":
            for title, text in LONG.get(j["title"], ()):
                lines = "".join(f"<li>{html.escape(i)}</li>" for i in text.split("|"))
                out.append(f"<h3>{html.escape(title.upper() if style == 2 else title)}</h3>" + (f"<ul>{lines}</ul>" if "|" in text else f"<p>{html.escape(text)}</p>"))
        if heading:
            out.append(f"<h3>{html.escape(heading.format(c=j['company']))}</h3>")
        items = parts[part].split("|")
        if part in ("facts", "tasks", "needs", "nice", "offer"):
            out.append("<ul>" + "".join(f"<li>{html.escape(i)}</li>" for i in items) + "</ul>" if part != "facts" else "<p>" + "<br>".join(map(html.escape, items)) + "</p>")
        else:
            out.append(f"<p>{html.escape(parts[part])}</p>")
    return "".join(out)


# ---------- logos ----------
# A shape is a function (x, y) -> distance to its edge, negative inside. The middle of the picture is 0, 0 and y points down.

def disc(cx, cy, r):
    return lambda x, y: math.hypot(x - cx, y - cy) - r


def ring(cx, cy, r, w):
    return lambda x, y: abs(math.hypot(x - cx, y - cy) - r) - w / 2


def box(cx, cy, hw, hh, r=0, turn=0):
    c, s = math.cos(math.radians(turn)), math.sin(math.radians(turn))

    def f(x, y):
        x, y = x - cx, y - cy
        dx, dy = abs(x * c + y * s) - hw + r, abs(y * c - x * s) - hh + r
        return math.hypot(max(dx, 0), max(dy, 0)) + min(max(dx, dy), 0) - r
    return f


def line(ax, ay, bx, by, w):
    dx, dy = bx - ax, by - ay
    size = dx * dx + dy * dy

    def f(x, y):
        t = max(0, min(1, ((x - ax) * dx + (y - ay) * dy) / size))
        return math.hypot(x - ax - t * dx, y - ay - t * dy) - w / 2
    return f


def poly(*p):
    edges = [(a, b, (b[0] - a[0], b[1] - a[1])) for a, b in zip(p, p[1:] + p[:1])]

    def f(x, y):
        best, inside = 1e9, False
        for a, b, (dx, dy) in edges:
            t = max(0, min(1, ((x - a[0]) * dx + (y - a[1]) * dy) / (dx * dx + dy * dy)))
            best = min(best, math.hypot(x - a[0] - t * dx, y - a[1] - t * dy))
            if (a[1] > y) != (b[1] > y) and x < dx * (y - a[1]) / dy + a[0]:
                inside = not inside
        return -best if inside else best
    return f


def join(*f):
    return lambda x, y: min(g(x, y) for g in f)


def both(f, g):
    return lambda x, y: max(f(x, y), g(x, y))


def cut(f, g):
    return lambda x, y: max(f(x, y), -g(x, y))


def hexagon(r):
    return poly(*[(r * math.sin(math.radians(a)), -r * math.cos(math.radians(a))) for a in range(0, 360, 60)])


WHITE = 0xffffff
LOGOS = {
    "Norvelo Networks": [(0x1d4ed8, box(0, 0, 56, 56, 16)), (WHITE, join(line(-26, 24, -26, -24, 9), line(-26, -24, 26, 24, 9), line(26, 24, 26, -24, 9))),
                         (WHITE, join(*[disc(x, y, 11) for x in (-26, 26) for y in (-24, 24)]))],
    "Tamzirel Telecom": [(0x0f766e, both(join(ring(0, 38, 34, 13), ring(0, 38, 60, 13), ring(0, 38, 86, 13)), poly((0, 38), (-66, -56), (66, -56)))), (0xf59e0b, disc(0, 38, 14))],
    "Kestrivane": [(0x111827, poly((-54, -30), (0, 0), (-18, 14))), (0xdc2626, poly((54, -44), (0, 0), (-18, 14), (-6, 48)))],
    "Ostrellic Robotics": [(0x334155, join(box(0, 8, 46, 38, 14), line(0, -30, 0, -48, 7), disc(0, -50, 8))), (0x5eead4, join(disc(-18, 4, 9), disc(18, 4, 9), line(-14, 28, 14, 28, 6)))],
    "Palmoraq Energy": [(0xf59e0b, disc(0, 0, 27)), (0xf97316, join(*[line(39 * math.cos(a), 39 * math.sin(a), 52 * math.cos(a), 52 * math.sin(a), 11) for a in (k * math.pi / 4 for k in range(8))]))],
    "Quillfennic Translations": [(0x7c3aed, join(box(-10, -10, 44, 34, 12), poly((-38, 12), (-38, 50), (-4, 18)))), (0xc4b5fd, cut(box(26, 24, 30, 22, 9), box(-10, -10, 49, 39, 15))),
                                 (WHITE, join(line(-34, -20, 14, -20, 7), line(-34, -2, -4, -2, 7)))],
    "Bluvanter Cloud": [(0x0284c7, join(disc(-26, 12, 24), disc(4, -10, 34), disc(32, 14, 22), box(3, 24, 51, 12, 12))), (WHITE, poly((4, -20), (24, 4), (12, 4), (12, 22), (-4, 22), (-4, 4), (-16, 4)))],
    "Driftlarken Studio": [(0x18181b, disc(0, 0, 56)), (0xfacc15, poly((-16, -28), (32, 0), (-16, 28)))],
    "Zephandrix Devices": [(0x16a34a, hexagon(58)), (WHITE, poly((-26, -26), (26, -26), (26, -14), (-6, 14), (26, 14), (26, 26), (-26, 26), (-26, 14), (6, -14), (-26, -14)))],
    "Mirebrooken IT": [(0x0ea5e9, cut(ring(0, 0, 44, 18), disc(32, -32, 19))), (0xf43f5e, disc(32, -32, 12)), (0x0c4a6e, disc(0, 0, 16))],
    "Solvantique Grid": [(c, box(x, y, 24, 24, 8)) for c, x, y in ((0x0f172a, -28, -28), (0x22c55e, 28, -28), (0x22c55e, -28, 28), (0x0f172a, 28, 28))] + [(0xbbf7d0, disc(0, 0, 11))],
    "Ferrowicken Labs": [(0xb91c1c, poly((-12, -52), (12, -52), (12, -14), (30, 16), (-30, 16), (-12, -14))), (0xf87171, poly((-33, 21), (33, 21), (48, 46), (40, 54), (-40, 54), (-48, 46))), (WHITE, join(disc(-10, 36, 6), disc(12, 28, 4)))],
    "Vantrelis Voice": [(c, line(x, -h, x, h, 13)) for c, x, h in ((0xfb7185, -44, 10), (0xf43f5e, -22, 30), (0xbe123c, 0, 48), (0xf43f5e, 22, 26), (0xfb7185, 44, 8))],
    "Wexmooren Logistics": [(0xfdba74, poly((0, -54), (50, -27), (0, 0), (-50, -27))), (0xea580c, poly((-50, -21), (-3, 5), (-3, 56), (-50, 29))), (0x7c2d12, poly((50, -21), (3, 5), (3, 56), (50, 29)))],
    "Yarrowpeaken": [(0x94a3b8, poly((14, -26), (60, 44), (-20, 44))), (0x1e3a8a, poly((-18, -48), (38, 44), (-60, 44))), (0xbfdbfe, poly((-18, -48), (-4, -25), (-14, -18), (-22, -26), (-32, -18), (-33, -25)))],
    "Cindraluxen": [(0x4338ca, cut(disc(0, 0, 54), disc(22, -16, 42))), (0xfbbf24, disc(24, -18, 20))],
    "Brontalis Systems": [(0x065f46, poly((-52, -40), (-22, -40), (10, 0), (-22, 40), (-52, 40), (-20, 0))), (0x34d399, poly((-6, -40), (22, -40), (54, 0), (22, 40), (-6, 40), (26, 0)))],
    "Grenvolte": [(0xfacc15, box(0, 0, 54, 54, 27)), (0x1c1917, poly((10, -40), (-26, 8), (-3, 8), (-10, 40), (26, -10), (3, -10)))],
}


def draw(shapes, size=128):
    """PNG bytes with a transparent background. Edges are smoothed from the distance to each shape."""
    half, pixels = size / 2, [b""] * (size * size)
    layers = [((c >> 16, c >> 8 & 255, c & 255), f) for c, f in shapes]

    def blend(x, y, seen):
        r = g = b = a = 0.0
        for (cr, cg, cb), f in seen:
            k = min(1, 0.5 - f(x, y))
            if k > 0:
                r, g, b, a = r * (1 - k) + cr * k, g * (1 - k) + cg * k, b * (1 - k) + cb * k, a * (1 - k) + k
        return bytes((round(r / a), round(g / a), round(b / a), round(a * 255))) if a else b"\0\0\0\0"
    for top in range(0, size, 4):
        for left in range(0, size, 4):
            x, y = left + 2 - half, top + 2 - half
            far = [f(x, y) for _, f in layers]
            # No edge comes near this block of 4 x 4, so it has one colour.
            flat = blend(x, y, layers) if min(map(abs, far)) > 3 else None
            seen = [layer for layer, d in zip(layers, far) if d < 3]
            for j in range(top, top + 4):
                for i in range(left, left + 4):
                    pixels[j * size + i] = flat or blend(i + 0.5 - half, j + 0.5 - half, seen)
    rows = b"".join(b"\0" + b"".join(pixels[j * size:(j + 1) * size]) for j in range(size))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b"")


def add_logos(store):
    if not logos:
        return
    folder = store.folder / "logos"
    folder.mkdir(exist_ok=True)
    store.run(logos.SCHEMA)
    for company, shapes in LOGOS.items():
        data = draw(shapes)
        name = hashlib.sha256(data).hexdigest()[:20] + ".png"
        (folder / name).write_bytes(data)
        store.run("INSERT OR REPLACE INTO logos (company,url,name,tried_at) VALUES (?,?,?,?)",
                  (logos.company_key(company), f"{SITE}logos/{company.split()[0].lower()}.png", name, now()))


# ---------- filling the store ----------

START = datetime.now(timezone.utc)  # one clock for all the dates, so two dates that belong together never differ by a second


def ago(days):
    return (START - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")


def fill(store):
    """Fills an empty store. Everything a person would do goes through the app's own code, then gets its date."""
    if store.rows("SELECT 1 FROM jobs LIMIT 1") or store.get("profile"):
        raise ValueError("The demo needs an empty data folder")
    store.con.execute("PRAGMA synchronous=OFF")  # quick to fill, and nothing here is worth a wait
    start = now()
    store.put("profile", clean_profile(PERSON))
    applyqueue.keep_settings(store, clean_settings({"auto": False}), {"on": False})
    store.put("last_fetch", ago(0.1))
    app = App(store, 0)

    def step(days, act):
        last = store.rows("SELECT COALESCE(MAX(id),0) n FROM history")[0]["n"]
        act()
        store.run("UPDATE history SET at=? WHERE id>?", (ago(days), last))
        for column in ("approved_at", "applied_at"):
            store.run(f"UPDATE jobs SET {column}=? WHERE {column}>=?", (ago(days), start))

    def move(job_id, folder):
        app.job_action("POST", job_id, "status", {"status": folder})

    for n, j in enumerate(JOBS, 1):
        folder, age, last = (*j["go"], 0, 0)[:3] if j["go"] else ("inbox", 0, 0)
        sent = folder in ("applied", "interview", "offer", "rejected")
        days = max(j["days"], age + 3) if sent else j["days"]
        found = max(0.12 + n / 500, days - 0.3 - n / 200)
        url = FORMS.get(j["auto"]) or f"{SITE}{(j['company'] or 'workshop').split()[0].lower()}/jobs/{1000 + n * 7}"
        job = reader.job(j["source"], html.escape(j["title"]), j["company"], url, j["place"], j["kind"], ago(max(days, found)), describe(j))  # never posted on a later day than it was found
        added = []
        step(found, lambda: added.extend(store.add_jobs([job], app.profile)))
        job_id = added[0]
        store.run("UPDATE jobs SET created_at=? WHERE id=?", (ago(found), job_id))
        if j["notes"]:
            app.job_action("PUT", job_id, "notes", {"notes": j["notes"]})
        if folder == "skipped":
            step(age, lambda: move(job_id, "skipped"))
        elif folder != "inbox":
            step(age + (1 if sent else 0.1), lambda: move(job_id, "shortlist"))
        if folder == "ready" or sent or j["auto"] == "needs_you":
            step(age + 0.03, lambda: app.approve(job_id))
        if j["auto"]:
            auto_apply(app, job_id, j["auto"], age, step)
        elif sent:
            step(age, lambda: move(job_id, "applied"))
        if sent and folder != "applied":
            step(last, lambda: move(job_id, folder))
        elif sent and last < age:
            step(last, lambda: store.log(job_id, "Follow-up sent"))
    for question, answer, options in ANSWERS + [(q["question"], "", q["options"]) for q in QUESTIONS]:
        store.run("INSERT INTO answers (question,answer,options) VALUES (?,?,?)", (question, answer, json.dumps(options)))
    polish.put(app, next(n for n, j in enumerate(JOBS, 1) if j["go"] and j["go"][0] == "shortlist" and "Telecom Engineer" in j["title"]), REWORDED)
    add_mail(store)
    add_logos(store)
    store.con.execute("PRAGMA synchronous=FULL")


def auto_apply(app, job_id, state, age, step):
    """One row in each state, written the way applyqueue.py writes them."""
    store = app.store
    applyqueue._queue(app, app.need(job_id))
    changes = {"created_at": ago(age), "attempts": 0 if state == "queued" else 1}
    if state == "questions":
        applyqueue._set(store, job_id, state=state, questions=json.dumps(QUESTIONS))
        step(age - 0.02, lambda: store.log(job_id, "Auto-apply has questions for you"))
    elif state == "applied":
        changes["submitted_at"] = ago(age)
        applyqueue._record(store, FORMS[state], ago(age))
        step(age, lambda: applyqueue._applied(app, job_id))
    elif state == "needs_you":
        age -= 1
        changes["submitted_at"] = ago(age)
        applyqueue._record(store, FORMS[state], "")
        step(age, lambda: applyqueue._stop(store, job_id, state, "captcha", "The site asked for a check that only a person can do"))
        # Changing the letter takes back the approval, so this one is in Shortlist and its row stays.
        letter = app.need(job_id)["letter"].replace("Hi Vantrelis Voice team,", "Hello Vantrelis Voice team,")
        step(age - 0.05, lambda: app.save_letter(app.need(job_id), letter, "Letter edited"))
    changes["updated_at"] = ago(max(0.01, age - 0.02))
    store.run(f"UPDATE applications SET {', '.join(k + '=?' for k in changes)} WHERE job_id=?", (*changes.values(), job_id))


# What an AI proposed for one resume, in the shape writer.read_cv returns.
REWORDED = {"headline": "Telecom engineering student, IP networks and radio links", "summary": "", "rewrite": {
    "Wrote a Python script that saves switch configurations every night": "Automated the nightly backup of switch configurations with a Python script",
    "Helped students and teachers with accounts, printers and Wi-Fi, about 15 requests a week": "Solved about 15 requests a week from students and teachers about accounts, printers and Wi-Fi"}}

# Emails that answer applications: company, days ago, address, subject, text. They are sorted by the app's own rules.
MAIL = [
    ("Tamzirel Telecom", 3.2, "Tamzirel Telecom Hiring <jobs.tamzirel@example.com>", "Your interview for NOC Technician",
     "Hi Lina,\n\nThank you for your application. We enjoyed reading about your lab network monitor and would like to invite you to an interview with the shift lead. It takes 45 minutes, on video.\n\n"
     "Please pick a time here: https://example.com/tamzirel/times\n\nBest regards,\nThe Tamzirel hiring team"),
    ("Ostrellic Robotics", 0.2, "Mara Ostrel <mara.ostrellic@example.com>", "Robotics Software Intern: a short call?",
     "Hi Lina,\n\nThanks for applying. I read your letter and I'd like to schedule a call with you this week, about 30 minutes. When are you free?\n\nMara, Ostrellic Robotics"),
    ("Kestrivane", 1.1, "Kestrivane <jobs.kestrivane@example.com>", "Your application for IoT Integration Engineer",
     "Hello Lina,\n\nThe next step is a take-home test. It takes about two hours, and you have until Sunday. Please send your answer as a link to a repository.\n\nKestrivane"),
    ("Mirebrooken IT", 1.6, "Mirebrooken IT <careers.mirebrooken@example.com>", "Update on your application",
     "Hi Lina,\n\nThank you for your interest in the Help Desk Technician role. Unfortunately, we have decided to move forward with other candidates.\n\nWe wish you all the best,\nMirebrooken IT"),
    ("Wexmooren Logistics", 12.8, "Wexmooren Logistics <jobs.wexmooren@example.com>", "We received your application",
     "Hi Lina,\n\nThank you for applying to Wexmooren Logistics. We have received your application and will review it in the next two weeks."),
]


def add_mail(store):
    """What replies.py would have found, had this person connected a mailbox. Nothing is ever read here."""
    jobs = store.rows("SELECT id, title, company, applied_at FROM jobs WHERE applied_at IS NOT NULL")
    for n, (company, days, sender, subject, text) in enumerate(MAIL):
        head = replies.read_head(f"From: {sender}\nSubject: {subject}\nMessage-ID: <{n}@example.com>\n".encode())
        head["at"] = ago(days)
        replies.keep(store, replies.about(head, [j for j in jobs if j["company"] == company], text)["id"], head, text)
    store.run("UPDATE replies SET seen=1 WHERE at<?", (ago(3),))
    store.put(replies.MAILBOX, {"host": "imap.example.com", "port": 993, "user": "lina@example.com", "password": "invented", "at": ago(0.01), "error": "", "stopped": True})


# ---------- the server ----------

def pretend_fetch(app):
    """Stands in for App.start_fetch, so that Search now looks alive without asking anybody."""
    if app.fetching["running"]:
        return
    names = [name for name, _ in sources.FEEDS.values()]
    app.fetching = {"running": True, "step": f"Reading {len(names)} sources", "results": [], "total": len(names), "finished_at": app.fetching["finished_at"]}

    def work():
        for n, name in enumerate(names, 1):
            time.sleep(0.12)
            app.fetching["results"].append({"name": name, "found": n * 13 % 47 + 2, "added": 0, "error": "", "note": ""})
            app.fetching["step"] = f"Read {name}, {n} of {len(names)}"
        app.fetching.update(running=False, step="", finished_at=now())
    threading.Thread(target=work, daemon=True).start()


def start(port=0, data=None):
    """(server, address). server.shutdown() then server.server_close() also closes the store and removes a temp folder."""
    if port == 8765:
        raise ValueError("Port 8765 is the real Dossier")
    temp = None if data else tempfile.TemporaryDirectory(prefix="dossier-demo-", **({"ignore_cleanup_errors": True} if sys.version_info >= (3, 10) else {}))
    folder = Path(data or temp.name)
    if (folder / "dossier.db").exists() and not (folder / MARK).exists():
        raise ValueError(f"{folder} holds data that the demo didn't make")
    fresh = not (folder / "dossier.db").exists()
    folder.mkdir(parents=True, exist_ok=True)
    (folder / MARK).write_text("Invented data made by tests/demo.py\n", encoding="utf-8")
    store = Store(folder)
    if fresh:
        fill(store)
    server = make_server(store, port)
    app, port, close = server.app, server.server_address[1], server.server_close
    app.port, app.hosts, app.start_fetch = port, {f"127.0.0.1:{port}", f"localhost:{port}"}, lambda: pretend_fetch(app)

    def server_close():
        close()
        store.con.close()
        if temp:
            temp.cleanup()
    server.server_close = server_close
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{port}"


def stay_local(event, args):
    """An audit hook: this process can't look up or reach anything but this computer."""
    host = args[0] if event == "socket.getaddrinfo" else args[1][0] if event == "socket.connect" and isinstance(args[1], tuple) else None
    if host not in (None, "", "127.0.0.1", "localhost", "::1", b"127.0.0.1", b"localhost"):
        raise OSError("The demo stays on this computer")


def main():
    parser = argparse.ArgumentParser(description="Dossier with invented data")
    parser.add_argument("--port", type=int, default=8770)
    parser.add_argument("--data", help="keep the data in this folder instead of a temporary one")
    args = parser.parse_args()
    sys.addaudithook(stay_local)
    from dossier import running
    if args.port and running(args.port):
        sys.exit(f"Something is already running on port {args.port}. Try --port {args.port + 1}")
    try:
        server, address = start(args.port, args.data)
    except (OSError, ValueError) as e:
        sys.exit(str(e))
    print(f"Dossier with invented data is running at {address}\nPress Ctrl+C to stop it.", flush=True)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()
