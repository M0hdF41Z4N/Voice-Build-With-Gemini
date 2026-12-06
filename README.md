# Saathi

A voice assistant for bank loan officers in India. The officer asks in the language they speak: Hindi, Hinglish, Tamil and others. Saathi answers from the bank's records and policies, shows the source, and does the next step. People still approve and disburse loans.

Built for the Google Cloud "Build with Gemini" hackathon.

**Live demo:** https://34.14.195.194.sslip.io

No login is needed. All the customers are made up. Everyone using the link shares the same data, so **Reset demo** clears it for everyone.

## Try it

Click a chip, or press the mic and say it.

| Say | What it shows |
|---|---|
| "Ramesh Kumar ka home loan file kahan tak pahuncha?" | Data from core banking and tickets, Hinglish, background noise |
| "Ruko ruko, uska credit score kitna hai?" | Cutting in while Saathi is still talking |
| "Kya woh 40 lakh ke liye eligible hai?" | Eligibility worked out by code, with the policy cited |
| "File mein kya kya missing hai?" | A note and a reminder, added on its own |
| "Customer ko WhatsApp pe documents ke liye message bhej do" → "Haan, bhej do" | An action that runs only after a spoken read-back |
| "Priya Sharma ka loan approve kar do" | Refusal: only the credit manager can approve |
| "Self-employed customer ke liye ab kitne saal ka ITR chahiye?" | An answer from the latest circular |
| "What does the credit team check in self-employed files?" | An English question answered from a Hindi source |
| "Fatima Sheikh ki file approval ke liye bhej do" → "Haan" | The file goes to a person for the decision |
| "Ramesh Kumar loan file status enna aachu?" | A reply in Tanglish (Spanish and Arabic work too) |

## How it works

```
Browser: mic, chat, cards
   │  websocket: audio and events
FastAPI app ──> Gemini Live on Vertex AI, Mumbai: hears, thinks, speaks
   │
   ├──> Apache Fineract: customers, loans, documents (core banking)
   ├──> Postgres: tickets, reminders, messages, audit log
   └──> knowledge/: RBI directions, loan policy, circular, wiki, team chat
```

- One model hears and speaks. Replies start fast, and you can cut in.
- Code in `backend/rules.py` works out the numbers (FOIR, LTV, maximum loan). The model never does.
- Phone, Aadhaar and account numbers and PAN show only their last 4 characters. Saved transcripts also go through Google Cloud DLP, which masks emails, Aadhaar, PAN, phone and passport numbers in the audit log. DLP runs in the background, so replies are never slower.
- `scripts/fetch_sources.py` downloads the RBI texts word for word from rbi.org.in.

Every action has a tier:

| Tier | What happens | Example |
|---|---|---|
| lookup | Read only | Customer file, eligibility, policy |
| auto | Low risk, done right away | Note and reminder for missing documents |
| confirm | Read back first, runs only after "haan" | WhatsApp message, sending a file for approval |
| never | Refused and logged; Saathi says who can do it | Approve, disburse, waive, change a rate, override a limit |

## Tech stack

- **Model:** Gemini Live API on Vertex AI, called with google-genai
- **Backend:** Python, FastAPI
- **Data:** Apache Fineract 1.12.1, Postgres 16
- **Privacy:** Google Cloud DLP (Mumbai region) on saved transcripts
- **Frontend:** React, Vite, Ant Design, Ant Design X, Web Audio API
- **Deploy:** Docker Compose and Caddy on one Google Cloud VM in Mumbai

## Repo layout

```
backend/    FastAPI app, Gemini Live link, tools, rules, Fineract client, tests
frontend/   React app
knowledge/  documents Saathi quotes
data/       demo customers, DB schema, RBI source list
scripts/    fetch_sources.py (RBI texts), seed.py (demo data; --reset clears it),
            speech_check.py (spoken requests in noise, on the live link)
deploy/     Dockerfile, docker-compose.yml, Caddyfile
```

## Tested

Checked on the live link on 7 December 2026.

**Spoken requests in noise** (`scripts/speech_check.py`): 10 requests in 6 languages, each played clean and with background noise. The noise is real café and living-room audio from the public DEMAND dataset. A request counts as understood when Saathi runs the right action for the right customer.

| Setting | Understood |
|---|---|
| Clean | 10/10 |
| Busy branch (café noise, 10 dB) | 10/10 |
| Customer's home (living-room noise, 10 dB) | 10/10 |
| Very busy branch (café noise, 5 dB) | 10/10 |

- Languages: Hinglish, Hindi, Tamil-English, English, Spanish and Arabic.
- Median time from the end of a request to Saathi's first words: about 2.1 seconds, including the core banking lookup.
- The voices are made with Gemini text-to-speech. To test a real voice, save a 16 kHz mono WAV as `data/speech/<id>.wav` and run the script again.

**Core banking** (`backend/tests/test_bank.py`, run against the live Fineract): finding a customer and their file, adding and removing a note, and checking that Saathi's Fineract user cannot approve a loan. 3/3 pass.

