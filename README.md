# Gym Pro · جيم برو

**An Arabic gym management system: members, subscriptions, payments, attendance, trainers and classes, with a mobile app for the members.**

🔗 **Live demo:** [gym.kasemalkhalaf.org](https://gym.kasemalkhalaf.org)

![Gym Pro dashboard](docs/dashboard.png)

- **Dashboard:** active members, today's attendance and who is inside now, monthly revenue chart, subscriptions ending this week.
- **Members:** search by name, phone or member number, subscription status, BMI, and a profile with subscriptions, payments and visits.
- **Subscriptions and payments:** end dates and prices worked out automatically, renewals, partial payments with the remaining balance.
- **Attendance:** check in by phone or member number, with a warning when a subscription has ended.
- **Trainers and a weekly class schedule** with capacity and participants.
- **Plan features and doors:** the gym decides what each plan opens (sauna, pool, courses), and a door screen reads the member's QR code with a camera.

### The member's app

| Door code and week | Plans | Payments | Exercises |
|---|---|---|---|
| ![](docs/app/home.png) | ![](docs/app/plans.png) | ![](docs/app/payments.png) | ![](docs/app/exercise.png) |

- **A QR code at the door** that changes every 20 seconds and works once.
- **The week at a glance:** which days the member came and for how long.
- **Plans and payments:** buy, renew or pay what is left through [Teryaq Bank](https://github.com/KasemMAlkhalaf/teryaq-bank), with automatic renewal the member approves once and can stop at any time.
- **Courses:** how to do each exercise, step by step, with animated figures.

Built with Python, Django and Flutter.
