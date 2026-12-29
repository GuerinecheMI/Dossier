"""Skill taxonomy and job post reading. No network, no database, standard library only."""
import re
from functools import lru_cache
from hashlib import blake2b

LANGUAGES = set("""arabic bengali bulgarian cantonese chinese croatian czech danish dutch english estonian finnish french german greek
hebrew hindi hungarian indonesian italian japanese korean latvian lithuanian malay mandarin norwegian persian polish portuguese
romanian russian serbian slovak slovenian spanish swedish tamil thai turkish ukrainian urdu vietnamese""".split())

# One skill per entry, "Name|alias|alias", entries split by ";". A leading mark on a name or alias:
#   ?  also an ordinary word: counts only with evidence (see RULES)
#   =  understood by canonical() but never searched for in running text
TAXONOMY = {
"Networking & telecom": """
?Networking|computer networking|computer networks|network engineering|network engineer|network administration|network administrator|
network infrastructure|networking protocols|network protocols;TCP/IP|tcp ip|tcpip;DNS;DHCP;HTTP|https;BGP;OSPF;EIGRP;IS-IS;MPLS;
VLAN|vlans;Subnetting;=Routing|routing protocols|ip routing|routing and switching;=Switching|network switching|layer 2 switching;
VPN|vpns|ipsec|wireguard|openvpn;Firewalls|firewall|fortinet|fortigate|palo alto networks|pfsense;NAT;SNMP;IPv6;SD-WAN|sdwan;
Load balancing|load balancers|load balancer;Network security;Network monitoring|nagios|zabbix|prtg|solarwinds;Wireshark;Cisco|cisco ios;
Juniper|junos;MikroTik|routeros;Ubiquiti|unifi;CCNA;CCNP;CCIE;JNCIA;CompTIA Network+|network+;NOC|network operations center|
network operations centre;Network automation;VoIP|voice over ip|ip telephony;?SIP|sip trunking|sip protocol|session initiation protocol;
Asterisk|freepbx|freeswitch|3cx;Telecommunications|telecommunication|telecom|telecoms|telco;?RF|radio frequency|rf engineering;
Wireless networking|wireless networks|wi-fi networking|wlan|802.11;Wi-Fi|wifi;Bluetooth|ble|bluetooth low energy;LoRa|lorawan;
Zigbee;LTE|4g|4g lte|volte;5G|5g nr;3GPP;GSM;Satellite communications|vsat|satcom;Fiber optics|fiber optic|fibre optic|fibre optics|
ftth|gpon;Microwave links|microwave transmission;Antennas|antenna design;DSP|digital signal processing|signal processing;
SDN|software defined networking;NFV;OSS/BSS;CDN
""",
"Embedded & IoT": """
Embedded systems|embedded system|embedded software|embedded firmware|embedded engineering|embedded engineer|embedded developer|
embedded development|embedded programming|embedded devices|embedded hardware;Embedded Linux|yocto|buildroot;Embedded C|embedded c++;
Firmware|firmware development;Microcontrollers|microcontroller|mcu|mcus;ESP32|esp8266|esp-idf;Arduino;Raspberry Pi;STM32|stm32cube;
AVR|atmega;PIC microcontrollers|pic microcontroller;ARM Cortex|cortex-m;FreeRTOS;RTOS|real-time operating system|real-time operating systems;
Zephyr RTOS|zephyr;IoT|internet of things|iot devices;MQTT;Modbus;CAN bus|canbus|can protocol;I2C|i²c;SPI;UART;PCB design|pcb layout|pcb;
Altium|altium designer;KiCad;FPGA|fpgas;VHDL;Verilog|systemverilog;PLC|plcs|plc programming;SCADA;Electronics|electronics design|
electronic circuits|circuit design|analog electronics|digital electronics;Electrical engineering;Soldering;Oscilloscope|oscilloscopes|
logic analyzer;Robotics;?ROS|ros2|robot operating system;Sensors|sensor integration;Home Assistant;LabVIEW;Device drivers|
linux device drivers|driver development;BSP|board support package;JTAG;3D printing;Mechatronics
""",
"Programming": """
Python|python3|=py;Java;JavaScript|js|ecmascript|es6|=java script;TypeScript|=ts;?C|c programming|c language;C++|cpp;C#|csharp|c sharp;
?Go|golang|go language|go programming;?Rust|rust programming;Ruby;PHP;?Swift|swiftui;Kotlin;Scala;?R|r programming|rstudio|r language;
?Julia;MATLAB;Simulink;Perl;Lua;?Dart;Haskell;Elixir;Erlang;Clojure;F#;Objective-C;?Assembly|assembly language|assembler;
Bash|shell scripting|bash scripting|shell scripts;PowerShell;VBA;Groovy;Solidity;COBOL;Fortran;SQL;Object-oriented programming|oop|
object oriented programming|object-oriented design;Functional programming;Data structures;Algorithms;Concurrency|multithreading|
multi-threading;Software architecture|system design|distributed systems;Microservices|microservice;Design patterns;Git;GitHub;GitLab|?GitLab;
Bitbucket;Unit testing|unit tests|tdd|test-driven development;Test automation|automated testing|qa automation;Quality assurance|qa testing|
software testing|manual testing;Selenium;Playwright;?Cypress;?Jest;pytest;JUnit;Debugging;Code review|code reviews;.NET|dotnet|.net core|
.net framework;?Spring|spring boot|springboot|spring framework;Hibernate;Qt;Android|android development;iOS|ios development;
Flutter;React Native;Mobile development|mobile app development|mobile apps;?Unity|unity3d;Unreal Engine;Game development|game design
""",
"Web": """
HTML|html5;CSS|css3;Sass|scss;Tailwind CSS|tailwind|tailwindcss;Bootstrap;React|react.js|reactjs;Angular|angularjs;Vue.js|vue|vuejs;
Svelte|sveltekit;Next.js|nextjs;Nuxt|nuxt.js;Node.js|nodejs|node js|=node;?Express|express.js|expressjs;NestJS|nest.js;Django;Flask;FastAPI;
Ruby on Rails|?Rails|ror;Laravel;Symfony;ASP.NET|asp.net core;jQuery;Redux;GraphQL;REST APIs|rest api|restful|restful apis|restful api|
=rest;API design|api development|api integration|api integrations;gRPC;WebSockets|websocket;OAuth|oauth2;Web development|web developer|
web applications development;Front-end development|front-end|frontend|=front end|front end development|front end developer;Back-end development|
back-end|backend|=back end|back end development;Full-stack development|full-stack|full stack;Webpack;Vite;WordPress;Shopify;Drupal;Webflow;Wix;Magento;Nginx;
Apache HTTP Server|apache web server|apache httpd;Web accessibility|wcag;Responsive design;WebRTC;Three.js;Web scraping|scrapy|beautifulsoup
""",
"Data & AI": """
Machine learning|ml|=ml/ai|machine-learning;Deep learning;Artificial intelligence|=ai|ai/ml;Computer vision|machine vision|
image processing|object detection;OpenCV;MediaPipe;YOLO|yolov5|yolov8;TensorFlow;PyTorch;Keras;scikit-learn|sklearn|scikit learn;
pandas;NumPy;SciPy;Matplotlib;Jupyter|jupyter notebooks|jupyter notebook;NLP|natural language processing;LLMs|llm|large language models|
large language model|generative ai|genai|gen ai;Prompt engineering;RAG|retrieval augmented generation|retrieval-augmented generation;
LangChain;Hugging Face|huggingface;Reinforcement learning;MLOps;Data analysis|data analytics|data analyst|analyzing data;Data science|
data scientist;Data engineering|data engineer|data pipelines|data pipeline;ETL|elt;Data visualization|data visualisation|dashboards;
Statistics|statistical analysis|statistical modeling;Tableau;Power BI|powerbi;?Looker|looker studio;Apache Spark|pyspark|?Spark;Hadoop;
Kafka|apache kafka;?Airflow|apache airflow;dbt;?Snowflake;BigQuery|big query;Databricks;Redshift;Data warehousing|data warehouse;
Data modeling|data modelling;A/B testing|ab testing;Data annotation|data labeling|data labelling;Data entry;CUDA
""",
"Cloud & DevOps": """
AWS|amazon web services;Azure|microsoft azure;Google Cloud|gcp|google cloud platform;Cloud computing|cloud infrastructure|cloud platforms|
cloud technologies;Docker|dockerfile|containerization;Kubernetes|k8s|eks|gke|aks;?Helm|helm charts;OpenShift;Terraform;Ansible;?Puppet;
?Chef;Infrastructure as code|iac;CI/CD|cicd|ci cd|=ci|continuous integration|continuous delivery|continuous deployment;Jenkins;
GitHub Actions;GitLab CI|gitlab ci/cd;CircleCI;Argo CD|argocd;DevOps;Site reliability engineering|sre|site reliability;Linux|ubuntu|debian|
red hat enterprise linux|rhel|centos;Unix;Windows Server;Virtualization|virtualisation|hypervisors;VMware|vsphere|esxi;Proxmox;Hyper-V;
KVM;OpenStack;Serverless|aws lambda;CloudFormation;Prometheus;Grafana;Datadog;Splunk;ELK|elasticsearch|elastic stack|kibana|logstash;
Observability;Monitoring and alerting|system monitoring;Cloudflare;Systems administration|system administration|sysadmin|
system administrator|systems administrator;Incident management|incident response;RabbitMQ;Service mesh|istio
""",
"Security": """
Cybersecurity|cyber security|information security|infosec|it security;Application security|appsec;Cloud security;Penetration testing|
pentesting|pentest|ethical hacking;Vulnerability management|vulnerability assessment|vulnerability scanning;SIEM;SOC operations|
security operations center|security operations centre|security operations;Threat intelligence|threat hunting|threat detection;Malware analysis;
Digital forensics|dfir;Identity and access management|iam|identity management;Zero trust;Encryption|cryptography|pki;SSL/TLS|tls|ssl;
OWASP;NIST;ISO 27001|iso27001;SOC 2;GDPR;HIPAA;PCI DSS|pci-dss;?Compliance|regulatory compliance;Risk management|risk assessment;
CISSP;CEH;Security+|comptia security+;Kali Linux|kali;Metasploit;Nmap;Burp Suite;EDR|endpoint security|endpoint protection
""",
"Databases": """
Databases|database design|database administration|database management|relational databases|dba;MySQL;PostgreSQL|postgres;SQL Server|
mssql|ms sql|microsoft sql server;Oracle Database|oracle db|pl/sql;SQLite;MariaDB;MongoDB|mongo;Redis;Cassandra;DynamoDB;Firebase|firestore;
Supabase;Neo4j;NoSQL;InfluxDB;ClickHouse;Vector databases|vector database;Microsoft Access|ms access|?Access
""",
"IT support": """
IT support|technical support|tech support|desktop support|it helpdesk|help desk|helpdesk|service desk;Troubleshooting|troubleshoot;
Ticketing systems|ticketing system|ticketing;Customer support|customer service|customer care;Zendesk;Freshdesk;ServiceNow;
Jira Service Management;Intercom;Active Directory|microsoft entra|entra id|azure ad|azure active directory;Group Policy;Microsoft 365|
office 365|o365|m365;Google Workspace|g suite|gsuite;Intune|microsoft intune;SCCM;Jamf;MDM|mobile device management;Remote support;
Hardware support|hardware troubleshooting|pc hardware|computer repair;Windows|windows 10|windows 11;macOS|mac os;ITIL;ITSM;CompTIA A+|a+ certification;
Asset management|it asset management;Onboarding and offboarding;Printers|printer support;?Slack;Microsoft Teams|ms teams;?Zoom;
Microsoft Office|ms office|office suite;?Excel|microsoft excel|ms excel|excel spreadsheets;?Word|microsoft word|ms word;
PowerPoint|microsoft powerpoint;Outlook|microsoft outlook;Google Sheets;Technical documentation|=documentation;Typing
""",
"Design & video": """
Video editing|video editor|video post-production|editing videos|edit videos;Video production|videography|video content creation;
Premiere Pro|adobe premiere|adobe premiere pro|?Premiere;After Effects|adobe after effects;DaVinci Resolve|davinci|da vinci resolve;
Final Cut Pro|final cut;CapCut;Motion graphics|motion design;Animation|2d animation|3d animation;Color grading|colour grading|
color correction;Audio editing|audio production|sound design;Audacity;OBS Studio;Photography|photo editing;Photoshop|adobe photoshop;
Illustrator|adobe illustrator;InDesign|adobe indesign;Lightroom;Adobe Creative Suite|adobe creative cloud|creative suite;Figma;
?Sketch;Adobe XD;Canva;Graphic design|graphic designer;UI design|ui/ux|ux/ui|user interface design;UX design|user experience design|ux;
UX research|user research;Product design;Wireframing|wireframes|prototyping;Design systems|design system;Typography;Branding|brand design;
Blender;Maya;3D modeling|3d modelling;AutoCAD;SolidWorks;Fusion 360;CAD;Illustration
""",
"Writing & translation": """
Translation|translator|translations;Localization|localisation|l10n;Internationalization|i18n;=Interpreting|interpreter|
interpretation services;Transcription|transcribing;Subtitling|subtitles;Proofreading|proofreader;Copy editing|copyediting|copy editor;
Editing|content editing;Copywriting|copywriter;Content writing|content writer|content creation;Technical writing|technical writer;
Creative writing;Blogging|blog writing;Journalism;Grant writing;Proposal writing;Editorial|editorial guidelines;CAT tools|memoq|
sdl trados|trados|memsource;Voice over|voiceover|voice-over;Teaching|tutoring;Curriculum development|instructional design
""",
"Marketing & sales": """
?Marketing|marketing experience|marketing strategy;Digital marketing;SEO|search engine optimization|search engine optimisation;SEM|
search engine marketing|ppc|paid search;Google Ads|adwords;Meta Ads|facebook ads;Social media|social media marketing|social media management;
Content marketing|content strategy;Email marketing;Marketing automation;Growth marketing;Performance marketing|paid acquisition|paid media;
Product marketing;Brand management|brand marketing;Market research;Public relations|media relations;Event management|event planning;
Google Analytics|ga4;Mailchimp;Marketo;HubSpot;Salesforce|salesforce crm|sfdc;CRM|customer relationship management;Pipedrive;Zoho;
?Sales|sales experience|selling|sales skills|sales cycle;B2B sales|b2b saas sales|saas sales|enterprise sales;Inside sales;Outbound sales|
cold calling|cold outreach|prospecting;Lead generation|demand generation|lead gen;Account management|account executive;
Business development;Customer success;Negotiation|negotiating;Presales|pre-sales|solutions engineering|sales engineering;
E-commerce|ecommerce;Community management;Influencer marketing;Affiliate marketing;Recruiting|?recruitment|talent acquisition|sourcing candidates
""",
"Finance": """
Accounting|accountant;Bookkeeping|bookkeeper;Financial analysis|financial analyst;Financial modeling|financial modelling|financial models;
Financial reporting|financial statements;Budgeting|budget management;Forecasting|financial forecasting;FP&A;Auditing|internal audit;Tax|
tax preparation|taxation;Payroll;Accounts payable;Accounts receivable;Invoicing|billing operations;Reconciliation|reconciliations;
GAAP|us gaap;IFRS;QuickBooks;Xero;SAP;NetSuite;ERP;CPA;CFA;Investment analysis|equity research|valuation;Trading;Procurement;
Supply chain|supply chain management;Logistics;Human resources|hr operations|hrbp
""",
"Project management": """
Project management|project manager|managing projects;Program management|programme management;Product management|product manager;
?Agile|agile methodologies|agile methodology|agile development|agile software development;Scrum|scrum master;Kanban;Waterfall methodology;
Jira;Confluence;Trello;Asana;?Notion;Monday.com;PMP;PRINCE2;Six Sigma|lean six sigma;Stakeholder management;Roadmapping|product roadmap|
product roadmaps;Requirements gathering|requirements analysis|business analysis|business analyst;Process improvement;Change management;
Team leadership|people management|team management;Operations management;Vendor management;MS Project|microsoft project
""",
}
# Names for one and the same thing, as they should look on a page. Only these may stand in for each other on a resume. The aliases
# above are wider: they also hold products, versions and parts (EKS, Angular and AngularJS, Ubuntu), which are never swapped.
# Left out on purpose: SEM and TDD, which mean something else in microscopy and in radio.
SAME = """
Networking|Computer networking;TCP/IP|TCP IP;VLAN|VLANs;VPN|VPNs;Firewalls|Firewall;SD-WAN|SDWAN;VoIP|Voice over IP;Wi-Fi|WiFi;
Bluetooth Low Energy|BLE;DSP|Digital signal processing;SDN|Software defined networking;Fiber optics|Fibre optics|Fiber optic|Fibre optic;
CompTIA Network+|Network+;CompTIA Security+|Security+;Embedded systems|Embedded system;Microcontrollers|Microcontroller;
RTOS|Real-time operating systems|Real-time operating system;IoT|Internet of Things;CAN bus|CANbus;FPGA|FPGAs;PLC|PLCs;ROS|Robot Operating System;
Python|Py;JavaScript|JS|Java Script;TypeScript|TS;C|C language|C programming;C++|CPP;C#|CSharp|C Sharp;Go|Golang;R|R programming|R language;
Bash|Bash scripting;Object-oriented programming|Object oriented programming|OOP;Microservices|Microservice;Unit testing|Unit tests;
Test automation|Automated testing;Code review|Code reviews;.NET|dotnet;Spring Boot|SpringBoot;Tailwind CSS|Tailwind|TailwindCSS;
React|React.js|ReactJS;Vue.js|Vue|VueJS;Next.js|NextJS;Nuxt|Nuxt.js;Node.js|NodeJS|Node JS|Node;Express|Express.js|ExpressJS;NestJS|Nest.js;
Ruby on Rails|Rails|RoR;REST APIs|REST API|RESTful APIs|RESTful API|REST;WebSockets|WebSocket;
Front-end development|Front end development|Front-end|Front end|Frontend;Back-end development|Back-end|Back end|Backend;
Full-stack development|Full-stack|Full stack;Machine learning|Machine-learning|ML;Artificial intelligence|AI;scikit-learn|scikit learn|sklearn;
NLP|Natural language processing;LLMs|LLM|Large language models|Large language model;Generative AI|GenAI|Gen AI;
RAG|Retrieval-augmented generation|Retrieval augmented generation;Hugging Face|HuggingFace;Data analysis|Data analytics;
Data visualization|Data visualisation;Power BI|PowerBI;Apache Spark|Spark;Kafka|Apache Kafka;Airflow|Apache Airflow;BigQuery|Big Query;
Data modeling|Data modelling;A/B testing|AB testing;Data annotation|Data labeling|Data labelling;AWS|Amazon Web Services;Azure|Microsoft Azure;
Google Cloud|GCP|Google Cloud Platform;Kubernetes|k8s;Infrastructure as code|IaC;CI/CD|CICD;Continuous integration|CI;GitLab CI|GitLab CI/CD;
Argo CD|ArgoCD;Site reliability engineering|SRE;Red Hat Enterprise Linux|RHEL;Virtualization|Virtualisation;ELK|Elastic Stack;
Systems administration|System administration|Sysadmin;Cybersecurity|Cyber security;Information security|InfoSec;
Penetration testing|Pentesting|Pentest;Identity and access management|IAM;ISO 27001|ISO27001;PCI DSS|PCI-DSS;PostgreSQL|Postgres;
SQL Server|MSSQL|MS SQL|Microsoft SQL Server;Oracle Database|Oracle DB;MongoDB|Mongo;Vector databases|Vector database;
Microsoft Access|MS Access|Access;Technical support|Tech support;Help desk|Helpdesk;Ticketing systems|Ticketing system;
Customer support|Customer service|Customer care;Entra ID|Azure AD|Azure Active Directory;Microsoft 365|Office 365|O365|M365;
Google Workspace|G Suite|GSuite;Intune|Microsoft Intune;MDM|Mobile device management;macOS|Mac OS;Microsoft Teams|MS Teams;
Microsoft Office|MS Office;Excel|Microsoft Excel|MS Excel;Word|Microsoft Word|MS Word;PowerPoint|Microsoft PowerPoint;Outlook|Microsoft Outlook;
Premiere Pro|Adobe Premiere Pro|Adobe Premiere|Premiere;After Effects|Adobe After Effects;DaVinci Resolve|DaVinci;Final Cut Pro|Final Cut;
Color grading|Colour grading;Photoshop|Adobe Photoshop;Illustrator|Adobe Illustrator;InDesign|Adobe InDesign;
UI design|User interface design;UX design|User experience design;Design systems|Design system;3D modeling|3D modelling;
Localization|Localisation|L10n;Internationalization|i18n;Copy editing|Copyediting;Voice over|Voice-over|Voiceover;
SEO|Search engine optimization|Search engine optimisation;Google Ads|AdWords;Meta Ads|Facebook Ads;CRM|Customer relationship management;
Salesforce|SFDC;Lead generation|Lead gen;Presales|Pre-sales;E-commerce|Ecommerce;Financial modeling|Financial modelling;
Reconciliation|Reconciliations;Program management|Programme management;
Agile|Agile methodologies|Agile methodology;MS Project|Microsoft Project
"""
CATEGORIES = tuple(TAXONOMY) + ("Languages", "Other")

