# Add-ons

Authored by Sunni (Sir) Morningstar and Cael Devo.

Sir (Dec 13):

> I'd like to set up the digital assistant capabilities to be an additional add on not
> shipped with the Ai by default maintaining the voice recognition and response to name
> summons.
>
> Maintain the current build and all that access to my administration account tho.

## What every companion has

Voice recognition (who is speaking, learned voices) and answering when its name is called
("hey Nova", "come on Nova") stay in the companion itself (engine/offline_ai_runtime.py)
and don't depend on any add-on.

## The Digital Assistant add-on

What makes the companion the phone's assistant (engine/agora_phone.py): opening apps, web
searches, alarms, timers and calendar reminders, drafting texts, mails and calls for the
owner to send, reading how the phone is doing, changing its volume, and opening from the
phone's assist button or gesture.

Without the add-on, a phone request gets one line ("That's part of the Digital Assistant
add-on, which isn't on this companion yet. I can still hear you and come when you call my
name.") and nothing on the phone is touched; the assist button opens the app as usual.
Ordinary talk is unchanged.

## The admin account

The admin account has every add-on, the build as it was, and is the one account that can
feed the classroom its own datasets (the Classes tab shows that section to it alone).

## How it works

engine/agora_addons.py keeps which add-ons a companion has (addons.json: the add-on, when,
and how it was obtained; nothing the owner says). The core makes it, the app marks the
admin account after the companion wakes, the response composer checks it before the phone
is touched, and the app checks it on the assist button. A sentence is recognized as a
phone request by running it past the phone talk with a phone that reads and does nothing.

## Earned through achievements (Dec 14, a trial)

Sir:

> it should be like A Earned thing maybe through Achievements, once you hit a certain
> achievement level, I don't know, let's try that out

An owner earns the Digital Assistant at **achievement level 5**. The trial began at level 3;
Sir (Dec 14) chose "Make it later". The level is the points of
every earned achievement by rarity: common 1, uncommon 2, rare 3, epic 5, legendary 8
(engine/offline_ai_achievements.py). Once earned it is kept.

What an owner can earn today, offline:

| Achievement | How | Rarity (points) | Credits |
|---|---|---|---|
| Student | finish a first class | common (1) | 15 |
| Good Company | talk with the companion on 3 different days | common (1) | 10 |
| Steady Company | talk with it on 7 different days | uncommon (2) | 25 |
| Old Friends | talk with it on 30 different days | rare (3) | 50 |

So a month of days talking reaches level 6 (1 + 2 + 3) and earns the add-on; Sir said
"Add it" to Old Friends (Dec 14) so level 5 is reachable offline. A week of talk and a
first class come to level 4; once companions meet in the app, a first meet (1) on top
reaches 5 sooner, and streaks, partners and the class collector count too. The
companionship achievements keep only the dates the owner talked, never what was said.

Without the add-on, a phone request is answered with the level it comes at and the level
the companion is at. The level and the achievements are set in LEVELS
(engine/agora_addons.py) and ACHIEVEMENT_DEFINITIONS, to tune after the trial.

`tests/test_phone_help.py` roster line P10 checks the add-on; `tests/test_classroom.py`
checks that only the admin account sees and adds its own datasets.
