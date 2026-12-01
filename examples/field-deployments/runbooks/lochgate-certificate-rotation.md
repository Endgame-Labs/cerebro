# Accept a Lochgate certificate rotation

Date: 2026-11-21
Integration: Lochgate SSO

Callum Voss wrote this runbook after FD-219. Use it when a customer's Lochgate tenant is about to rotate its signing certificate.

1. Ask the customer's security contact for the new certificate's metadata URL at least a week before the rotation.
2. Check that the customer's connector is 2.14 or later. Older connectors trust one certificate and break at the rotation.
3. Add the new certificate beside the old one in the customer's SSO settings. Keep both.
4. On the rotation day, sign in as the customer's test user. A redirect loop means the new certificate is missing.
5. Remove the old certificate once the customer confirms Lochgate no longer signs with it.
