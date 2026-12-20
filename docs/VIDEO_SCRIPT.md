# Demo video script (target 2:40, limit is 3:00)

Record your screen with the Windows Game Bar (Win + G, then Record) or OBS. Browser zoom ~110%. Mobile-width
window is fine. Say the words in your own voice. Keep it simple.
Before recording: run `python app.py`, open http://localhost:5000, sign in, tap Demo > **Reset demo data**.

| Time | Show | Say |
|---|---|---|
| 0:00-0:15 | Home screen, hero card | "Winter relief runs on WhatsApp and spreadsheets. Volunteers double-claim, full shelters still get stock, and the coldest shelters wait longest. HearthLink fixes that." |
| 0:15-0:40 | Scroll Dispatch; tap Demo, set temperature to 3 C | "Bundles are ranked by Warmth Gap: unmet shelter need times a cold factor from tonight's forecast. Colder night, higher priority." Watch the ranking change. |
| 0:40-1:20 | Demo on (Arjun wins); tap Claim | "Two volunteers tap Claim at the same instant. DynamoDB's conditional write lets only one through. The other gets an instant alert with two alternative bundles. That's a wasted trip prevented." |
| 1:20-1:50 | Demo: Reveal PINs; My Runs; enter PIN; confetti | "Delivery is confirmed with the shelter's 4-digit PIN. Stock moves from in-transit to delivered." |
| 1:50-2:15 | Coordinator: Impact > tap shelter > lower need; then deliver another bundle there | "If a shelter's need changes while a volunteer is on the road, delivery is refused and they're redirected to the next-neediest shelter, so no ghost stock." |
| 2:15-2:30 | Add > Paste a message > Extract > review | "Coordinators can paste a WhatsApp message. It's parsed, and a human reviews before publishing." |
| 2:30-2:55 | Switch to VS Code: `core.py` claim function, `template.yaml`; terminal: `sam validate --lint`; show docs/architecture.png | "Under the hood: DynamoDB TransactWriteItems with a ConditionExpression, a Lambda handler, and an AWS SAM template that defines the whole stack. Here I validate it with SAM CLI. It runs locally on an emulated DynamoDB and deploys to Lambda and DynamoDB with one command." |

Tips: do two takes. Don't read quickly. Show `python test_backend.py` passing if you have spare seconds.
After recording: upload to YouTube, set **Unlisted**, and open the link in a private window to check it plays.