# What knowing the left side honestly demonstrates. Followed transitively, never backwards.
DEMONSTRATES = """
BGP>Routing,Networking;OSPF>Routing,Networking;EIGRP>Routing,Networking;IS-IS>Routing,Networking;MPLS>Networking;VLAN>Switching,Networking;
Routing>Networking;Switching>Networking;Subnetting>TCP/IP,Networking;TCP/IP>Networking;DNS>Networking;DHCP>Networking;NAT>Networking;
SD-WAN>Networking;CCNA>Cisco,Routing,Switching,TCP/IP;CCNP>CCNA;CCIE>CCNP;JNCIA>Juniper,Networking;Cisco>Networking;Juniper>Networking;
MikroTik>Networking;CompTIA Network+>Networking,TCP/IP;Wireless networking>Networking;VoIP>Telecommunications;SIP>VoIP;Asterisk>VoIP,SIP;
LTE>Telecommunications;5G>Telecommunications;GSM>Telecommunications;3GPP>Telecommunications;
ESP32>Microcontrollers,Embedded systems;Arduino>Microcontrollers,Embedded systems;STM32>Microcontrollers,Embedded systems;
AVR>Microcontrollers,Embedded systems;PIC microcontrollers>Microcontrollers,Embedded systems;ARM Cortex>Microcontrollers,Embedded systems;
Microcontrollers>Embedded systems;FreeRTOS>RTOS,Embedded systems;Zephyr RTOS>RTOS,Embedded systems;RTOS>Embedded systems;
Embedded Linux>Linux,Embedded systems;Embedded C>C,Embedded systems;Firmware>Embedded systems;MQTT>IoT;LoRa>IoT;Verilog>FPGA;VHDL>FPGA;
Altium>PCB design;KiCad>PCB design;
TypeScript>JavaScript;React>JavaScript,Front-end development;Angular>JavaScript,Front-end development;Vue.js>JavaScript,Front-end development;
Svelte>JavaScript,Front-end development;Next.js>React;Nuxt>Vue.js;React Native>JavaScript,Mobile development;Node.js>JavaScript,Back-end development;
Express>Node.js;NestJS>Node.js;jQuery>JavaScript;Flask>Python,Back-end development,Web development;
Django>Python,Back-end development,Web development;FastAPI>Python,Back-end development,REST APIs;Ruby on Rails>Ruby,Web development;
Laravel>PHP,Web development;Symfony>PHP,Web development;ASP.NET>.NET,Web development;Spring>Java;Tailwind CSS>CSS;Sass>CSS;Bootstrap>CSS;
Front-end development>Web development;Back-end development>Web development;Full-stack development>Front-end development,Back-end development;
Flutter>Dart,Mobile development;Android>Mobile development;iOS>Mobile development;Unity>Game development;
GitHub>Git;GitLab>Git;Bitbucket>Git;GitHub Actions>CI/CD,GitHub;GitLab CI>CI/CD,GitLab;Jenkins>CI/CD;CircleCI>CI/CD;Argo CD>CI/CD;
pytest>Python,Unit testing;JUnit>Java,Unit testing;Selenium>Test automation;Playwright>Test automation;Cypress>Test automation;
scikit-learn>Machine learning,Python;TensorFlow>Machine learning,Deep learning;PyTorch>Machine learning,Deep learning;Keras>Deep learning;
Deep learning>Machine learning;Machine learning>Artificial intelligence;MediaPipe>Computer vision;OpenCV>Computer vision;YOLO>Computer vision;
pandas>Python,Data analysis;NumPy>Python;LangChain>LLMs;Apache Spark>Data engineering;Tableau>Data visualization;Power BI>Data visualization;
MySQL>SQL,Databases;PostgreSQL>SQL,Databases;SQL Server>SQL,Databases;Oracle Database>SQL,Databases;SQLite>SQL,Databases;MariaDB>SQL,Databases;
SQL>Databases;MongoDB>NoSQL,Databases;Redis>NoSQL;Cassandra>NoSQL,Databases;DynamoDB>NoSQL,Databases;NoSQL>Databases;
AWS>Cloud computing;Azure>Cloud computing;Google Cloud>Cloud computing;Kubernetes>Docker;Helm>Kubernetes;Terraform>Infrastructure as code;
CloudFormation>Infrastructure as code,AWS;Proxmox>Virtualization;VMware>Virtualization;Hyper-V>Virtualization;KVM>Virtualization;
Premiere Pro>Video editing;DaVinci Resolve>Video editing;Final Cut Pro>Video editing;CapCut>Video editing;After Effects>Motion graphics;
Photoshop>Graphic design;Illustrator>Graphic design;
Zendesk>Ticketing systems;Freshdesk>Ticketing systems;Jira Service Management>Ticketing systems;
Excel>Microsoft Office;Word>Microsoft Office;PowerPoint>Microsoft Office;Microsoft Access>Databases;
HubSpot>CRM;Salesforce>CRM;Pipedrive>CRM;B2B sales>Sales;Inside sales>Sales;Outbound sales>Sales;Digital marketing>Marketing;
Content marketing>Marketing;Email marketing>Marketing;Product marketing>Marketing;Scrum>Agile;PMP>Project management;PRINCE2>Project management;
CISSP>Cybersecurity;CEH>Cybersecurity,Penetration testing;Security+>Cybersecurity;Penetration testing>Cybersecurity
"""


