# SofTeq Studio — Repair Notes

## Changes in this repair
- Fixed end-to-end test isolation: the login-throttling test now removes only its own
  generated test records after asserting that throttling works. The application
  lockout policy is unchanged.
- Aligned the public website and admin portal primary/accent colors with the
  midnight-navy and electric-blue brand direction.
- No sample customer testimonials or portfolio projects were invented. Add only
  real work and customer feedback before publishing those sections.

## Verification
- Automated test suite: 60 passed.
- Public route checks are included in the end-to-end suite.
- Portfolio draft/publish, image upload validation, inquiry submission, admin
  authentication, CSRF enforcement, settings validation, and security headers
  are covered by the test suite.

## Before going live
1. Follow the README Quick start and create the first administrator.
2. Sign in at `/admin` and change the generated password immediately.
3. Set the real business email, phone, WhatsApp number, address, and social links.
4. Review every service description and pricing package. Starter prices are
   illustrative, not binding quotes.
5. Add genuine portfolio projects and customer testimonials only with permission.
6. Configure a real domain, HTTPS, production secret key, and regular backups
   as described in the README.
7. Submit a real test inquiry and confirm it appears in Admin > Inquiries.

The project is suitable for local installation and testing. A live launch still
requires the business-specific setup above and a deployment smoke test on the
actual hosting environment.
