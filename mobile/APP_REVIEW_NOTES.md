# App Review notes (paste into App Store Connect)

EchoDesk is an AI receptionist for appointment-based businesses. Account creation and subscription purchase both happen inside the iOS app. This is not a companion app and there is no link to buy a subscription on the website.

Auto-renewable subscriptions, one subscription group, billed monthly by Apple:

- Starter — `com.echodesk.sub.starter.monthly` — 250 minutes per month
- Growth — `com.echodesk.sub.growth.monthly` — 750 minutes per month
- Business — `com.echodesk.sub.business.monthly` — 1,500 minutes per month

Each subscription has a 2-week free introductory offer. The paywall shows "14 days free, then" the localized StoreKit monthly price, the plan name, the 1-month duration, what is included, the auto-renewal terms, Terms of Use (https://echodesk.us/terms.html), Privacy Policy (https://echodesk.us/privacy.html), and Restore Purchases. The free period includes 50 call minutes. After it renews, the plan's full minutes apply. Settings → Manage subscription opens Apple's subscription management. An account that already subscribes through Apple can open plans and upgrade to a higher tier. An account billed elsewhere sees its current plan and no purchase button.

How to review:

1. Preferred path: sign in with the demo account in App Review Information. That account already has an active plan, so the reviewer can use the dashboard, receptionists, call history, Help, Settings, and account deletion without buying.
2. In-app purchase path: tap Create account, confirm email if asked, then sign in. An account with no active plan is shown the plans screen. Purchase any plan with the sandbox Apple ID attached to this review. Creating an account does not open a website checkout.
3. The subscription is tied to that EchoDesk account. After it activates, the app continues to calendar setup and creating a receptionist. Creating a receptionist requires confirming that calls may be recorded and processed by Telnyx, Deepgram, xAI (Grok), and Google Cloud.
4. Settings → Manage subscription opens the App Store subscription page. Restore Purchases is on the plans screen.
5. Settings → Delete account permanently deletes the EchoDesk account and stored call history. Apple subscriptions must still be canceled in App Store settings.
6. An account that already has an active subscription, including one purchased outside the App Store, can sign in and use the app with no paywall.

Included minutes on an Apple subscription are a hard cap. The app does not sell extra minutes and does not link to another payment method.

A live phone call is not required to review subscriptions. The receptionist answers on a business number only after setup is finished.

The app is iPhone-only. Google Sign-In is off in the store build. Sign in with email and password.

Sandbox: use the sandbox tester created for this app. Do not use a production Apple ID.

Support: Help in the app, https://echodesk.us, or echodesk2@gmail.com.
Privacy: https://echodesk.us/privacy.html
Terms of Use: https://echodesk.us/terms.html