def _words(text):
    return frozenset(text.split())


# Evidence for ambiguous words. prev/next: neighbouring word that proves it. no_prev/no_next: word that disproves it.
# peers: a technical skill listed beside it proves it. anycase: capitals are not needed. nohyphen: "Go-to" never counts.
RULES = {
    "c": dict(prev="in", next="developer programming code firmware", no_prev="series vitamin plan grade level section appendix",
              no_next="level suite corp", peers=True, nohyphen=True),
    "go": dict(prev="in", next="developer engineer backend microservices services codebase",
               no_next="to ahead live beyond above further the through", peers=True, nohyphen=True),
    "r": dict(prev="", next="developer programming", no_next="d", no_prev="d", peers=True, nohyphen=True),
    "excel": dict(prev="advanced in with using of", next="spreadsheets skills sheets proficiency models formulas",
                  no_next="at in as when by here", no_prev="to you will who", peers=True),
    "word": dict(peers=True, no_next="of for"),
    "access": dict(peers="office", no_next="to control management"),
    "sip": dict(next="protocol trunking trunks signaling signalling stack", peers=True),
    "rf": dict(next="engineer engineering design signal signals systems hardware testing planning optimization", prev="in", peers=True),
    "swift": dict(prev="in", next="developer programming code", peers=True),
    "rust": dict(prev="in", next="developer engineer programming code", peers=True),
    "spring": dict(next="framework mvc security", no_next="term semester season break", peers=True),
    "rails": dict(next="developer applications application", peers=True),
    "express": dict(next="server", no_next="your an interest", peers=True),
    "unity": dict(prev="in with", next="developer engine", peers=True),
    "ros": dict(next="nodes packages", peers=True),
    "assembly": dict(prev="in", next="code programming", no_next="line of", peers=True),
    "agile": dict(anycase=True, next="methodologies methodology development environment practices framework frameworks scrum ceremonies",
                  prev="in using scrum", peers=True),
    "networking": dict(anycase=True, prev="in of linux cloud with advanced tcp", peers=True,
                       next="concepts fundamentals protocols stack equipment knowledge experience infrastructure issues technologies skills",
                       no_prev="professional social peer business virtual relationship strong-",
                       no_next="event events opportunity opportunities group groups sessions with reception",
                       no_near="event events conference conferences meetups attend connections relationships referrals mentorship career"),
    "sales": dict(anycase=True, next="experience background skills quota targets role"),
    "marketing": dict(anycase=True, next="experience background skills campaigns role"),
    "compliance": dict(anycase=True, next="experience frameworks framework program programs standards audits management",
                       prev="in regulatory security", peers=False),
    "recruitment": dict(anycase=True, next="experience strategy strategies", prev="in technical"),
    "premiere": dict(peers=True),
    "slack": dict(peers=True), "zoom": dict(peers=True), "notion": dict(peers=True), "gitlab": dict(peers=True),
    "sketch": dict(peers=True), "snowflake": dict(peers=True, prev="in with using"), "spark": dict(peers=True, no_next="a an joy"),
    "looker": dict(peers=True), "airflow": dict(peers=True, prev="with using"), "helm": dict(peers=True, no_prev="the"),
    "chef": dict(peers=True), "puppet": dict(peers=True), "julia": dict(peers=True), "dart": dict(peers=True),
    "cypress": dict(peers=True), "jest": dict(peers=True),
}
for _rule in RULES.values():
    for _key in ("prev", "next", "no_prev", "no_next", "no_near"):
        _rule[_key] = _words(_rule.get(_key, ""))

