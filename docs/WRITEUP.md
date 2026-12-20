# HearthLink: writeup (paste into the submission form)

**Problem.** Winter-relief drives in Indian cities run on WhatsApp messages and spreadsheets. Volunteers
claim the same donation, full shelters still receive stock, and the shelters in the coldest spots wait longest.
The hard part is keeping stock accurate when two volunteers claim the same bundle, or when a shelter's needs
change while a volunteer is already on the road.

**What we built.** HearthLink is a mobile-first dispatch app. Volunteers see bundles waiting at collection
points, ranked by a *Warmth Gap* score (unmet shelter need multiplied by a cold factor from tonight's forecast).
They claim a bundle with one tap, deliver it with the shelter's 4-digit PIN, and the shelter's remaining need
updates immediately. Coordinators can post donations, paste a WhatsApp-style message for review, and change a
shelter's need. An Impact screen shows items delivered, active volunteers, shelters served and unmet need.

**How the hard part is solved.** Every claim is a DynamoDB conditional write (`status = available`) inside a
`TransactWriteItems` call that also updates the shelter's in-transit count. If two volunteers tap at once, exactly
one wins and the other receives a 409 and two alternative bundles. Delivery is another transaction that refuses
if the shelter no longer needs that many items, and offers the next-neediest shelters, so there is no ghost stock.

**Where AWS fits.** We designed the backend for AWS and built it on the open-source path: the data model and
atomic logic use the DynamoDB API through boto3 (run locally against `moto`, an in-memory emulation), the API is
an AWS Lambda handler behind a Function URL, and the whole stack (3 on-demand DynamoDB tables, Lambda, IAM
policies, Function URL) is defined in an AWS SAM template that we validated with SAM CLI. The same `core.py`
runs locally and in Lambda. We did not deploy to a live AWS account for this submission; `sam deploy` is
documented in the README. Locally a Python lock imitates DynamoDB's atomicity because `moto` is not perfectly atomic.

**Tech.** Python, boto3, moto, Flask (local only), AWS SAM, Lambda, DynamoDB, Open-Meteo, plain HTML/CSS/JS.

**AI tools used.** Claude (Anthropic) for planning, code and design; ChatGPT (OpenAI) for an alternative plan.
(Edit to match what each teammate actually used.)

**What is simulated.** All shelters, bundles and volunteers are demo data. "Duplicate trips prevented" is an
estimate. The weather is a live forecast for Delhi. The Demo button simulates a second volunteer so the race is visible.

**Next steps.** Amazon Cognito for verified NGO and volunteer accounts, DynamoDB Streams + WebSocket for instant
updates, Amazon Bedrock for message intake (still with human review), and a live Lambda + DynamoDB + Amplify deployment.
