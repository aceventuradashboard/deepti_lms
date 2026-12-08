# PhonePe Standard Checkout V2 integration

This LMS uses PhonePe Standard Checkout V2. The integration follows the supplied PHP flow (OAuth token, create checkout, order-status verification, SHA-authenticated webhook) while keeping secrets in environment variables.

## Environment variables

Set these in the project-root `.env` file. Do not commit that file or send credentials in chat.

```dotenv
PHONEPE_ENV=SANDBOX
PHONEPE_CLIENT_ID=
PHONEPE_CLIENT_VERSION=
PHONEPE_CLIENT_SECRET=
PHONEPE_WEBHOOK_USERNAME=
PHONEPE_WEBHOOK_PASSWORD=
```

Use `SANDBOX` while testing. Change to `PRODUCTION` only after PhonePe enables live credentials and the production webhook URL is configured.

## PhonePe dashboard webhook

Configure the webhook URL as `https://YOUR-DOMAIN/billing/phonepe/webhook/`, choose SHA username/password authentication, and enter the same webhook username/password in `.env`. Subscribe to checkout order completed and failed events. The webhook handler authenticates the SHA-256 authorization header and then calls the PhonePe order-status API before changing payment records.

## Parent payment flow

1. A parent can pay only a statement that is approved and has reached its scheduled sharing date/time.
2. The backend uses the statement's `net_payable`, which is already reduced by the advance applied during monthly fee calculation.
3. A zero payable is shown as **Covered by Advance**; no PhonePe order or payment receipt is created.
4. A positive payable creates one PhonePe merchant order and redirects the parent to PhonePe checkout. An active attempt blocks duplicate attempts.
5. The redirect return is not trusted as proof of payment. Django verifies the order with PhonePe's server-side status API. The webhook does the same.
6. Only a confirmed `COMPLETED` order with an amount matching the stored amount creates a receipt.
7. The receipt uses a header/detail structure: `FeeReceipt` is the header and `FeeReceiptDetail` contains the statement allocation. The receipt can be printed or saved as PDF from the browser.
8. A successful gateway payment is recorded as paid without requiring admin receipt verification. Manual bank/UPI proof upload remains available as a separate fallback.

## Database migration

Run the migration below after updating the code:

```bash
python manage.py migrate
```

The new migration is `apps/billing/migrations/0003_alter_feepayment_receipt_paymenttransaction_and_more.py`.

## Important security note

The PHP files supplied for migration contain hardcoded PhonePe and webhook credentials. Treat those credentials as exposed and rotate them in the PhonePe dashboard before production. The Django code does not copy those values.

## Official API references

- [PhonePe authorization](https://developer.phonepe.com/payment-gateway/website-integration/standard-checkout/api-integration/api-reference/authorization)
- [PhonePe create payment](https://developer.phonepe.com/payment-gateway/website-integration/standard-checkout/api-integration/api-reference/create-payment)
- [PhonePe order status](https://developer.phonepe.com/payment-gateway/website-integration/standard-checkout/api-integration/api-reference/order-status)
- [PhonePe webhook handling](https://developer.phonepe.com/payment-gateway/website-integration/standard-checkout/api-integration/api-reference/webhook)