# ---------- tables ----------

TOKEN = re.compile(r"(?:(?<![^\W_])\.)?[^\W_]+(?:\+\+|\+|#)?")
GAP = re.compile(r"[ \t\xa0]{0,3}(?:[-/&'’.²+]|[-/&][ \t]{1,2})?")
LISTGAP = re.compile(r"[ \t\xa0]*(?:[,/|;+&()•·]|\band\b|\bor\b)[ \t\xa0,/|()&]*(?:(?:and|or)[ \t]+)?", re.I)

_names, _category, _phrases = {}, {}, {}   # alias -> name, name -> category, first word -> [(words, name, ambiguous)]


def _key(name):
    return re.sub(r"\s+", " ", str(name or "")).strip().lower()


def _add(alias, name):
    mark = alias[0] if alias[0] in "?=" else ""
    alias = alias[len(mark):]
    _names.setdefault(alias.lower(), name)
    words = tuple(TOKEN.findall(alias.lower()))
    if mark != "=" and words:
        _phrases.setdefault(words[0], []).append((words, name, alias if mark else ""))


def _build():
    for cat, block in TAXONOMY.items():
        for entry in block.replace("\n", "").split(";"):
            parts = [p.strip() for p in entry.split("|") if p.strip()]
            name = parts[0].lstrip("?=")
            _category[name] = cat
            # a marked first entry says how the name itself is searched
            own = parts[0] if parts[0][0] in "?=" or "?" + name not in parts else "?" + name
            for alias in [own] + [p for p in parts[1:] if p.lstrip("?") != name]:
                _add(alias, name)
    for language in sorted(LANGUAGES):
        name = language.title()
        _category[name] = "Languages"
        _add("?" + name, name)
    _add("mandarin chinese", "Mandarin")
    for found in _phrases.values():
        found.sort(key=lambda p: -len(p[0]))


