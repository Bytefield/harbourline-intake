# Harbourline Mutual — support intake pilot

## Problem and user
Support agents receive free-text customer emails and must classify the request, identify missing details, and prepare a response. The pilot proposes a structured intake and a draft for a Harbourline support agent to review.

## Success
Five sample emails produce validated intake objects. A coverage question without a policy number requests it. Every run records token use and latency, including validation failures.

## Workflow and boundaries
Code receives the email; the model proposes a category, missing fields and draft; code validates; a person reviews. The pilot does not send emails, pay claims, update tickets, retrieve policy documents, or look up customer records.

## Assumptions
The additional sample emails are synthetic examples based on the descriptions in Maven; obtain the supplied originals when available. Required identifiers beyond the policy-number example require client confirmation. Model confidence is not a calibrated measure of correctness.
