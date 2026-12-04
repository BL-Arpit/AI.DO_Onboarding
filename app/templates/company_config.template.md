<!-- Replace the example values. Use plain text; never include credentials. -->
# Company
display_name: Example Company
address:
# Owner
name: Example Owner
email: owner@example.org
phone:
# Employee Fields
| key | label | type | required | applies-to |
| --- | --- | --- | --- | --- |
| name | Name | text | true | employee |
| email | Email | text | true | employee |
| phone | Phone | text | true | employee |
# Required Documents
government_minimum: 2
government_types: PAN_CARD, AADHAAR_CARD
bank_minimum: 1
bank_types: BANK_PASSBOOK, CHEQUE
# Stages
values: draft, submitted, onboarded
# Tracks
values: client, onboard, validate