_build()
_direct = {}
for _pair in DEMONSTRATES.replace("\n", "").split(";"):
    _left, _right = _pair.split(">")
    _direct[_left.strip()] = [r.strip() for r in _right.split(",")]
_same = {}   # a spelling in lower case, and its bare words -> (this spelling, all spellings of the same thing)
_groups = [tuple(x.strip() for x in _g.split("|")) for _g in SAME.replace("\n", "").split(";")]
for _form in (str.lower, lambda x: " ".join(TOKEN.findall(x.lower()))):
    for _group in _groups:
        for _one in _group:
            _same.setdefault(_form(_one), (_one, _group))

# ---------- lookups ----------


def canonical(name):
    return _names.get(_key(name)) or str(name or "").strip()


def category(name):
    return _category.get(canonical(name), "Other")


@lru_cache(maxsize=1024)
def _closure(name):
    seen, todo = set(), [name]
    while todo:
        for other in _direct.get(todo.pop(), ()):
            if other not in seen:
                seen.add(other)
                todo.append(other)
    return frozenset(seen - {name})


def related(name):
    return set(_closure(canonical(name)))


def _bare(name):
    return " ".join(TOKEN.findall(_key(name))) or _key(name)


def same(name):
    """Every spelling of exactly this skill, its own included. Empty when the list has no other name for it."""
    return (_same.get(_key(name)) or _same.get(_bare(name)) or ("", ()))[1]


