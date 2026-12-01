Feature: Offline mode
Launch: 5.0
Date: 2026-11-20

# PRD: Offline drafts

Owner: Odile Marsh. Engineering: Tomasz Wren.

## Problem

Inspectors lose work when they have no signal: Juniper Freight's drivers at two depots, and Brightwater Utilities'
crew at the Kestrel Road pump station.

## What we build

An inspector opens a form with no signal, fills it in with photos, and taps Submit. The app keeps the report on the
phone, sends it once the phone is back online, and then marks it as sent. A form must have been opened once while
online, so the phone holds its latest version.

## Out of scope

Viewing or editing past reports offline, and sign-off with no signal.

## Target

5.0, on 10 February 2027.