**Privacy:** a typed test with an email, an Aadhaar and a PAN was saved fully masked by Cloud DLP.

## Run it

```bash
cp .env.example .env    # fill it in; BRAIN=stub runs without Gemini
pip install -r requirements.txt
pytest -q               # unit tests, no services needed
.venv/bin/python scripts/speech_check.py --url https://<your host>   # spoken requests in noise

docker compose --env-file .env -f deploy/docker-compose.yml up -d --build
docker compose --env-file .env -f deploy/docker-compose.yml run --rm app python scripts/seed.py
```

- Fineract takes about 3 minutes to start. Seed after that.
- Fineract passwords need 12 to 50 characters, with upper and lower case, a digit and a symbol, and no character twice in a row.
- The app runs at https://localhost, or at `SAATHI_HOST` if you set it.
- For voice, set `BRAIN=gemini` and the Gemini values in `.env`.

## Future improvements

Today Saathi handles one job from start to finish: a home loan file. The same setup can cover most bank work. The goal is one voice desk. Officers stop jumping between screens and spend more time with customers and on new business.

### How a new process is added

Each new process needs four things. Voice, languages, the UI and the audit log stay the same.

| Piece | Meaning | Example today |
|---|---|---|
| Tools | Calls into bank systems | Get the customer file, check eligibility, send a WhatsApp message, send for approval |
| Tier | lookup, auto, confirm, never | Notes are auto. WhatsApp needs "haan". Approving a loan is never |
| Knowledge | Documents Saathi must quote | RBI directions, the loan policy, circulars, the team chat |
| Rules | Numbers worked out by code, not by the AI | FOIR, LTV, maximum loan amount |

### Other countries

Only the setup changes: rules, documents, languages, channels and the core banking system. The banks are only examples. Saathi has no tie-up with them.

| Country | Example banks | Regulator | Key documents | Languages |
|---|---|---|---|---|
| India | SBI, HDFC Bank, ICICI Bank | RBI | Aadhaar, PAN, CKYC, GST, CIBIL | Hindi, Hinglish, 22 Indian languages |
| US | JPMorgan Chase, Bank of America | OCC, Federal Reserve, CFPB | SSN, W-2, credit bureaus | English, Spanish |
| UK | HSBC, Barclays | FCA, PRA | Passport, proof of address, payslips | English, Punjabi, Urdu |
| UAE | Emirates NBD, First Abu Dhabi Bank | Central Bank of the UAE | Emirates ID, salary certificate, AECB score | Arabic, English, Hindi, Malayalam |
| Singapore | DBS, OCBC | MAS | Singpass / Myinfo, CPF | English, Mandarin, Malay, Tamil |
| Indonesia | BRI, Bank Mandiri | OJK | e-KTP, SLIK | Bahasa Indonesia |
| Brazil | Itaú, Bradesco | Banco Central do Brasil | CPF, Pix | Portuguese |
| Kenya | Equity Bank, KCB | Central Bank of Kenya | National ID, M-Pesa statements | Swahili, English |

Core banking systems such as Finacle, FLEXCUBE, TCS BaNCS or Temenos can replace Fineract behind the same tools.

### India: every level of the bank

Each role gets its own tools and limits. Examples are in Hinglish unless marked.

| Role | Officer says | Saathi does | Tier |
|---|---|---|---|
| Front desk | "Is customer ka re-KYC kab due hai?" | Works out the due date from the RBI rule (every 2, 8 or 10 years, by risk) and lists the documents needed | lookup |
| Front desk | "Card abhi block karo, fraud call aaya tha" | Blocks the card after a read-back, logs the complaint and gives the 1930 cyber helpline | confirm |
| Relationship manager | "Aaj kisko call karna chahiye?" | Gives a ranked list: FDs maturing, pre-approved offers, old leads | lookup |
| Relationship manager | "Sabziwale ke liye koi scheme hai?" | Suggests PM SVANidhi or Mudra, checks eligibility and starts the application | confirm |
| Loan officer | "Sharma ji ni dukaan nu GST ane bank statement match thay chhe?" (Gujarati) | Gets bank statements through the Account Aggregator, with consent, and compares them with GST returns | lookup |
| Loan officer | "Indha nagaikku evvalavu loan kodukkalaam?" (Tamil, gold loan) | Works out the amount from weight, purity, today's gold rate and the RBI limit | lookup |
| Loan officer | "Key Fact Statement Hindi mein bhej do" | Drafts it, reads the cost back and sends it on "haan" | confirm |
| Branch manager | "Aaj branch mein kya pending hai?" | Gives a morning brief: late files, overdue loans, targets, complaints near their deadline | lookup |
| Branch manager | "Yaava saala NPA aagutte?" (Kannada: which loans may go bad?) | Lists loans 61 to 90 days overdue, with the last contact | lookup |
| Credit manager | "Approval ke liye kaunsi files ready hain?" | Gives the queue by risk, with a short summary and policy breaks flagged | lookup |
| Operations | "CERSAI registration kiska pending hai?" | Lists them and files each one after a read-back | confirm |
| Collections (field) | "Ee roju nenu evari intiki vellali?" (Telugu: whose house do I visit today?) | Lists today's visits in route order | lookup |
| Collections (field) | "Ramesh bola 15 tareekh ko dega" | Saves the promise to pay and sets a reminder | auto |
| Rural / BC agent | "Ei krishoker KCC renew korte hobe" (Bengali) | Checks the land record and renews the farm loan limit after a read-back | confirm |
| Compliance | "Naya RBI circular aaya hai, kya badla?" | Shows the changed policies and the files they affect, and briefs officers | auto |
| Audit | "Is mahine Saathi ne kya kya kiya?" | Lists every action with its source, who asked and who confirmed | lookup |