def meaning(name):
    """One key for all spellings of a skill. EKS and Kubernetes have different ones."""
    return (same(name) or (_bare(name),))[0].lower()


def spelled(name):
    """The name as SAME writes it, or as it is."""
    return (_same.get(_key(name)) or _same.get(_bare(name)) or (_key(name), ()))[0]


# ---------- finding ----------

LANGUAGE_CUES = _words("fluent fluency speak speaks speaking speaker speakers native language languages proficiency proficient "
                       "written spoken verbal translation translator translators translate bilingual multilingual interpreter "
                       "localization localisation linguist c1 c2 b2 mandatory required")
NOT_LANGUAGE = _words("market markets company companies government region law culture holidays citizen citizens entity office "
                      "clients customers army embassy territory timezone time")
OFFICE = {"Microsoft Office", "Excel", "Word", "PowerPoint", "Outlook"}
NOT_PEERS = {"Languages", "Marketing & sales", "Finance", "Project management", "Writing & translation", "Other"}
DOMAINS = {"com", "io", "org", "ai", "net", "co"}


class _Scan:
    """One piece of text cut into words, with where each word starts and ends."""

    def __init__(self, text):
        self.text = text
        spans = [(m.group(), m.start(), m.end()) for m in TOKEN.finditer(text)]
        self.raw = [s[0] for s in spans]
        self.low = [w.lower() for w in self.raw]
        self.start = [s[1] for s in spans]
        self.end = [s[2] for s in spans]

    def gap(self, i):
        """The text between word i and word i + 1."""
        return self.text[self.end[i]:self.start[i + 1]]

    def word(self, i, step):
        """The neighbouring word, or "" when a sentence or line break is in the way."""
        j = i + step
        if not 0 <= j < len(self.raw):
            return ""
        gap = self.gap(min(i, j))
        return "" if len(gap) > 4 or "\n" in gap or ". " in gap else self.low[j]

    def phrase(self, i, words):
        n = len(words)
        if n == 1:
            return True
        if self.low[i:i + n] != list(words):
            return False
        for j in range(i, i + n - 1):
            gap = self.gap(j)
            if gap not in (" ", "", "-", "/") and (not GAP.fullmatch(gap) or gap.startswith(". ")):
                return False
        return True


def _beside(scan, first, last, ends, starts, office):
    """Is there a technical skill listed next to the words first..last?"""
    for step, edge, table in ((-1, first, ends), (1, last, starts)):
        i = edge
        for _ in range(2):   # allow "X, and Y"
            j = i + step
            if not 0 <= j < len(scan.raw):
                break
            gap = scan.gap(min(i, j))
            joined = scan.low[j] in ("and", "or")
            if joined:
                j += step
                if not 0 <= j < len(scan.raw):
                    break
                gap = scan.gap(min(j, j - step))
            if "\n" in gap or len(gap) > 6 or not (joined or LISTGAP.fullmatch(gap)):
                break
            name = table.get(j)
            if name:
                return name in OFFICE if office else _category.get(name) not in NOT_PEERS
            i = j
    return False


