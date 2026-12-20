# HearthLink

**Winter-relief dispatch that sends warmth where the cold hits hardest.**
Built for **AWS Winter Hacks 2026** (WeMakeDevs × AWS Builder Center) by team **Tertiary Brigade**:
Dhanya R M, Prateeka N, K Shwetha.

> Demo video: **<PASTE YOUR YOUTUBE LINK HERE>**

## The problem
Winter-relief drives run on scattered WhatsApp messages and spreadsheets. Two volunteers claim the same
donation, shelters that are already full still receive stock, and the shelters in the coldest, neediest
spots wait the longest. The hardest part is keeping stock accurate when two volunteers claim the same
bundle, or when a shelter's needs change while a volunteer is already on the road.

## What HearthLink does
- **Atomic claims.** Each claim is a DynamoDB *conditional write*. If two volunteers tap Claim at the same
  moment, exactly one wins. The other gets a `409` and an instant "X just claimed this" alert with two
  alternative bundles. Every blocked double-claim is counted as an *estimated* wasted trip prevented.
- **Warmth Gap ranking.** `Gap = max(0, Need - Delivered - InTransit)` and `Priority = Gap x ColdFactor`.
  The cold factor comes from tonight's forecast low (Open-Meteo): x2.0 at 5 C or below, x1.5 at 10 C or
  below, otherwise x1.0. Dispatch is sorted by where the cold hurts most.
- **Needs change mid-route.** Delivery is one DynamoDB transaction. If the shelter no longer needs that many
  items, the delivery is refused and the volunteer is offered the next-neediest shelters. No ghost stock.
- **PIN-verified delivery.** The shelter's 4-digit code confirms the handoff.
- **Paste-a-message intake.** A coordinator pastes a WhatsApp-style message; a rule-based parser extracts
  type, quantity, pickup and urgency, and the coordinator reviews before anything is published.
- **Impact screen.** Items delivered, active volunteers, shelters served, unmet need and shelter progress rings.

## Architecture
![Architecture](docs/architecture.png)

```mermaid
flowchart LR
  A[Mobile web app<br/>HTML, CSS, JS] -->|HTTPS JSON| B[AWS Lambda<br/>Python, core.py]
  M[Open-Meteo forecast] --> A
  B -->|TransactWriteItems<br/>conditional writes| D[(Amazon DynamoDB<br/>Bundles, Shelters, Stats)]
```

## Where AWS fits (and what runs where)
| Piece | Role | Status |
|---|---|---|
| **Amazon DynamoDB** data model + `TransactWriteItems` with `ConditionExpression` | Decides every claim, delivery and shelter-need update atomically | Code written; **run locally against `moto`**, an in-memory emulation of the DynamoDB API |
| **AWS Lambda** handler (`deploy/src/lambda_function.py`) behind a Function URL | The whole API | Handler tested with Function-URL-shaped events; **not deployed** |
| **AWS SAM** template (`deploy/template.yaml`) | Defines 3 on-demand tables, the function, IAM policies and the URL | Validated with SAM CLI (`sam validate --lint`) |
| **boto3** | The AWS SDK for Python used by all data access | Used in both modes |

**Honest note:** this submission runs on the local open-source path. The same `core.py` is used locally and in
the Lambda handler, and only the DynamoDB endpoint differs. Because `moto` is not perfectly atomic under
threads, the local server (`backend/app.py`) wraps writes in a Python lock to imitate DynamoDB. On real AWS no
lock is needed, since DynamoDB's conditional writes are atomic on their own.

## Run it locally
Requires Python 3.10+.
```powershell
cd backend
python -m venv venv
venv\Scripts\Activate.ps1
pip install boto3 moto flask flask-cors
python test_backend.py      # runs the tests
python app.py               # then open http://localhost:5000
```
Open the **Demo** button (top right) to simulate a second volunteer claiming at the same instant, reveal shelter
PINs, change the temperature, or reset the data. All shelters and bundles are simulated demo data.

### Tests (`backend/test_backend.py`)
Double-claim race (exactly one 200 and one 409), wrong and right PIN, delivery moving stock from in-transit to
delivered, shelter-full redirect, released in-transit stock, cold-factor ranking, paste parser.

## Deploying to AWS (optional)
```powershell
cd deploy
sam deploy --guided
```
Creates 3 DynamoDB tables, 1 Lambda and a public Function URL. Then set `window.HL_API` in
`frontend/index.html` to the function URL. Remove everything with `sam delete`.

## Project structure
```
backend/    core.py (logic), app.py (local server), test_backend.py
deploy/     template.yaml (AWS SAM), src/lambda_function.py, src/core.py
frontend/   index.html (the whole app)
docs/       architecture diagram, writeup, video script
```

## Limitations and next steps
Simulated data; no real login (next: Amazon Cognito phone-OTP and verified NGO accounts); polling every 3 s
(next: DynamoDB Streams + API Gateway WebSocket); one city; rule-based paste parser (next: Amazon Bedrock with the
same human review step); live deployment on Lambda, DynamoDB and Amplify.

## AI tools used
Claude (Anthropic) assisted with planning, code and design. ChatGPT (OpenAI) was used for an alternative project plan.


## Credits
Open-Meteo (free weather API), boto3, moto, Flask, Flask-CORS, the Sora typeface (Google Fonts, OFL licence).
All shelters, bundles and names in the demo are fictional.