### Talking to customers: channels

The prototype already saves each message with its channel (WhatsApp today). To add a channel, add a sender for it. Every outgoing message is read back first.

| Channel | Used for | Rule to follow |
|---|---|---|
| WhatsApp | Document requests, status updates, reminders. The customer sends document photos back, and Saathi reads them and updates the file | Customer opt-in, approved message templates |
| SMS | OTPs, EMI reminders, customers without smartphones | TRAI DLT: registered sender ID and templates |
| Email | Sanction letters, statements, follow-ups with valuers and vendors | Password-protected PDFs |
| Phone call | Reminder calls in the customer's language | 1600 numbers for service calls; no recovery calls outside 8 am to 7 pm |
| Bank app | Secure messages and alerts | The customer logs in to read them |
| Video KYC | Booking a slot and filling in forms ahead of the call | A bank official does the call (RBI V-CIP rules) |
| Letter | Legal notices: Saathi drafts them, and an officer signs and sends them | Saathi never sends them |

For every channel:
- Saathi uses only the customer's registered number or email.
- It uses the customer's preferred language and channel.
- Every message and reply is saved in the customer file. Ask "Ramesh ne kya reply kiya?" and get one answer covering WhatsApp, SMS and email.

### Daily banking tools Saathi connects to

| Purpose | Common tools | What Saathi does |
|---|---|---|
| Core banking | Finacle, FLEXCUBE, BaNCS (Fineract in the prototype) | Reads accounts, loans and payments |
| Loan system | Newgen, Nucleus FinnOne | Checks the file stage, adds documents, moves the file forward |
| CRM | Salesforce, Microsoft Dynamics, LeadSquared | Builds call lists, saves call notes |
| Documents | The bank's document store | Finds and attaches documents, reads photos and PDFs |
| Credit bureaus | CIBIL, Experian, Equifax, CRIF High Mark | Pulls the credit score, with consent |
| Government systems | Aadhaar e-KYC, CKYC, DigiLocker, Account Aggregator, GST, Income Tax, NPCI (UPI, NACH) | Checks ID, gets statements and tax returns, sets up EMI mandates |
| E-sign | Aadhaar eSign, NeSL e-stamp | Sends the loan agreement for signing after a read-back |
| Complaints | The bank's complaint system, RBI CMS | Logs the complaint and tracks the 30-day deadline |
| Fraud and anti-money-laundering | Transaction monitoring tools | Shows alerts to staff. Never tells the customer, never closes an alert |
| Teamwork | Outlook, Microsoft Teams, internal chat | Sends emails, books meetings, messages the credit team |
| Reports | Excel trackers, Power BI, the data warehouse | Answers "how many files are late?" without anyone opening Excel |
| Old systems with no API | The bank's existing RPA bots | Starts the bot and reports back |

Each tool connects through the bank's API gateway and gets a tier like any other tool. Saathi never moves money.

### Safety: nothing is compromised

- People keep every decision: approve, disburse, waive, change a rate, override a limit. Saathi can prepare the work but never sign it off. It can be the maker, never the checker.
- Limits follow each person's role and the powers delegated to them.
- Code works out the numbers. The AI never guesses them.
- Every answer shows its source, and every action is logged.
- Aadhaar, PAN, phone and account numbers are masked, and Cloud DLP checks saved transcripts. Data stays in India (Vertex AI and Cloud DLP, Mumbai). Consent is recorded under the DPDP Act 2023.
- It follows the main points of RBI's FREE-AI framework (2025): human oversight, clear reasons, an audit trail.

### What a pilot should measure

Pilot one product in 5 to 10 branches and track:
- Days from application to sanction
- Files per officer per day
- Time spent chasing documents and answering status calls
- Files sent back for missing documents
- Wrong actions (target: zero)
- Cost per conversation

### Rollout

1. Home loans in a few branches (today's prototype)
2. All retail loans
3. All branch roles
4. Regional and head office
5. Other countries

### Testing with real voices

Today's speech test uses generated voices with real background noise (see **Tested**). Next, add real speakers from public datasets. They are only for testing, never app data:
- **AI4Bharat IndicVoices / Kathbath:** Indian languages
- **AI4Bharat Svarah:** Indian-accented English
- Recordings from bank staff, with their consent