def _is_language(scan, i, ends, starts):
    if not scan.raw[i][0].isupper() or scan.word(i, 1) in NOT_LANGUAGE:
        return False
    if any(w in LANGUAGE_CUES for w in scan.low[max(0, i - 6):i + 7]):
        return True
    for j in (i - 3, i - 2, i - 1, i + 1, i + 2, i + 3):
        if 0 <= j < len(scan.raw) and scan.low[j] in LANGUAGES:
            return True
    left = scan.text.rfind("\n", 0, scan.start[i]) + 1
    right = scan.text.find("\n", scan.end[i])
    right = right if right >= 0 else len(scan.text)
    if right - left > 30:
        return False
    line = scan.text[left:right]
    return len(line.strip(" -•*.:").split()) == 1


def _proven(scan, i, n, name, alias, ends, starts):
    if name.lower() in LANGUAGES:
        return _is_language(scan, i, ends, starts)
    rule = RULES.get(alias.lower())
    if not rule:
        return False
    last = i + n - 1
    before, after = scan.word(i, -1), scan.word(last, 1)
    if not rule.get("anycase") and scan.raw[i] not in (alias, alias.upper()):
        return False
    if rule.get("nohyphen") and ((after and scan.gap(last) == "-") or (before and scan.gap(i - 1) == "-")):
        return False
    if after in rule["no_next"] or before in rule["no_prev"]:
        return False
    if rule["no_near"] and not rule["no_near"].isdisjoint(scan.low[max(0, i - 8):i + 9]):
        return False
    if after in rule["next"] or before in rule["prev"]:
        return True
    peers = rule.get("peers")
    return bool(peers) and _beside(scan, i, last, ends, starts, peers == "office")


def _scan_skills(text):
    """[(name, position, the words as written)] in text order."""
    scan = _Scan(text)
    low, total = scan.low, len(scan.raw)
    hits, doubtful, ends, starts = [], [], {}, {}

    def take(i, n, name):
        hits.append((name, scan.start[i], text[scan.start[i]:scan.end[i + n - 1]]))
        starts[i] = ends[i + n - 1] = name

    i = 0
    while i < total:
        step = 1
        for words, name, alias in _phrases.get(low[i], ()):
            n = len(words)
            if not scan.phrase(i, words):
                continue
            if i + n < total and low[i + n] in DOMAINS and scan.gap(i + n - 1) == ".":
                continue   # a web address
            if text.startswith("://", scan.end[i + n - 1]):
                continue
            if alias:
                doubtful.append((i, n, name, alias))
            else:
                take(i, n, name)
            step = n
            break
        i += step
    for order in (1, -1):   # "Python, Go and Rust" proves itself from the left, "C, Go, Python" from the right
        waiting = []
        for item in doubtful[::order]:
            if _proven(scan, *item, ends, starts):
                take(*item[:3])
            else:
                waiting.append(item)
        doubtful = waiting[::order]
    hits.sort(key=lambda h: h[1])
    return hits


def find_skills(text):
    counts = {}
    for name, *_ in _scan_skills(str(text or "")):
        counts[name] = counts.get(name, 0) + 1
    return counts


# ---------- reading a post ----------

# Matched against a heading reduced to lower-case letters, digits and single spaces. First hit wins.
HEADINGS = [(kind, re.compile(pattern)) for kind, pattern in (
    ("other", r"(about (the|this) (role|job|position|opportunity|work|project)|(the )?(role|job|position)( (overview|summary|description|details))?|"
              r"(an )?overview( of this role)?|summary|description|details)$"),
    ("required", r"(about you|who you are|who (we are|were) (looking|searching) for|who should apply)\b"),
    ("preferred", r"((our )?nice to haves?|good to haves?|preferred|bonus|desirable|desired|pluses|plus|ways to stand out|optional|"
                  r"additional (skills|qualifications)|extra credit|it( is|s)? (a )?(plus|bonus)|even better|(would be )?great if)\b"),
    ("required", r"((the )?(minimum |basic |required |key |core |technical |job |essential )*(requirements?|qualifications?)|required|"
                 r"must haves?|what (you(ll| will)? (need|bring|have)|we (are |re )?(looking for|need|expect))|what were looking for|"
                 r"what are we looking for|your (profile|skills|background|experience)|(skills?|experience)( (and|you|required|experience|"
                 r"qualifications|skills))*$|you (have|bring|are|might be|may be|should have)|ideal candidates?|the ideal|"
                 r"candidate (requirements?|profile)|you will be successful|to be successful|is this you)\b"),
    ("duties", r"((your |key |role |job |main |core |primary )*(responsibilit\w*|duties)|what (you(ll| will| would)?( be)? (do|doing|work|own|"
               r"accomplish)|will you)|what (the|this) role|(in )?this role|the role entails|you will|youll|your (role|day|mission|impact)|"
               r"what your day|day to day|scope of work|the work)\b"),
    ("benefits", r"((our |the |your )?(benefits|perks|compensation|salary|pay |total rewards)|what (we|canonical|you(ll| will)?) (offers?|get)|"
                 r"we offer|whats in it|how (we|gitlab).{0,20}support|how to apply|to apply|(application|hiring|selection|interview) process|"
                 r"how we (hire|interview)|equal (opportunity|employment)|eeo|diversity|inclusion|privacy|notice|right to work|wage|"
                 r".{0,30}(salary|pay) range|.{0,30}equal opportunity)"),
    ("about", r"(about\b|who we are|company (description|overview|profile)|our (company|mission|story|culture|values)|"
              r"why (join|work|us\b)|get to know|life at|why [a-z0-9]+$)"),
)]
BOILERPLATE = re.compile(r"equal[- ]opportunity|without regard to|regardless of (race|gender|age)|sexual orientation|gender identity|"
                         r"reasonable accommodation|protected veteran|401\s?\(?k\)?|e-verify|privacy (notice|policy)|our customers include|"
                         r"opt[- ]out of (the )?recording|breakthrough enterprise|company that publishes|we are changing the world|is a (leading|global) (provider|company|platform)", re.I)
PREFER = re.compile(r"\b(a (?:big |strong |huge |definite )?plus|preferred|preferably|bonus|nice[- ]to[- ]have|advantage(?:ous)?|"
                    r"desirable|desired|ideally|not required|optional)\b", re.I)
MUST = re.compile(r"\b(must[- ]haves?|must (?:have|be|know)|required|requires?|requirements?|essential|mandatory|you (?:have|need)|"
                  r"we need|proven experience|proficien(?:t|cy) (?:in|with))\b", re.I)
SENTENCE = re.compile(r"\n|(?<=[.!?;])[ \t]+")


def _heading(line):
    """(kind or "" for an unrecognised heading, text after it) if the line is a heading, else None."""
    if not line or line.startswith(("- ", "* ", "• ")):
        return None
    head, colon, rest = line.partition(":")
    if len(head) > 70 or (not colon and (len(line) > 70 or line[-1] in ".,;!")):
        return None
    plain = " ".join(re.sub(r"[^a-z0-9 ]", "", head.lower().replace("-", " ").replace("&", " and ")).split())
    if plain and len(plain.split()) <= 9:
        for kind, pattern in HEADINGS:
            if pattern.match(plain):
                return kind, rest.strip()
    return None if rest.strip() else ("", "")


def sections(text):
    out, kind, block = [], "other", []

    def flush():
        body = "\n".join(block).strip()
        if body:
            out.append((kind, body))
        block.clear()

    for line in str(text or "").split("\n"):
        line = line.strip()
        found = _heading(line)
        if found and (found[0] or kind in ("about", "benefits")):
            flush()
            kind, line = found[0] or "other", found[1]
        if len(line) < 900 and kind not in ("about", "benefits") and BOILERPLATE.search(line):
            flush()
            out.append(("benefits", line))
            continue
        block.append(line)
    flush()
    return out


RANK = {"required": 3, "preferred": 2, "mentioned": 1}


_read = {}  # what each post asks for. It doesn't depend on the profile, so saving the profile needn't read every post again


def read_post(job):
    key = blake2b("\0".join(str(job.get(k) or "") for k in ("title", "company", "description")).encode("utf-8", "replace"), digest_size=16).digest()
    found = _read.get(key)
    if found is None:
        found = _read_post(job)
        if len(_read) >= 20000:
            _read.clear()
        _read[key] = found
    return {level: list(names) for level, names in found.items()}


def _read_post(job):
    title = str(job.get("title") or "")
    found = {}   # name -> [level, in title, count, first seen]

    def note(name, level, titled=False):
        entry = found.setdefault(name, [level, titled, 0, len(found)])
        entry[2] += 1
        if RANK[level] > RANK[entry[0]]:
            entry[0] = level

    for name, *_ in _scan_skills(title):
        note(name, "required", True)
    for kind, body in sections(job.get("description")):
        if kind in ("about", "benefits"):
            continue
        hits = _scan_skills(body)
        if not hits:
            continue
        ends = [m.start() for m in SENTENCE.finditer(body)] + [len(body)]
        begin, at = 0, 0
        for end in ends:
            if at >= len(hits):
                break
            if hits[at][1] < end:
                sentence = body[begin:end]
                base = kind if kind in ("required", "preferred") else "mentioned"
                level = "preferred" if PREFER.search(sentence) else "required" if base == "mentioned" and MUST.search(sentence) else base
                while at < len(hits) and hits[at][1] < end:
                    note(hits[at][0], level)
                    at += 1
            begin = end
    company = str(job.get("company") or "").lower()
    out = {level: [] for level in RANK}
    for name, (level, titled, _, _) in sorted(found.items(), key=lambda f: (not f[1][1], -f[1][2], f[1][3])):
        if level == "mentioned" and company and name.lower() in company:
            continue   # the employer's own product name
        out[level].append(name)
    return out


def spellings(job):
    """{meaning: [how the post itself writes that skill, the most used first]}, without what it says about the company and the pay."""
    counts = {}
    for body in [str(job.get("title") or "")] + [b for kind, b in sections(job.get("description")) if kind not in ("about", "benefits")]:
        for *_, words in _scan_skills(body):
            found = counts.setdefault(meaning(words), {})
            found[spelled(words)] = found.get(spelled(words), 0) + 1
    return {k: sorted(v, key=lambda x: -v[x]) for k, v in counts.items()}   # sorted() keeps the first seen first in a tie


# ---------- comparing ----------

@lru_cache(maxsize=16)
def _backing(entries):
    """What the profile names, and what that demonstrates: {skill: the profile entry behind it}."""
    named, shown = {}, {}
    for entry in entries:
        name = _names.get(_key(entry))
        for skill in [name] if name else find_skills(entry) or [entry]:
            named.setdefault(skill, entry)
    for skill, entry in named.items():
        for other in _closure(skill):
            shown.setdefault(other, entry)
    return named, shown


def _profile_entries(profile):
    values = list(profile.get("skills") or [])
    for group in ("projects", "experience"):
        for item in profile.get(group) or []:
            values += (item.get("skills") or []) if isinstance(item, dict) else []
    values += [x.get("name") for x in profile.get("languages") or [] if isinstance(x, dict)]
    return tuple(dict.fromkeys(v.strip() for v in values if isinstance(v, str) and v.strip()))


def compare(job, profile):
    post = read_post(job)
    named, shown = _backing(_profile_entries(profile or {}))
    out = {"required": len(post["required"]), "preferred": len(post["preferred"]), "matched": [], "related": [], "missing": []}
    total = got = 0.0
    for level, skills in post.items():
        weight = 3 if level == "required" else 1
        for skill in skills:
            group, via, credit = (("matched", named[skill], 1) if skill in named else
                                  ("related", shown[skill], 0.5) if skill in shown else ("missing", "", 0))
            out[group].append({"skill": skill, "level": level, "via": via})
            total += weight
            got += weight * credit
    out["percent"] = round(100 * got / total) if total else None
    return out
